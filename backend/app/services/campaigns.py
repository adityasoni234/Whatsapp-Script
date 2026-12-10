from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.models import (ATTEMPTED_STATUSES, PENDING, SENT_STATUSES, SKIPPED, Campaign, Card, Contact, Recipient,
                             RecipientEvent, Template, utcnow)
from . import templating
from .state import transition

MAX_CAPTION = 1000  # WhatsApp captions are limited; stay safely below it
AVG_SEND_SECONDS = 10  # used only for the ETA estimate


class CampaignValidationError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def message_hash(phone: str, message: str) -> str:
    return hashlib.sha256(f"{phone}\n{message}".encode()).hexdigest()


def log_event(session: Session, rec: Recipient, detail: str | None = None) -> None:
    session.add(RecipientEvent(recipient_id=rec.id, campaign_id=rec.campaign_id, status=rec.status,
                               detail=(detail or rec.error_detail or rec.skip_reason or "")[:500] or None))


def create_campaign(session: Session, name: str, template: Template, interval_seconds: int,
                    skip_already_messaged: bool = True, contact_ids: list[int] | None = None,
                    use_cards: bool = False) -> Campaign:
    """VALIDATING step: builds the recipient list and per-contact message. Blocking problems raise."""
    problems = templating.validate_body(template.body)
    if template.image_file and len(template.body) > MAX_CAPTION:
        problems.append(f"With an image the message is sent as a caption and must be under {MAX_CAPTION} characters")
    if problems:
        raise CampaignValidationError(problems)
    campaign = Campaign(name=name.strip() or f"Campaign {utcnow():%Y-%m-%d %H:%M}", template_id=template.id,
                        template_name=template.name, template_body=templating.sanitize(template.body),
                        interval_seconds=interval_seconds, status="IDLE",
                        image_file=None if use_cards else template.image_file, cards_mode=use_cards)
    session.add(campaign)
    transition(campaign, "VALIDATING")
    session.flush()

    q = select(Contact).where(Contact.selected.is_(True)).order_by(Contact.id)
    if contact_ids is not None:
        q = q.where(Contact.id.in_(contact_ids))
    contacts = session.scalars(q).all()
    already = set()
    if skip_already_messaged:
        already = {(r.phone, r.message_hash) for r in session.execute(
            select(Recipient.phone, Recipient.message_hash).where(Recipient.status.in_(ATTEMPTED_STATUSES))).all()}
    cards = {k.phone_e164: k for k in session.scalars(select(Card)).all()} if use_cards else {}
    eligible = 0
    for c in contacts:
        phone = c.phone_e164 or c.phone_raw or "?"
        rendered = templating.render(campaign.template_body, templating.contact_values(c))
        skip = None
        if not c.phone_valid or not c.phone_e164:
            skip = f"Invalid phone: {c.invalid_reason or 'unknown'}"
        elif c.opted_out:
            skip = "Contact opted out"
        elif not c.consent:
            skip = "No recorded consent"
        elif campaign.image_file and len(rendered.text) > MAX_CAPTION:
            skip = f"Message too long for an image caption (>{MAX_CAPTION})"
        elif use_cards and c.phone_e164 not in cards:
            skip = "No card uploaded for this mobile number"
        elif not rendered.ok:
            skip = "Unresolved variables: " + ", ".join(rendered.empty_variables + rendered.unknown_variables)
        h = message_hash(phone, rendered.text)
        if not skip and skip_already_messaged and (phone, h) in already:
            skip = "Identical message already sent to this number"
        r = Recipient(campaign_id=campaign.id, contact_id=c.id, contact_name=c.name, phone=phone,
                      message=rendered.text if not skip or rendered.ok else "", message_hash=h,
                      status=SKIPPED if skip else PENDING, skip_reason=skip,
                      card_file=cards[c.phone_e164].file if use_cards and not skip else None,
                      card_sha256=cards[c.phone_e164].sha256 if use_cards and not skip else None)
        session.add(r)
        eligible += 0 if skip else 1
    if not contacts:
        raise CampaignValidationError(["No selected contacts"])
    if not eligible:
        raise CampaignValidationError(["No eligible contacts: every selected contact is invalid, lacks consent "
                                       "or has unresolved variables"])
    session.flush()
    for r in campaign.recipients:
        log_event(session, r, "created")
    transition(campaign, "AWAITING_APPROVAL")
    session.commit()
    return campaign


