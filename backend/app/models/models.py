from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (Boolean, DateTime, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# ---- constants -------------------------------------------------------------------------------------------------
CAMPAIGN_STATES = ["IDLE", "VALIDATING", "AWAITING_APPROVAL", "RUNNING", "PAUSED", "STOPPED", "COMPLETED", "FAILED"]

PENDING, IN_PROGRESS, SEND_ATTEMPTED = "PENDING", "IN_PROGRESS", "SEND_ATTEMPTED"
SENT_CONFIRMED, DELIVERED_VISIBLE, READ_VISIBLE = "SENT_CONFIRMED", "DELIVERED_VISIBLE", "READ_VISIBLE"
FAILED, SKIPPED, UNCERTAIN = "FAILED", "SKIPPED", "UNCERTAIN"
RECIPIENT_STATUSES = [PENDING, IN_PROGRESS, SEND_ATTEMPTED, SENT_CONFIRMED, DELIVERED_VISIBLE, READ_VISIBLE,
                      FAILED, SKIPPED, UNCERTAIN]
SENT_STATUSES = (SENT_CONFIRMED, DELIVERED_VISIBLE, READ_VISIBLE)
# Statuses meaning "a message may have left this machine" – used for duplicate protection.
ATTEMPTED_STATUSES = (SEND_ATTEMPTED, UNCERTAIN) + SENT_STATUSES


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Contact(Base):
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    phone_raw: Mapped[str] = mapped_column(String(64), default="")
    phone_e164: Mapped[Optional[str]] = mapped_column(String(20), unique=True, nullable=True)
    phone_valid: Mapped[bool] = mapped_column(Boolean, default=False)
    invalid_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    email: Mapped[str] = mapped_column(String(300), default="")
    company: Mapped[str] = mapped_column(String(300), default="")
    custom_field_1: Mapped[str] = mapped_column(String(500), default="")
    custom_field_2: Mapped[str] = mapped_column(String(500), default="")
    consent: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_source: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    consent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)
    selected: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(200), default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Template(Base):
    __tablename__ = "templates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    body: Mapped[str] = mapped_column(Text)
    image_file: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    template_id: Mapped[Optional[int]] = mapped_column(ForeignKey("templates.id", ondelete="SET NULL"), nullable=True)
    template_name: Mapped[str] = mapped_column(String(200), default="")
    template_body: Mapped[str] = mapped_column(Text, default="")
    image_file: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    cards_mode: Mapped[bool] = mapped_column(Boolean, default=False)  # each recipient gets their own card image
    status: Mapped[str] = mapped_column(String(32), default="IDLE", index=True)
    interval_seconds: Mapped[int] = mapped_column(Integer, default=30)
    halt_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    recipients: Mapped[list["Recipient"]] = relationship(back_populates="campaign", cascade="all, delete-orphan",
                                                         passive_deletes=True)


class Recipient(Base):
    __tablename__ = "recipients"
    __table_args__ = (UniqueConstraint("campaign_id", "phone", name="uq_recipient_campaign_phone"),
                      Index("ix_recipient_campaign_status", "campaign_id", "status"))
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    contact_id: Mapped[Optional[int]] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    contact_name: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text, default="")
    message_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    card_file: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)  # frozen at campaign creation
    card_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default=PENDING)
    skip_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    error_detail: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    safe_to_retry: Mapped[bool] = mapped_column(Boolean, default=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    ui_confirmation: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    attempted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    campaign: Mapped[Campaign] = relationship(back_populates="recipients")
    events: Mapped[list["RecipientEvent"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class RecipientEvent(Base):
    """Append-only audit trail of every status change (keeps history across retries)."""
    __tablename__ = "recipient_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey("recipients.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[int] = mapped_column(Integer, index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(24))
    detail: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class Card(Base):
    """A personal card image, identified by the mobile number in its filename (e.g. 9876543210.png)."""
    __tablename__ = "cards"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone_e164: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    file: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64))
    original_name: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(500))
