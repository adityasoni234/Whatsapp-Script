from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..automation.errors import AutomationError
from ..models.models import (ATTEMPTED_STATUSES, SENT_STATUSES, AppSetting, Campaign, Card, Contact, Recipient, Template)
from ..schemas.schemas import DeleteDataIn, SettingsIn
from ..services import campaigns as svc
from ..services import reports
from ..services.settings import get_settings, update_settings
from .campaigns import _rec
from .deps import AppContext, get_ctx, get_db

router = APIRouter()


# ---- WhatsApp connection --------------------------------------------------------------------------------------
@router.get("/whatsapp/status", tags=["whatsapp"])
async def wa_status(ctx: AppContext = Depends(get_ctx)):
    return (await ctx.adapter.status()).as_dict()


@router.post("/whatsapp/connect", tags=["whatsapp"])
async def wa_connect(ctx: AppContext = Depends(get_ctx)):
    try:
        await ctx.adapter.connect()
    except AutomationError as e:
        raise HTTPException(500, e.message)
    st = (await ctx.adapter.status()).as_dict()
    ctx.bus.publish({"type": "whatsapp", "status": st})
    return st


@router.get("/remote", tags=["remote"])
def remote_info(ctx: AppContext = Depends(get_ctx)):
    """The private link for other devices, if ./tunnel.sh is running (it writes the tunnel address to a file)."""
    f = ctx.config.data_dir / ".tunnel_url"
    url = f.read_text().strip() if f.exists() else ""
    link = url if ctx.config.has_login else (f"{url}/?key={ctx.config.api_token}" if url else "")
    return {"url": url, "link": link, "login_required": ctx.config.has_login}


@router.get("/whatsapp/qr", tags=["whatsapp"])
async def wa_qr(ctx: AppContext = Depends(get_ctx)):
    """PNG of the current login QR so it can be scanned from any device (the browser may be on a server)."""
    png = await ctx.adapter.qr_png()
    if not png:
        raise HTTPException(404, "No QR code is showing")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/whatsapp/disconnect", tags=["whatsapp"])
async def wa_disconnect(ctx: AppContext = Depends(get_ctx)):
    if ctx.engine.active_campaign_id:
        raise HTTPException(409, "A campaign is running. Pause or stop it before disconnecting")
    await ctx.adapter.disconnect()
    st = (await ctx.adapter.status()).as_dict()
    ctx.bus.publish({"type": "whatsapp", "status": st})
    return st


@router.post("/whatsapp/forget-session", tags=["whatsapp"])
async def wa_forget(ctx: AppContext = Depends(get_ctx)):
    if ctx.engine.active_campaign_id:
        raise HTTPException(409, "A campaign is running")
    await ctx.adapter.forget_session()
    st = (await ctx.adapter.status()).as_dict()
    ctx.bus.publish({"type": "whatsapp", "status": st})
    return st


@router.get("/whatsapp/debug-dom", tags=["whatsapp"])
async def wa_debug(open_phone: str | None = None, mode: str = "", ctx: AppContext = Depends(get_ctx)):
    """Structure-only DOM diagnostics for repairing selectors (no message text, digits masked)."""
    fn = getattr(ctx.adapter, "debug_snapshot", None)
    if not fn:
        raise HTTPException(404, "Not supported by this adapter")
    try:
        if open_phone and ctx.engine.active_campaign_id is None:
            await ctx.adapter.open_chat(open_phone.lstrip("+"))  # opens the chat only; types nothing
        if mode == "open_preview":
            files = sorted(ctx.config.media_dir.glob("*"))
            return await ctx.adapter.debug_open_preview(str(files[0])) if files else {"error": "no media"}
        if mode == "blockers":
            try:
                await ctx.adapter.check_blockers()
                return {"ok": True}
            except AutomationError as e:
                return {"ok": False, "code": e.code, "message": e.message}
        if mode == "inputs":
            return await ctx.adapter.debug_inputs()
        if mode == "clear_draft":
            await ctx.adapter.clear_composer()
            return {"cleared": True}
        if mode == "preview":
            return await ctx.adapter.debug_preview()
        return await fn()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"{type(e).__name__}")