def counts(session: Session, campaign_id: int) -> dict[str, int]:
    rows = session.execute(select(Recipient.status, func.count()).where(Recipient.campaign_id == campaign_id)
                           .group_by(Recipient.status)).all()
    return {s: n for s, n in rows}


def snapshot(session: Session, campaign: Campaign, current: dict | None = None, pausing: bool = False) -> dict:
    c = counts(session, campaign.id)
    total = sum(c.values())
    skipped = c.get(SKIPPED, 0)
    eligible = total - skipped
    sent = sum(c.get(s, 0) for s in SENT_STATUSES)
    pending = c.get("PENDING", 0) + c.get("IN_PROGRESS", 0)
    failed = c.get("FAILED", 0)
    uncertain = c.get("UNCERTAIN", 0) + c.get("SEND_ATTEMPTED", 0)
    done = sent + failed + uncertain
    eta = pending * (campaign.interval_seconds + AVG_SEND_SECONDS) if campaign.status == "RUNNING" else None
    return {
        "id": campaign.id, "name": campaign.name, "status": campaign.status, "halt_reason": campaign.halt_reason,
        "template_name": campaign.template_name, "has_image": bool(campaign.image_file), "cards_mode": bool(campaign.cards_mode), "interval_seconds": campaign.interval_seconds,
        "total": total, "eligible": eligible, "pending": pending, "sent": sent, "failed": failed,
        "skipped": skipped, "uncertain": uncertain,
        "progress": round(done / eligible, 4) if eligible else 0.0,
        "eta_seconds": eta, "current": current, "pausing": pausing,
        "retryable": session.scalar(select(func.count()).select_from(Recipient).where(
            Recipient.campaign_id == campaign.id, Recipient.status == "FAILED", Recipient.safe_to_retry.is_(True))),
        "created_at": campaign.created_at.isoformat() + "Z",
        "approved_at": campaign.approved_at.isoformat() + "Z" if campaign.approved_at else None,
        "started_at": campaign.started_at.isoformat() + "Z" if campaign.started_at else None,
        "finished_at": campaign.finished_at.isoformat() + "Z" if campaign.finished_at else None,
        "breakdown": c,
    }


def prepare_retry(session: Session, campaign: Campaign) -> int:
    """Reset only *provably safe* failures to PENDING. UNCERTAIN / SEND_ATTEMPTED are never retried."""
    if campaign.status not in ("STOPPED", "FAILED", "COMPLETED", "PAUSED"):
        raise CampaignValidationError([f"Cannot retry while campaign is {campaign.status}"])
    recs = session.scalars(select(Recipient).where(
        Recipient.campaign_id == campaign.id, Recipient.status == "FAILED", Recipient.safe_to_retry.is_(True))).all()
    if not recs:
        raise CampaignValidationError(["No failed messages are eligible for a safe retry"])
    for r in recs:
        r.status, r.retry_count = PENDING, r.retry_count + 1
        r.error_code = r.error_detail = None
        r.safe_to_retry = False
        log_event(session, r, "queued for retry")
    if campaign.status == "PAUSED":
        transition(campaign, "STOPPED", "Stopped to prepare retry")
    transition(campaign, "AWAITING_APPROVAL")
    session.commit()
    return len(recs)


def sent_today(session: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    start = datetime(now.year, now.month, now.day)
    return session.scalar(select(func.count()).select_from(Recipient).where(
        Recipient.attempted_at >= start, Recipient.attempted_at < start + timedelta(days=1))) or 0
