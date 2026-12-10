"""Campaign engine behaviour against the mocked WhatsApp interface."""
import asyncio

import pytest
from sqlalchemy import select

from app.automation.engine import EngineError
from app.models.models import Recipient, RecipientEvent, Template
from app.services import campaigns as svc
from conftest import make_contacts

BODY = "Hello {{name}} from {{company}}!"


def new_campaign(db, n=3, body=BODY, **kw):
    contacts = make_contacts(db, n)
    t = Template(name=f"t{n}{body[:3]}", body=body)
    db.add(t); db.commit()
    c = svc.create_campaign(db, "test", t, 0, **kw)
    return c, contacts


def statuses(db, cid):
    db.expire_all()
    return {r.phone: r.status for r in db.scalars(select(Recipient).where(Recipient.campaign_id == cid))}


async def run_to_end(engine, cid, n):
    await engine.approve_and_start(cid, n)
    await engine._task


async def test_happy_path_sequential_and_recorded(ctx, db, fake):
    c, contacts = new_campaign(db)
    fake.level = "delivered"
    await run_to_end(ctx.engine, c.id, 3)
    db.refresh(c)
    assert c.status == "COMPLETED" and c.approved_at
    assert [p for p, _ in fake.sent] == [x.phone_e164.lstrip("+") for x in contacts]   # strictly in order, once each
    assert fake.sent[0][1] == "Hello Test User 0 from Acme!"
    r = db.scalars(select(Recipient).where(Recipient.campaign_id == c.id)).first()
    assert r.status == "DELIVERED_VISIBLE" and "fake bubble" in r.ui_confirmation and r.attempted_at
    snap = ctx.engine.snapshot(c.id)
    assert snap["sent"] == 3 and snap["progress"] == 1.0 and snap["pending"] == 0


async def test_cannot_start_without_approval_state(ctx, db):
    c, _ = new_campaign(db)
    with pytest.raises(EngineError):
        await ctx.engine.approve_and_start(c.id, 99)      # wrong expected count → refuse
    assert svc.snapshot(db, c)["status"] == "AWAITING_APPROVAL"