# ---- settings / data --------------------------------------------------------------------------------------------
@router.get("/settings", tags=["settings"])
def read_settings(ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    return get_settings(db, ctx.config)


@router.put("/settings", tags=["settings"])
def write_settings(body: SettingsIn, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    return update_settings(db, ctx.config, body.model_dump(exclude_unset=True))


@router.post("/data/delete", tags=["settings"])
async def delete_data(body: DeleteDataIn, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    if body.confirm != "DELETE":
        raise HTTPException(422, 'Type "DELETE" to confirm')
    if ctx.engine.active_campaign_id:
        raise HTTPException(409, "Stop the running campaign first")
    for model in (Campaign, Contact, Template, AppSetting, Card):  # Recipient/RecipientEvent cascade from Campaign
        db.execute(delete(model))
    db.execute(delete(Recipient))
    db.commit()
    import shutil
    shutil.rmtree(ctx.config.media_dir, ignore_errors=True)
    ctx.config.media_dir.mkdir(parents=True, exist_ok=True)
    if body.include_browser_session:
        await ctx.adapter.forget_session()
    return {"deleted": True, "browser_session_removed": body.include_browser_session}


# ---- dashboard ----------------------------------------------------------------------------------------------------
@router.get("/dashboard", tags=["dashboard"])
async def dashboard(ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    active = ctx.engine.active_campaign_id
    latest = db.scalars(select(Campaign).order_by(Campaign.id.desc()).limit(1)).first()
    focus = db.get(Campaign, active) if active else latest
    totals = {
        "contacts": db.scalar(select(func.count()).select_from(Contact)),
        "eligible_contacts": db.scalar(select(func.count()).select_from(Contact).where(
            Contact.phone_valid.is_(True), Contact.consent.is_(True), Contact.opted_out.is_(False),
            Contact.selected.is_(True))),
        "templates": db.scalar(select(func.count()).select_from(Template)),
        "campaigns": db.scalar(select(func.count()).select_from(Campaign)),
        "messages_sent": db.scalar(select(func.count()).select_from(Recipient).where(
            Recipient.status.in_(SENT_STATUSES))),
        "sent_today": svc.sent_today(db),
        "daily_limit": get_settings(db, ctx.config)["daily_limit"],
    }
    return {"whatsapp": (await ctx.adapter.status()).as_dict(), "totals": totals,
            "campaign": ctx.engine.snapshot(focus.id) if focus else None}


# ---- history ----------------------------------------------------------------------------------------------------
def _history_query(search: str, status: str, campaign_id: int | None):
    q = select(Recipient).where(Recipient.status.notin_(("PENDING",)))
    if status:
        q = q.where(Recipient.status == status)
    if campaign_id:
        q = q.where(Recipient.campaign_id == campaign_id)
    if search:
        like = f"%{search.lower()}%"
        q = q.where(or_(func.lower(Recipient.contact_name).like(like), Recipient.phone.like(like),
                        func.lower(Recipient.message).like(like)))
    return q


@router.get("/history/messages", tags=["history"])
def history(search: str = "", status: str = "", campaign_id: int | None = None, page: int = Query(1, ge=1),
            page_size: int = Query(50, le=500), db: Session = Depends(get_db)):
    q = _history_query(search, status, campaign_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Recipient.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_rec(r) for r in rows], "total": total}


@router.get("/history/duplicates", tags=["history"])
def duplicates(db: Session = Depends(get_db)):
    """Same number + same message attempted more than once (across or within campaigns)."""
    grp = db.execute(select(Recipient.phone, Recipient.message_hash, func.count().label("n"))
                     .where(Recipient.status.in_(ATTEMPTED_STATUSES)).group_by(Recipient.phone, Recipient.message_hash)
                     .having(func.count() > 1)).all()
    out = []
    for phone, h, n in grp:
        rows = db.scalars(select(Recipient).where(Recipient.phone == phone, Recipient.message_hash == h,
                                                  Recipient.status.in_(ATTEMPTED_STATUSES))
                          .order_by(Recipient.id)).all()
        out.append({"phone": phone, "attempts": n, "items": [_rec(r) for r in rows]})
    return out


@router.get("/history/export", tags=["history"])
def history_export(format: str = "csv", search: str = "", status: str = "", campaign_id: int | None = None,
                   db: Session = Depends(get_db)):
    rows = db.scalars(_history_query(search, status, campaign_id).order_by(Recipient.id)).all()
    data, mime, ext = reports.export(reports.RECIPIENT_HEADERS, [reports.recipient_row(r) for r in rows], format,
                                     "History")
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="history.{ext}"'})


# ---- live events (SSE) -------------------------------------------------------------------------------------------
@router.get("/events", tags=["events"])
async def events(request: Request, ctx: AppContext = Depends(get_ctx)):
    q = ctx.bus.subscribe()

    async def gen():
        try:
            yield ":" + " " * 2048 + "\n\n"   # padding: proxies/tunnels may hold back small first chunks
            yield _sse({"type": "whatsapp", "status": (await ctx.adapter.status()).as_dict()})
            active = ctx.engine.active_campaign_id
            if active:
                yield _sse({"type": "campaign", "campaign": ctx.engine.snapshot(active)})
            while not await request.is_disconnected():
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                    yield _sse(ev)
                except asyncio.TimeoutError:
                    yield ": keep-alive" + " " * 512 + "\n\n"
        finally:
            ctx.bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev)}\n\n"
