from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models.models import Contact, Template
from ..schemas.schemas import PreviewIn, TemplateIn, TemplateOut
from ..services import templating
from .deps import AppContext, get_ctx, get_db

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("/variables")
def variables():
    return {"variables": list(templating.ALLOWED_VARIABLES)}


@router.get("", response_model=list[TemplateOut])
def list_templates(db: Session = Depends(get_db)):
    return db.scalars(select(Template).order_by(Template.name)).all()


def _validated(body: TemplateIn) -> str:
    clean = templating.sanitize(body.body)
    problems = templating.validate_body(clean)
    if problems:
        raise HTTPException(422, "; ".join(problems))
    return clean


@router.post("", response_model=TemplateOut, status_code=201)
def create_template(body: TemplateIn, db: Session = Depends(get_db)):
    t = Template(name=body.name.strip(), body=_validated(body))
    db.add(t)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A template with this name already exists")
    return t


@router.put("/{template_id}", response_model=TemplateOut)
def update_template(template_id: int, body: TemplateIn, db: Session = Depends(get_db)):
    t = db.get(Template, template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    t.name, t.body = body.name.strip(), _validated(body)
    if t.image_file and len(t.body) > 1000:
        raise HTTPException(422, "With an image the message is a caption and must be under 1000 characters")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A template with this name already exists")
    return t


@router.delete("/{template_id}", status_code=204)
def delete_template(template_id: int, db: Session = Depends(get_db)):
    t = db.get(Template, template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    db.delete(t)
    db.commit()


@router.post("/preview")
def preview(body: PreviewIn, db: Session = Depends(get_db)):
    problems = templating.validate_body(body.body)
    contact = db.get(Contact, body.contact_id) if body.contact_id else None
    if body.contact_id and not contact:
        raise HTTPException(404, "Contact not found")
    if contact is None:
        contact = Contact(name="Alex Example", phone_e164="+10000000000", email="alex@example.com",
                          company="Example Co", custom_field_1="Custom 1", custom_field_2="Custom 2")
    r = templating.render(body.body, templating.contact_values(contact))
    return {"text": r.text, "length": len(r.text), "problems": problems, "unknown_variables": r.unknown_variables,
            "empty_variables": r.empty_variables, "sample": body.contact_id is None,
            "variables_used": templating.extract_variables(body.body)}


# ---- optional image attachment (sent with the message text as its caption) -----------------------------------------
MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _image_kind(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


@router.post("/{template_id}/image", response_model=TemplateOut)
async def upload_image(template_id: int, file: UploadFile = File(...), ctx: AppContext = Depends(get_ctx),
                       db: Session = Depends(get_db)):
    t = db.get(Template, template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    data = await file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(422, "Image too large (limit 5 MB)")
    kind = _image_kind(data)
    if not kind:
        raise HTTPException(422, "Only JPG, PNG or WebP images are supported")
    if len(t.body) > 1000:
        raise HTTPException(422, "With an image the message is a caption and must be under 1000 characters")
    name = f"{hashlib.sha256(data).hexdigest()[:32]}.{kind}"  # content-addressed: immutable, safe to share
    ctx.config.media_dir.mkdir(parents=True, exist_ok=True)
    (ctx.config.media_dir / name).write_bytes(data)
    t.image_file = name
    db.commit()
    return t


@router.delete("/{template_id}/image", response_model=TemplateOut)
def remove_image(template_id: int, db: Session = Depends(get_db)):
    t = db.get(Template, template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    t.image_file = None  # file is kept: running/past campaigns may still reference it
    db.commit()
    return t


@router.get("/{template_id}/image")
def get_image(template_id: int, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)):
    t = db.get(Template, template_id)
    if not t or not t.image_file or not (ctx.config.media_dir / t.image_file).is_file():
        raise HTTPException(404, "No image")
    return FileResponse(ctx.config.media_dir / t.image_file)