async def test_approval_requires_connected_whatsapp(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.connected = False
    with pytest.raises(EngineError, match="Cannot start"):
        await ctx.engine.approve_and_start(c.id, 3)
    assert fake.sent == []


async def test_ineligible_contacts_are_skipped_not_sent(ctx, db, fake):
    from app.models.models import Contact
    make_contacts(db, 1)
    db.add_all([Contact(name="NoConsent", phone_raw="+919876543299", phone_e164="+919876543299", phone_valid=True,
                        consent=False, company="X"),
                Contact(name="NoCompany", phone_raw="+919876543298", phone_e164="+919876543298", phone_valid=True,
                        consent=True, company=""),
                Contact(name="Bad", phone_raw="123", phone_valid=False, invalid_reason="bad", consent=True)])
    t = Template(name="t", body=BODY); db.add(t); db.commit()
    c = svc.create_campaign(db, "x", t, 0)
    await run_to_end(ctx.engine, c.id, 1)
    st = statuses(db, c.id)
    assert list(fake.sent) == [("919876543200", "Hello Test User 0 from Acme!")]
    assert sorted(st.values()) == ["SENT_CONFIRMED", "SKIPPED", "SKIPPED", "SKIPPED"]


async def test_invalid_number_is_recorded_and_campaign_continues(ctx, db, fake):
    c, contacts = new_campaign(db)
    fake.invalid = {"919876543201"}
    await run_to_end(ctx.engine, c.id, 3)
    st = statuses(db, c.id)
    assert st["+919876543201"] == "FAILED" and st["+919876543200"] == "SENT_CONFIRMED" == st["+919876543202"]
    r = db.scalars(select(Recipient).where(Recipient.phone == "+919876543201")).one()
    assert r.error_code == "INVALID_NUMBER" and not r.safe_to_retry
    db.refresh(c); assert c.status == "COMPLETED"


async def test_unverified_recipient_halts_and_nothing_sent_to_it(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.unverifiable = {"919876543201"}
    await run_to_end(ctx.engine, c.id, 3)
    db.refresh(c)
    assert c.status == "PAUSED" and "RECIPIENT_UNVERIFIED" in c.halt_reason
    assert [p for p, _ in fake.sent] == ["919876543200"]                 # stopped; third contact untouched
    st = statuses(db, c.id)
    assert st["+919876543201"] == "FAILED" and st["+919876543202"] == "PENDING"
    r = db.scalars(select(Recipient).where(Recipient.phone == "+919876543201")).one()
    assert r.safe_to_retry and fake.composer == ""


async def test_uncertain_outcome_halts_and_is_never_retried(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.uncertain = {"919876543201"}
    await run_to_end(ctx.engine, c.id, 3)
    db.refresh(c)
    assert c.status == "PAUSED" and "uncertain" in c.halt_reason.lower()
    r = db.scalars(select(Recipient).where(Recipient.phone == "+919876543201")).one()
    assert r.status == "UNCERTAIN" and not r.safe_to_retry
    with pytest.raises(svc.CampaignValidationError):               # nothing is safely retryable
        svc.prepare_retry(db, c)
    # resume: continues with the *next* contact and never re-sends the uncertain one
    fake.uncertain = set()
    await ctx.engine.resume(c.id); await ctx.engine._task
    sent_to = [p for p, _ in fake.sent]
    assert sent_to.count("919876543201") == 1 and "919876543202" in sent_to
    db.refresh(c); assert c.status == "COMPLETED"


async def test_restriction_is_fatal(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.restricted_on = "919876543201"
    await run_to_end(ctx.engine, c.id, 3)
    db.refresh(c)
    assert c.status == "FAILED" and "RESTRICTION" in c.halt_reason
    assert [p for p, _ in fake.sent] == ["919876543200"]
    r = db.scalars(select(Recipient).where(Recipient.phone == "+919876543201")).one()
    assert r.status == "FAILED" and not r.safe_to_retry


async def test_editor_not_found_halts_safely(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.no_editor = {"919876543200"}
    await run_to_end(ctx.engine, c.id, 3)
    db.refresh(c)
    assert c.status == "PAUSED" and fake.sent == []


async def test_browser_closed_midway(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.close_browser_after_sends = 1
    await run_to_end(ctx.engine, c.id, 3)
    db.refresh(c)
    assert c.status == "PAUSED" and "BROWSER_CLOSED" in c.halt_reason
    assert len(fake.sent) == 1
    with pytest.raises(EngineError, match="Cannot start"):         # resume refuses while still disconnected
        await ctx.engine.resume(c.id)
    fake.connected, fake.close_browser_after_sends = True, None
    await ctx.engine.resume(c.id); await ctx.engine._task
    db.refresh(c)
    # The contact that hit the disconnect stays FAILED (safe to retry) – resume moves on; "retry failed" re-queues it.
    assert c.status == "COMPLETED" and len(fake.sent) == 2
    assert svc.prepare_retry(db, c) == 1
    await ctx.engine.approve_and_start(c.id, 1); await ctx.engine._task
    assert len(fake.sent) == 3 and len({p for p, _ in fake.sent}) == 3


async def test_pause_and_resume_no_duplicates(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.hooks["open"] = lambda d: ctx.engine.pause(c.id) if d == "919876543201" else None
    await ctx.engine.approve_and_start(c.id, 3)
    await ctx.engine._task
    db.refresh(c)
    assert c.status == "PAUSED"
    assert [p for p, _ in fake.sent] == ["919876543200"]            # 2nd was reverted before sending
    assert statuses(db, c.id)["+919876543201"] == "PENDING"
    fake.hooks.clear()
    await ctx.engine.resume(c.id); await ctx.engine._task
    db.refresh(c)
    assert c.status == "COMPLETED"
    assert sorted(p for p, _ in fake.sent) == ["919876543200", "919876543201", "919876543202"]


async def test_emergency_stop_before_send(ctx, db, fake):
    c, _ = new_campaign(db, 5)
    fake.hooks["insert"] = lambda d: asyncio.create_task(ctx.engine.emergency_stop()) if d == "919876543201" else None
    await ctx.engine.approve_and_start(c.id, 5)
    await ctx.engine._task
    db.refresh(c)
    assert c.status == "STOPPED"
    assert [p for p, _ in fake.sent] == ["919876543200"]
    st = statuses(db, c.id)
    assert st["+919876543201"] == "PENDING" and fake.composer == ""   # reverted and draft cleared
    with pytest.raises(EngineError):                                   # stopped campaigns cannot be resumed directly
        await ctx.engine.resume(c.id)


async def test_emergency_stop_when_paused(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.hooks["open"] = lambda d: ctx.engine.pause(c.id)
    await ctx.engine.approve_and_start(c.id, 3); await ctx.engine._task
    res = await ctx.engine.emergency_stop()
    assert res["stopped"] == [c.id]
    db.refresh(c); assert c.status == "STOPPED"


async def test_only_one_campaign_at_a_time(ctx, db, fake):
    c1, _ = new_campaign(db, 2)
    fake.hooks["send"] = lambda d: None
    gate = asyncio.Event()
    async def hold(d): await gate.wait()
    fake.hooks["open"] = hold
    await ctx.engine.approve_and_start(c1.id, 2)
    c2 = svc.create_campaign(db, "second", db.query(Template).first(), 0, skip_already_messaged=False)
    with pytest.raises(EngineError, match="already running"):
        await ctx.engine.approve_and_start(c2.id, 2)
    gate.set(); await ctx.engine._task


async def test_recovery_after_crash(ctx, db, fake):
    c, _ = new_campaign(db)
    recs = db.scalars(select(Recipient).where(Recipient.campaign_id == c.id).order_by(Recipient.id)).all()
    # simulate a crash: one sent, one mid-send (click may have happened), one mid-flight before send
    recs[0].status = "SENT_CONFIRMED"; recs[1].status = "SEND_ATTEMPTED"; recs[2].status = "IN_PROGRESS"
    c.status = "RUNNING"; db.commit()
    assert ctx.engine.recover_after_restart() == [c.id]
    db.expire_all()
    assert c.status == "PAUSED" and "restarted" in c.halt_reason
    st = statuses(db, c.id)
    assert st["+919876543201"] == "UNCERTAIN"      # never auto-retried
    assert st["+919876543202"] == "PENDING"
    await ctx.engine.resume(c.id); await ctx.engine._task
    assert [p for p, _ in fake.sent] == ["919876543202"]    # only the provably-unsent contact is sent


async def test_retry_only_safe_failures_and_requires_reapproval(ctx, db, fake):
    c, _ = new_campaign(db)
    fake.unverifiable = {"919876543201"}
    await run_to_end(ctx.engine, c.id, 3)
    fake.unverifiable = set()
    db.refresh(c)
    n = svc.prepare_retry(db, c)
    assert n == 1 and c.status == "AWAITING_APPROVAL"
    r = db.scalars(select(Recipient).where(Recipient.phone == "+919876543201")).one()
    assert r.retry_count == 1 and r.status == "PENDING"
    await ctx.engine.approve_and_start(c.id, 2)   # 2 pending: the retried one + the never-processed third
    await ctx.engine._task
    assert sorted(p for p, _ in fake.sent) == ["919876543200", "919876543201", "919876543202"]
    events = db.scalars(select(RecipientEvent).where(RecipientEvent.recipient_id == r.id)).all()
    assert [e.status for e in events][-3:] == ["IN_PROGRESS", "SEND_ATTEMPTED", "SENT_CONFIRMED"] and len(events) >= 6


async def test_daily_limit_halts_before_send(ctx, db, fake):
    from app.services.settings import update_settings
    update_settings(db, ctx.config, {"daily_limit": 1})
    c, _ = new_campaign(db)
    await run_to_end(ctx.engine, c.id, 3)
    db.refresh(c)
    assert c.status == "PAUSED" and "Daily sending limit" in c.halt_reason and len(fake.sent) == 1


async def test_duplicate_protection_across_campaigns(ctx, db, fake):
    c, _ = new_campaign(db)
    await run_to_end(ctx.engine, c.id, 3)
    t = db.query(Template).first()
    from app.services.campaigns import CampaignValidationError
    with pytest.raises(CampaignValidationError):    # identical message to same numbers → nobody eligible
        svc.create_campaign(db, "again", t, 0)
    c2 = svc.create_campaign(db, "again", t, 0, skip_already_messaged=False)
    assert svc.snapshot(db, c2)["eligible"] == 3


# ---- personal cards (matched by mobile number) --------------------------------------------------------------------
from app.models.models import Card  # noqa: E402

PNG_A = b"\x89PNG\r\n\x1a\n" + b"A" * 40
PNG_B = b"\x89PNG\r\n\x1a\n" + b"B" * 40


def add_card(ctx, db, phone, data):
    import hashlib
    sha = hashlib.sha256(data).hexdigest()
    name = f"{sha[:32]}.png"
    (ctx.config.media_dir).mkdir(parents=True, exist_ok=True)
    (ctx.config.media_dir / name).write_bytes(data)
    db.add(Card(phone_e164=phone, file=name, sha256=sha, original_name=phone))
    db.commit()
    return name


async def test_each_person_gets_only_their_own_card(ctx, db, fake):
    contacts = make_contacts(db, 3)
    f0 = add_card(ctx, db, contacts[0].phone_e164, PNG_A)
    f1 = add_card(ctx, db, contacts[1].phone_e164, PNG_B)       # contact 2 has NO card
    t = Template(name="cards", body="Dear {{name}}"); db.add(t); db.commit()
    c = svc.create_campaign(db, "cards", t, 0, use_cards=True)
    st = {r.phone: (r.status, r.skip_reason) for r in db.scalars(select(Recipient).where(Recipient.campaign_id == c.id))}
    assert st[contacts[2].phone_e164] == ("SKIPPED", "No card uploaded for this mobile number")   # never a generic card
    await run_to_end(ctx.engine, c.id, 2)
    sent = {text: path for (_, text), (_, path) in zip(fake.sent, fake.images)}
    assert sent["Dear Test User 0"].endswith(f0) and sent["Dear Test User 1"].endswith(f1)
    assert [p for p, _ in fake.sent] == [x.phone_e164.lstrip("+") for x in contacts[:2]]


async def test_tampered_card_is_never_sent(ctx, db, fake):
    contacts = make_contacts(db, 2)
    f0 = add_card(ctx, db, contacts[0].phone_e164, PNG_A)
    add_card(ctx, db, contacts[1].phone_e164, PNG_B)
    t = Template(name="cards2", body="Dear {{name}}"); db.add(t); db.commit()
    c = svc.create_campaign(db, "cards", t, 0, use_cards=True)
    (ctx.config.media_dir / f0).write_bytes(PNG_B)                # file swapped after the campaign was created
    with pytest.raises(EngineError, match="Card file missing or changed"):
        await ctx.engine.approve_and_start(c.id, 2)
    assert fake.sent == []
