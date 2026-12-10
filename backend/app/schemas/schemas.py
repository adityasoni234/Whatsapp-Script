from __future__ import annotations

from datetime import datetime
from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

UTC = Annotated[datetime, PlainSerializer(lambda d: d.isoformat() + "Z" if d else None, return_type=Optional[str])]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ContactOut(ORM):
    id: int
    name: str
    phone_raw: str
    phone_e164: Optional[str]
    phone_valid: bool
    invalid_reason: Optional[str]
    email: str
    company: str
    custom_field_1: str
    custom_field_2: str
    consent: bool
    consent_source: Optional[str]
    consent_at: Optional[UTC]
    opted_out: bool
    selected: bool
    source: str


class ContactIn(BaseModel):
    name: str = Field("", max_length=200)
    phone: str = Field(..., max_length=64)
    email: str = Field("", max_length=300)
    company: str = Field("", max_length=300)
    custom_field_1: str = Field("", max_length=500)
    custom_field_2: str = Field("", max_length=500)
    consent: bool = False
    country: Optional[str] = Field(None, max_length=2)


class ContactPatch(BaseModel):
    name: Optional[str] = Field(None, max_length=200)
    phone: Optional[str] = Field(None, max_length=64)
    email: Optional[str] = Field(None, max_length=300)
    company: Optional[str] = Field(None, max_length=300)
    custom_field_1: Optional[str] = Field(None, max_length=500)
    custom_field_2: Optional[str] = Field(None, max_length=500)
    consent: Optional[bool] = None
    opted_out: Optional[bool] = None
    selected: Optional[bool] = None


class BulkAction(BaseModel):
    ids: Optional[list[int]] = None  # None = all contacts matching `all_filter` semantics (all contacts)
    action: str  # select | exclude | delete | grant_consent | revoke_consent | opt_out
    attest: bool = False  # required for grant_consent


class TemplateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    body: str = Field(..., min_length=1, max_length=8000)


class TemplateOut(ORM):
    id: int
    name: str
    body: str
    image_file: Optional[str] = None
    created_at: UTC
    updated_at: UTC


class PreviewIn(BaseModel):
    body: str = Field(..., max_length=8000)
    contact_id: Optional[int] = None


class CampaignIn(BaseModel):
    name: str = Field("", max_length=200)
    template_id: int
    interval_seconds: Optional[int] = Field(None, ge=1, le=3600)
    skip_already_messaged: bool = True
    use_cards: bool = False  # each contact gets their own card image (matched by mobile number)
    contact_ids: Optional[list[int]] = None


class ApproveIn(BaseModel):
    confirm: bool
    expected_pending: int


class SettingsIn(BaseModel):
    default_country: Optional[str] = Field(None, min_length=2, max_length=2)
    interval_seconds: Optional[int] = Field(None, ge=1, le=3600)
    daily_limit: Optional[int] = Field(None, ge=1, le=100000)


class DeleteDataIn(BaseModel):
    confirm: str
    include_browser_session: bool = True
