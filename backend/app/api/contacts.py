from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..models.models import Contact, Recipient, utcnow
from ..schemas.schemas import BulkAction, ContactIn, ContactOut, ContactPatch
from ..services import importer, reports
from ..services.phone import normalize_phone
from ..services.settings import get_settings
from .deps import AppContext, get_ctx, get_db

router = APIRouter(prefix="/contacts", tags=["contacts"])


async def _read_upload(file: UploadFile, ctx: AppContext) -> bytes:
    data = await file.read(ctx.config.max_upload_bytes + 1)
    return data


@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...), ctx: AppContext = Depends(get_ctx)):
    content = await _read_upload(file, ctx)
    try:
        df = importer.parse_file(file.filename or "", content, ctx.config.max_upload_bytes,
                                 ctx.config.max_import_rows)
    except importer.ImportError_ as e:
        raise HTTPException(422, str(e))
    cols = list(df.columns)
    return {"columns": cols, "mapping": importer.detect_mapping(cols), "rows": len(df),
            "sample": df.head(5).fillna("").to_dict(orient="records")}


@router.post("/import")
async def import_contacts(file: UploadFile = File(...), mapping: str = Form(...), country: str | None = Form(None), attest_consent: bool = Form(False),
                          ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    content = await _read_upload(file, ctx)
    try:
        mapping_d = json.loads(mapping)
        if not isinstance(mapping_d, dict):
            raise ValueError
        df = importer.parse_file(file.filename or "", content, ctx.config.max_upload_bytes,
                                 ctx.config.max_import_rows)
        region = (country or get_settings(db, ctx.config)["default_country"]).upper()
        res = importer.import_dataframe(db, df, mapping_d, region, (file.filename or "upload")[:100], attest_consent)
    except (importer.ImportError_, ValueError) as e:
        raise HTTPException(422, str(e) or "Invalid mapping")
    return res.__dict__


def _filtered(q, search, status):
    if search:
        like = f"%{search.lower()}%"
        q = q.where(or_(func.lower(Contact.name).like(like), Contact.phone_e164.like(like),
                        func.lower(Contact.company).like(like), func.lower(Contact.email).like(like),
                        Contact.phone_raw.like(like)))
    if status == "invalid":
        q = q.where(Contact.phone_valid.is_(False))
    elif status == "no_consent":
        q = q.where(Contact.consent.is_(False))
    elif status == "excluded":
        q = q.where(Contact.selected.is_(False))
    elif status == "eligible":
        q = q.where(Contact.phone_valid.is_(True), Contact.consent.is_(True), Contact.opted_out.is_(False),
                    Contact.selected.is_(True))
    return q


@router.get("")
def list_contacts(search: str = "", status: str = "", page: int = Query(1, ge=1), page_size: int = Query(50, le=500),
                  db: Session = Depends(get_db)):
    base = _filtered(select(Contact), search, status)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.scalars(base.order_by(Contact.id).offset((page - 1) * page_size).limit(page_size)).all()
    stats = {
        "total": db.scalar(select(func.count()).select_from(Contact)),
        "invalid": db.scalar(select(func.count()).select_from(Contact).where(Contact.phone_valid.is_(False))),
        "no_consent": db.scalar(select(func.count()).select_from(Contact).where(Contact.consent.is_(False))),
        "eligible": db.scalar(select(func.count()).select_from(_filtered(select(Contact), "", "eligible").subquery())),
    }
    return {"items": [ContactOut.model_validate(c).model_dump(mode="json") for c in rows], "total": total,
            "stats": stats}


@router.post("", response_model=ContactOut, status_code=201)
def add_contact(body: ContactIn, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    region = (body.country or get_settings(db, ctx.config)["default_country"]).upper()
    pr = normalize_phone(body.phone, region)
    if pr.valid and db.scalar(select(Contact.id).where(Contact.phone_e164 == pr.e164)):
        raise HTTPException(409, "A contact with this phone number already exists")
    c = Contact(name=body.name.strip(), phone_raw=body.phone.strip(), phone_e164=pr.e164 if pr.valid else None,
                phone_valid=pr.valid, invalid_reason=None if pr.valid else pr.reason, email=body.email.strip(),
                company=body.company.strip(), custom_field_1=body.custom_field_1.strip(),
                custom_field_2=body.custom_field_2.strip(), consent=body.consent, source="manual",
                consent_source="manual entry" if body.consent else None,
                consent_at=utcnow() if body.consent else None)
    db.add(c)
    db.commit()
    return c


@router.patch("/{contact_id}", response_model=ContactOut)
def patch_contact(contact_id: int, body: ContactPatch, ctx: AppContext = Depends(get_ctx),
                  db: Session = Depends(get_db)):
    c = db.get(Contact, contact_id)
    if not c:
        raise HTTPException(404, "Contact not found")
    data = body.model_dump(exclude_unset=True)
    if "phone" in data:
        pr = normalize_phone(data.pop("phone"), get_settings(db, ctx.config)["default_country"])
        if pr.valid and db.scalar(select(Contact.id).where(Contact.phone_e164 == pr.e164, Contact.id != c.id)):
            raise HTTPException(409, "A contact with this phone number already exists")
        c.phone_e164, c.phone_valid = (pr.e164 if pr.valid else None), pr.valid
        c.invalid_reason = None if pr.valid else pr.reason
    if "consent" in data:
        c.consent_source = "manual edit" if data["consent"] else None
        c.consent_at = utcnow() if data["consent"] else None
    for k, v in data.items():
        setattr(c, k, v.strip() if isinstance(v, str) else v)
    db.commit()
    return c


@router.post("/bulk")
def bulk(body: BulkAction, db: Session = Depends(get_db)):
    q = select(Contact)
    if body.ids is not None:
        q = q.where(Contact.id.in_(body.ids))
    contacts = db.scalars(q).all()
    if body.action == "delete":
        ids = [c.id for c in contacts]
        db.execute(delete(Contact).where(Contact.id.in_(ids)))
    elif body.action in ("select", "exclude"):
        for c in contacts:
            c.selected = body.action == "select"
    elif body.action == "grant_consent":
        if not body.attest:
            raise HTTPException(422, "You must attest that these contacts have opted in to receive WhatsApp messages")
        for c in contacts:
            c.consent, c.consent_source, c.consent_at = True, "bulk attestation by operator", utcnow()
    elif body.action == "revoke_consent":
        for c in contacts:
            c.consent, c.consent_source, c.consent_at = False, None, None
    elif body.action == "opt_out":
        for c in contacts:
            c.opted_out, c.selected = True, False
    else:
        raise HTTPException(422, "Unknown action")
    db.commit()
    return {"affected": len(contacts)}


@router.get("/export-invalid")
def export_invalid(format: str = "csv", db: Session = Depends(get_db)):
    rows = db.scalars(select(Contact).where(Contact.phone_valid.is_(False)).order_by(Contact.id)).all()
    data, mime, ext = reports.export(["name", "phone", "email", "company", "reason"],
                                     [[c.name, c.phone_raw, c.email, c.company, c.invalid_reason or ""] for c in rows],
                                     format, "Invalid contacts")
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="invalid_contacts.{ext}"'})
