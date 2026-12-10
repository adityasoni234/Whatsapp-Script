"""Sequential campaign engine.

Invariants
* At most one campaign runs, and at most one contact is processed at a time.
* Every recipient transition is committed before the next side effect.
* `SEND_ATTEMPTED` is committed *before* the send click. Anything that happens after it and is not proven by the
  interface becomes `UNCERTAIN`, which is never retried automatically.
* Stop / pause are honoured at checkpoints; the last checkpoint is immediately *before* the send click, where the
  in-flight recipient is reverted to PENDING (nothing was sent).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..core.logging import log
from ..models.models import (DELIVERED_VISIBLE, FAILED, IN_PROGRESS, PENDING, READ_VISIBLE, SEND_ATTEMPTED,
                             SENT_CONFIRMED, UNCERTAIN, Campaign, Recipient, utcnow)
from ..services import campaigns as svc
from ..services.events import EventBus
from ..services.state import InvalidTransition, transition
from .base import OpenResult, WhatsAppAdapter
from .errors import AutomationError, SendEvidence

logger = logging.getLogger("wa.engine")
NAV_GAP_SECONDS = 2.0  # minimum gap between chats that did not result in a send attempt


class EngineError(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


class CampaignEngine:
    def __init__(self, session_factory: sessionmaker, adapter: WhatsAppAdapter, bus: EventBus,
                 get_settings: Callable[[Session], dict], nav_gap: float = NAV_GAP_SECONDS,
                 media_dir=None):
        self.sf, self.adapter, self.bus, self.get_settings, self.nav_gap = session_factory, adapter, bus, \
            get_settings, nav_gap
        self._task: asyncio.Task | None = None
        self._active_id: int | None = None
        self._stop = False
        self._pause = False
        self._wake = asyncio.Event()
        self._current: dict | None = None
        self._lock = asyncio.Lock()
        self.media_dir = media_dir

    # ---- public API -----------------------------------------------------------------------------------------
    @property
    def active_campaign_id(self) -> int | None:
        return self._active_id if self._task and not self._task.done() else None

    async def approve_and_start(self, campaign_id: int, expected_pending: int) -> dict:
        """The explicit, campaign-level approval. Re-checks the actual state before starting."""
        async with self._lock:
            self._ensure_idle()
            with self.sf() as s:
                c = self._get(s, campaign_id)
                if c.status != "AWAITING_APPROVAL":
                    raise EngineError(f"Campaign is {c.status}; only campaigns awaiting approval can be approved")
                pending = s.query(Recipient).filter_by(campaign_id=c.id, status=PENDING).count()
                if pending != expected_pending:
                    raise EngineError(f"Approval is for {expected_pending} messages but {pending} are pending; "
                                      "review the campaign again")
            await self._preflight()
            with self.sf() as s:
                c = self._get(s, campaign_id)
                if c.cards_mode:
                    bad = [r.contact_name or r.phone for r in s.query(Recipient).filter_by(campaign_id=c.id, status=PENDING)
                           if self._recipient_image(c, r) is False]
                    if bad:
                        raise EngineError(f"Card file missing or changed for: {', '.join(bad[:5])}")
                elif self._image_path(c) is False:
                    raise EngineError("The campaign's image file is missing; re-attach it to the template")
                c.approved_at = utcnow()
                self._reconcile(s, c)
                transition(c, "RUNNING")
                s.commit()
            return self._launch(campaign_id)

    async def pause(self, campaign_id: int) -> dict:
        self._require_active(campaign_id)
        self._pause = True
        self._wake.set()
        self._publish(campaign_id)
        return self.snapshot(campaign_id)

    async def resume(self, campaign_id: int) -> dict:
        async with self._lock:
            self._ensure_idle()
            with self.sf() as s:
                c = self._get(s, campaign_id)
                if c.status != "PAUSED":
                    raise EngineError(f"Campaign is {c.status}, not PAUSED")
            await self._preflight()  # resume only after checking the actual state
            with self.sf() as s:
                c = self._get(s, campaign_id)
                self._reconcile(s, c)
                transition(c, "RUNNING")
                s.commit()
            return self._launch(campaign_id)

    async def stop(self, campaign_id: int) -> dict:
        """Stop one campaign (also the emergency stop for the active one)."""
        if self.active_campaign_id == campaign_id:
            self._stop = True
            self._wake.set()
            await self._await_task()
        else:
            with self.sf() as s:
                c = self._get(s, campaign_id)
                if c.status in ("PAUSED", "AWAITING_APPROVAL"):
                    self._reconcile(s, c)
                    transition(c, "STOPPED", "Stopped by user")
                    s.commit()
                elif c.status != "STOPPED":
                    raise EngineError(f"Campaign is {c.status}; nothing to stop")
        self._publish(campaign_id)
        return self.snapshot(campaign_id)

    async def emergency_stop(self) -> dict:
        """Global STOP: stops whatever is running (or paused) right now."""
        stopped = []
        active = self.active_campaign_id
        if active:
            stopped.append(active)
            self._stop = True
            self._wake.set()
            await self._await_task()
        with self.sf() as s:
            for c in s.scalars(select(Campaign).where(Campaign.status.in_(("PAUSED", "RUNNING")))).all():
                if c.status == "RUNNING":  # orphaned (task died); make the DB truthful
                    c.status = "PAUSED"
                self._reconcile(s, c)
                transition(c, "STOPPED", "Emergency stop")
                stopped.append(c.id)
            s.commit()
        for cid in set(stopped):
            self._publish(cid)
        return {"stopped": sorted(set(stopped))}

    def recover_after_restart(self) -> list[int]:
        """Called once at startup: nothing is running, so make persisted state truthful."""
        touched = []
        with self.sf() as s:
            for c in s.scalars(select(Campaign).where(Campaign.status == "RUNNING")).all():
                self._reconcile(s, c)
                transition(c, "PAUSED", "Application restarted – review before resuming")
                touched.append(c.id)
            s.commit()
        return touched

    def snapshot(self, campaign_id: int) -> dict:
        with self.sf() as s:
            c = self._get(s, campaign_id)
            cur = self._current if self._active_id == campaign_id else None
            return svc.snapshot(s, c, current=cur, pausing=self._pause and self.active_campaign_id == campaign_id)

    async def shutdown(self) -> None:
        if self.active_campaign_id:
            self._pause = True
            self._wake.set()
            await self._await_task()

    # ---- internals ------------------------------------------------------------------------------------------
    def _get(self, s: Session, cid: int) -> Campaign:
        c = s.get(Campaign, cid)
        if not c:
            raise EngineError("Campaign not found", 404)
        return c

    def _image_path(self, c: Campaign):
        """None = no image; False = image expected but missing; else the file path."""
        if not c.image_file:
            return None
        p = (self.media_dir / c.image_file) if self.media_dir else None
        return str(p) if p and p.is_file() else False

    def _recipient_image(self, c: Campaign, r: Recipient):
        """Per-recipient image. In cards mode it must be exactly the card frozen for THIS recipient at creation:
        same file, same fingerprint. Anything else returns False (nothing is sent)."""
        if not c.cards_mode:
            return self._image_path(c)
        if not r.card_file or not r.card_sha256 or not self.media_dir:
            return False
        p = self.media_dir / r.card_file
        try:
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != r.card_sha256:
                return False
        except OSError:
            return False
        return str(p)

    def _ensure_idle(self) -> None:
        if self.active_campaign_id:
            raise EngineError("Another campaign is already running; only one can run at a time")

    def _require_active(self, cid: int) -> None:
        if self.active_campaign_id != cid:
            raise EngineError("Campaign is not running")

    async def _preflight(self) -> None:
        try:
            await self.adapter.ensure_ready()
        except AutomationError as e:
            raise EngineError(f"Cannot start: {e.message}") from e

    def _reconcile(self, s: Session, c: Campaign) -> None:
        """Make persisted recipient state truthful after a halt/crash. Never re-queues a possible send."""
        for r in s.scalars(select(Recipient).where(Recipient.campaign_id == c.id,
                                                   Recipient.status.in_((IN_PROGRESS, SEND_ATTEMPTED)))).all():
            if r.status == IN_PROGRESS:
                r.status = PENDING  # the send click was never reached
                svc.log_event(s, r, "reverted to pending after interruption")
            else:
                r.status, r.safe_to_retry = UNCERTAIN, False
                r.error_code = "SEND_UNCERTAIN"
                r.error_detail = "Interrupted after the send click; outcome unknown – check the chat manually"
                svc.log_event(s, r)

    def _launch(self, cid: int) -> dict:
        self._stop = self._pause = False
        self._wake.clear()
        self._active_id = cid
        self._task = asyncio.create_task(self._run(cid))
        self._publish(cid)
        return self.snapshot(cid)

    async def _await_task(self) -> None:
        if self._task:
            try:
                await self._task
            except Exception:  # noqa: BLE001 - already recorded by _run
                pass

    def _publish(self, cid: int) -> None:
        try:
            self.bus.publish({"type": "campaign", "campaign": self.snapshot(cid)})
        except EngineError:
            pass

    async def _sleep(self, seconds: float) -> None:
        if seconds <= 0:
            return
        try:
            await asyncio.wait_for(self._wake.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    def _set_campaign(self, cid: int, new: str, reason: str | None = None) -> None:
        with self.sf() as s:
            c = self._get(s, cid)
            try:
                transition(c, new, reason)
            except InvalidTransition:
                log(logger, logging.ERROR, "invalid transition", campaign=cid, frm=c.status, to=new)
                return
            s.commit()
        log(logger, logging.INFO, "campaign state", campaign=cid, state=new, reason=reason)

    async def _run(self, cid: int) -> None:
        try:
            while True:
                if self._stop:
                    return self._finish(cid, "STOPPED", "Stopped by user")
                if self._pause:
                    return self._finish(cid, "PAUSED", "Paused by user")
                with self.sf() as s:
                    rec = s.scalars(select(Recipient).where(Recipient.campaign_id == cid, Recipient.status == PENDING)
                                    .order_by(Recipient.id).limit(1)).first()
                    interval = self._get(s, cid).interval_seconds
                    rid = rec.id if rec else None
                if rid is None:
                    return self._finish(cid, "COMPLETED")
                self._wake.clear()
                outcome = await self._process(cid, rid)
                self._current = None
                self._publish(cid)
                if outcome.get("halt"):
                    return self._finish(cid, "FAILED" if outcome.get("fatal") else "PAUSED", outcome["halt"])
                if outcome.get("reverted"):
                    continue  # stop/pause was requested before sending; loop top handles it
                await self._sleep(interval if outcome.get("attempted") else self.nav_gap)
        except asyncio.CancelledError:
            self._finish(cid, "PAUSED", "Interrupted")
            raise
        except Exception as e:  # noqa: BLE001
            log(logger, logging.ERROR, "engine crashed", campaign=cid, error=type(e).__name__)
            with self.sf() as s:
                c = self._get(s, cid)
                self._reconcile(s, c)
                s.commit()
            self._finish(cid, "FAILED", f"Internal error: {type(e).__name__}")
        finally:
            self._current = None

    def _finish(self, cid: int, state: str, reason: str | None = None) -> None:
        with self.sf() as s:
            c = self._get(s, cid)
            self._reconcile(s, c)
            s.commit()
        self._set_campaign(cid, state, reason)
        self._active_id = None
        self._publish(cid)

    # ---- per-recipient pipeline -------------------------------------------------------------------------------
    def _update(self, rid: int, status: str, **fields) -> None:
        with self.sf() as s:
            r = s.get(Recipient, rid)
            r.status = status
            for k, v in fields.items():
                setattr(r, k, v)
            if status in (FAILED, SENT_CONFIRMED, DELIVERED_VISIBLE, READ_VISIBLE, UNCERTAIN):
                r.completed_at = utcnow()
            svc.log_event(s, r, fields.get("error_detail") or fields.get("ui_confirmation"))
            s.commit()

    async def _process(self, cid: int, rid: int) -> dict:
        with self.sf() as s:
            r = s.get(Recipient, rid)
            phone, message, name = r.phone, r.message, r.contact_name
            image = self._recipient_image(s.get(Campaign, cid), r)
        digits = phone.lstrip("+")
        self._current = {"recipient_id": rid, "name": name, "phone": phone, "step": "starting"}
        self._update(rid, IN_PROGRESS)
        self._publish(cid)
        attempted = False
        try:
            self._current["step"] = "checking WhatsApp"
            await self.adapter.ensure_ready()
            self._current["step"] = "opening chat"
            if await self.adapter.open_chat(digits) == OpenResult.INVALID_NUMBER:
                self._update(rid, FAILED, error_code="INVALID_NUMBER", safe_to_retry=False,
                             error_detail="WhatsApp reports this number is invalid or not on WhatsApp")
                return {}
            await self.adapter.check_blockers()
            self._current["step"] = "verifying recipient"
            evidence = await self.adapter.verify_recipient(digits)
            self._current["step"] = "inserting message"
            if image is False:
                raise AutomationError("IMAGE_MISSING", "The image for this message is missing or does not match the approved card",
                                      safe_to_retry=True)
            await self.adapter.insert_message(message, image)

            # Final checkpoint before the irreversible step.
            if self._stop or self._pause:
                await self.adapter.clear_composer()
                self._update(rid, PENDING)
                return {"reverted": True}
            if self._daily_limit_reached():
                await self.adapter.clear_composer()
                self._update(rid, PENDING)
                return {"halt": "Daily sending limit reached (see Settings)", "reverted": True}
            await self.adapter.check_blockers()

            baseline = await self.adapter.outgoing_marker()
            self._current["step"] = "sending"
            self._update(rid, SEND_ATTEMPTED, attempted_at=utcnow(), ui_confirmation=f"recipient: {evidence}")
            attempted = True
            await self.adapter.press_send()
            self._current["step"] = "confirming"
            ev: SendEvidence = await self.adapter.confirm_sent(message, baseline)
            status = {"sent": SENT_CONFIRMED, "delivered": DELIVERED_VISIBLE, "read": READ_VISIBLE}[ev.level]
            self._update(rid, status, ui_confirmation=f"recipient: {evidence}; {ev.detail}", error_code=None,
                         error_detail=None)
            return {"attempted": True}
        except asyncio.CancelledError:
            if attempted:
                self._update(rid, UNCERTAIN, error_code="SEND_UNCERTAIN", safe_to_retry=False,
                             error_detail="Interrupted after the send click; outcome unknown")
            raise
        except AutomationError as e:
            return await self._handle_error(rid, e, attempted)
        except Exception as e:  # noqa: BLE001
            log(logger, logging.ERROR, "unexpected error", campaign=cid, recipient=rid, error=type(e).__name__)
            return await self._handle_error(
                rid, AutomationError("UNEXPECTED", f"Unexpected error: {type(e).__name__}"), attempted)

    async def _handle_error(self, rid: int, e: AutomationError, attempted: bool) -> dict:
        if attempted:
            # Click happened (or may have): never claim failure, never retry.
            self._update(rid, UNCERTAIN, error_code="SEND_UNCERTAIN", safe_to_retry=False,
                         error_detail=f"{e.code}: {e.message}"[:500])
            return {"attempted": True, "halt": "Send outcome uncertain – check the chat in WhatsApp before resuming"}
        await self.adapter.clear_composer()
        self._update(rid, FAILED, error_code=e.code, safe_to_retry=e.safe_to_retry, error_detail=e.message[:500])
        log(logger, logging.WARNING, "recipient failed", recipient=rid, code=e.code)
        if e.halts_campaign:
            return {"halt": f"{e.code}: {e.message}"[:300], "fatal": e.fatal}
        return {}

    def _daily_limit_reached(self) -> bool:
        with self.sf() as s:
            return svc.sent_today(s) >= self.get_settings(s)["daily_limit"]
