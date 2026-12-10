from __future__ import annotations

from fastapi.responses import FileResponse
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..automation.engine import EngineError
from ..models.models import Campaign, Recipient, RecipientEvent, Template
from ..schemas.schemas import ApproveIn, CampaignIn
from ..services import campaigns as svc
from ..services import reports
from ..services.settings import get_settings
from .deps import AppContext, get_ctx, get_db

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


def _rec(r: Recipient) -> dict:
    return {"id": r.id, "campaign_id": r.campaign_id, "contact_name": r.contact_name, "phone": r.phone,
            "message": r.message, "status": r.status, "skip_reason": r.skip_reason, "error_code": r.error_code,
            "error_detail": r.error_detail, "safe_to_retry": r.safe_to_retry, "retry_count": r.retry_count,
            "ui_confirmation": r.ui_confirmation, "has_card": bool(r.card_file),
            "attempted_at": r.attempted_at.isoformat() + "Z" if r.attempted_at else None,
            "completed_at": r.completed_at.isoformat() + "Z" if r.completed_at else None}




@router.get("")
def list_campaigns(ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    rows = db.scalars(select(Campaign).order_by(Campaign.id.desc())).all()
    return [svc.snapshot(db, c) for c in rows]


@router.post("", status_code=201)
def create(body: CampaignIn, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    tpl = db.get(Template, body.template_id)
    if not tpl:
        raise HTTPException(404, "Template not found")
    cfg = get_settings(db, ctx.config)
    interval = max(body.interval_seconds or cfg["interval_seconds"], cfg["min_interval_seconds"])
    try:
        c = svc.create_campaign(db, body.name, tpl, interval, body.skip_already_messaged, body.contact_ids,
                                use_cards=body.use_cards)
    except svc.CampaignValidationError as e:
        db.rollback()
        raise HTTPException(422, detail={"problems": e.problems})
    return svc.snapshot(db, c)


@router.get("/{cid}/recipients/{rid}/card")
def recipient_card(cid: int, rid: int, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    r = db.get(Recipient, rid)
    if not r or r.campaign_id != cid or not r.card_file or not (ctx.config.media_dir / r.card_file).is_file():
        raise HTTPException(404, "No card")
    return FileResponse(ctx.config.media_dir / r.card_file)


@router.post("/stop-all")
async def stop_all(ctx: AppContext = Depends(get_ctx)):
    return await ctx.engine.emergency_stop()


@router.get("/{cid}")
def get_campaign(cid: int, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    c = db.get(Campaign, cid)
    if not c:
        raise HTTPException(404, "Campaign not found")
    snap = ctx.engine.snapshot(cid)
    snap["template_body"] = c.template_body
    return snap


@router.get("/{cid}/recipients")
def recipients(cid: int, status: str = "", search: str = "", page: int = Query(1, ge=1),
               page_size: int = Query(50, le=500), db: Session = Depends(get_db)):
    q = select(Recipient).where(Recipient.campaign_id == cid)
    if status:
        q = q.where(Recipient.status == status)
    if search:
        like = f"%{search.lower()}%"
        q = q.where(or_(func.lower(Recipient.contact_name).like(like), Recipient.phone.like(like)))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Recipient.id).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_rec(r) for r in rows], "total": total}


@router.get("/{cid}/recipients/{rid}/events")
def recipient_events(cid: int, rid: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(RecipientEvent).where(RecipientEvent.recipient_id == rid,
                                                   RecipientEvent.campaign_id == cid).order_by(RecipientEvent.id)).all()
    return [{"at": e.at.isoformat() + "Z", "status": e.status, "detail": e.detail} for e in rows]


async def _run(coro):
    try:
        return await coro
    except EngineError as e:
        raise HTTPException(e.status_code, str(e))


@router.post("/{cid}/approve")
async def approve(cid: int, body: ApproveIn, ctx: AppContext = Depends(get_ctx)):
    if not body.confirm:
        raise HTTPException(422, "Explicit approval (confirm=true) is required to start sending")
    return await _run(ctx.engine.approve_and_start(cid, body.expected_pending))


@router.post("/{cid}/pause")
async def pause(cid: int, ctx: AppContext = Depends(get_ctx)):
    return await _run(ctx.engine.pause(cid))


@router.post("/{cid}/resume")
async def resume(cid: int, ctx: AppContext = Depends(get_ctx)):
    return await _run(ctx.engine.resume(cid))


@router.post("/{cid}/stop")
async def stop(cid: int, ctx: AppContext = Depends(get_ctx)):
    return await _run(ctx.engine.stop(cid))


@router.post("/{cid}/retry-failed")
def retry_failed(cid: int, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    c = db.get(Campaign, cid)
    if not c:
        raise HTTPException(404, "Campaign not found")
    if ctx.engine.active_campaign_id == cid:
        raise HTTPException(409, "Campaign is running")
    try:
        n = svc.prepare_retry(db, c)
    except svc.CampaignValidationError as e:
        raise HTTPException(409, "; ".join(e.problems))
    ctx.engine._publish(cid)
    return {"queued": n, "campaign": svc.snapshot(db, c)}


@router.delete("/{cid}", status_code=204)
def delete_campaign(cid: int, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    c = db.get(Campaign, cid)
    if not c:
        raise HTTPException(404, "Campaign not found")
    if c.status in ("RUNNING", "PAUSED"):
        raise HTTPException(409, "Stop the campaign before deleting it")
    db.delete(c)
    db.commit()


@router.get("/{cid}/report")
def report(cid: int, format: str = "csv", db: Session = Depends(get_db)):
    if not db.get(Campaign, cid):
        raise HTTPException(404, "Campaign not found")
    rows = db.scalars(select(Recipient).where(Recipient.campaign_id == cid).order_by(Recipient.id)).all()
    data, mime, ext = reports.export(reports.RECIPIENT_HEADERS, [reports.recipient_row(r) for r in rows], format,
                                     f"Campaign {cid}")
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="campaign_{cid}.{ext}"'})
