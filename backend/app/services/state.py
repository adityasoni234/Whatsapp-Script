"""Campaign state machine. All status changes go through `transition`."""
from __future__ import annotations

from ..models.models import Campaign, utcnow

ALLOWED: dict[str, set[str]] = {
    "IDLE": {"VALIDATING"},
    "VALIDATING": {"AWAITING_APPROVAL", "FAILED", "IDLE"},
    "AWAITING_APPROVAL": {"RUNNING", "STOPPED"},
    "RUNNING": {"PAUSED", "STOPPED", "COMPLETED", "FAILED"},
    "PAUSED": {"RUNNING", "STOPPED"},
    # Terminal states can only be re-entered through an explicit new approval.
    "STOPPED": {"AWAITING_APPROVAL"},
    "FAILED": {"AWAITING_APPROVAL"},
    "COMPLETED": {"AWAITING_APPROVAL"},
}
TERMINAL = {"STOPPED", "COMPLETED", "FAILED"}


class InvalidTransition(Exception):
    pass


def can_transition(current: str, new: str) -> bool:
    return new in ALLOWED.get(current, set())


def transition(campaign: Campaign, new: str, reason: str | None = None) -> None:
    if not can_transition(campaign.status, new):
        raise InvalidTransition(f"{campaign.status} → {new} is not allowed")
    campaign.status = new
    campaign.halt_reason = reason if new in ("PAUSED", "FAILED", "STOPPED") else None
    now = utcnow()
    if new == "RUNNING" and campaign.started_at is None:
        campaign.started_at = now
    if new in TERMINAL:
        campaign.finished_at = now
    elif new == "RUNNING":
        campaign.finished_at = None
