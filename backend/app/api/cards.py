"""Personal cards: upload images named by mobile number (9876543210.png), one card per number."""
from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models.models import Card, Contact
from ..services.phone import normalize_phone
from ..services.settings import get_settings
from .deps import AppContext, get_ctx, get_db
from .templates import MAX_IMAGE_BYTES, _image_kind

router = APIRouter(prefix="/cards", tags=["cards"])
MAX_FILES = 1000
MAX_ZIP_BYTES = 200 * 1024 * 1024


def _items(uploads: list[tuple[str, bytes]], rejected: list[dict]) -> list[tuple[str, bytes]]:
    """Expands zip files into (basename, bytes); everything else passes through."""
    out: list[tuple[str, bytes]] = []
    for name, data in uploads:
        if data[:4] == b"PK\x03\x04":
            try:
                z = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile:
                rejected.append({"file": name, "reason": "Not a valid zip file"})
                continue
            if sum(i.file_size for i in z.infolist()) > MAX_ZIP_BYTES or len(z.infolist()) > MAX_FILES:
                rejected.append({"file": name, "reason": "Zip is too large"})
                continue
            for info in z.infolist():
                base = PurePosixPath(info.filename).name
                if info.is_dir() or not base or base.startswith(".") or "__MACOSX" in info.filename:
                    continue
                if info.file_size > MAX_IMAGE_BYTES:
                    rejected.append({"file": base, "reason": "Image too large (limit 5 MB)"})
                    continue
                out.append((base, z.read(info)))
        else:
            out.append((PurePosixPath(name or "").name, data))
    return out


@router.post("")
async def upload_cards(files: list[UploadFile] = File(...), ctx: AppContext = Depends(get_ctx),
                       db: Session = Depends(get_db)):
    region = get_settings(db, ctx.config)["default_country"]
    rejected: list[dict] = []
    raw: list[tuple[str, bytes]] = []
    for f in files:
        data = await f.read(MAX_ZIP_BYTES + 1)
        if len(data) > MAX_ZIP_BYTES:
            rejected.append({"file": f.filename, "reason": "File too large"})
            continue
        raw.append((f.filename or "", data))
    items = _items(raw, rejected)
    if len(items) > MAX_FILES:
        raise HTTPException(422, f"Too many files (limit {MAX_FILES} per upload)")
    ctx.config.media_dir.mkdir(parents=True, exist_ok=True)
    saved = replaced = 0
    seen: dict[str, str] = {}
    for name, data in items:
        stem = name.rsplit(".", 1)[0]
        pr = normalize_phone(stem, region)
        if not pr.valid:
            rejected.append({"file": name, "reason": "File name must be the mobile number, e.g. 9876543210.png"})
            continue
        if len(data) > MAX_IMAGE_BYTES:
            rejected.append({"file": name, "reason": "Image too large (limit 5 MB)"})
            continue
        kind = _image_kind(data)
        if not kind:
            rejected.append({"file": name, "reason": "Only JPG, PNG or WebP images are supported"})
            continue
        if pr.e164 in seen:
            rejected.append({"file": name, "reason": f"Same number as {seen[pr.e164]} in this upload"})
            continue
        seen[pr.e164] = name
        sha = hashlib.sha256(data).hexdigest()
        stored = f"{sha[:32]}.{kind}"
        (ctx.config.media_dir / stored).write_bytes(data)
        existing = db.scalar(select(Card).where(Card.phone_e164 == pr.e164))
        if existing:
            existing.file, existing.sha256, existing.original_name = stored, sha, name[:300]
            replaced += 1
        else:
            db.add(Card(phone_e164=pr.e164, file=stored, sha256=sha, original_name=name[:300]))
            saved += 1
    db.commit()
    return {"saved": saved, "replaced": replaced, "rejected": rejected}


@router.get("")
def list_cards(db: Session = Depends(get_db)):
    names = {c.phone_e164: c.name for c in db.scalars(select(Contact).where(Contact.phone_e164.is_not(None))).all()}
    cards = db.scalars(select(Card).order_by(Card.phone_e164)).all()
    have = {c.phone_e164 for c in cards}
    return {
        "cards": [{"id": c.id, "phone": c.phone_e164, "original_name": c.original_name,
                   "contact_name": names.get(c.phone_e164)} for c in cards],
        "contacts_without_card": [{"name": n, "phone": p} for p, n in names.items() if p not in have],
    }


@router.get("/{card_id}/file")
def card_file(card_id: int, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    c = db.get(Card, card_id)
    if not c or not (ctx.config.media_dir / c.file).is_file():
        raise HTTPException(404, "No such card")
    return FileResponse(ctx.config.media_dir / c.file)


@router.delete("/{card_id}", status_code=204)
def delete_card(card_id: int, db: Session = Depends(get_db)):
    db.execute(delete(Card).where(Card.id == card_id))  # the file stays: past campaigns may reference it
    db.commit()
