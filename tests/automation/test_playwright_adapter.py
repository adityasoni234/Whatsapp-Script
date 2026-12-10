"""Exercises the *real* PlaywrightWhatsAppAdapter against a local mock of WhatsApp Web (no real WhatsApp, no real
contacts). The mock implements the selector contract in app/automation/selectors.py, so these tests prove the
adapter's safety logic (verification, draft detection, send confirmation, blocker detection) – they cannot prove
that WhatsApp's live markup still matches the selectors; see README "Limitations"."""
import functools
import struct
import zlib
import http.server
import threading
from pathlib import Path

import pytest

from app.automation.base import ConnState, OpenResult
from app.automation.errors import AutomationError
from app.automation.playwright_adapter import PlaywrightWhatsAppAdapter

HTML = (Path(__file__).parent / "mock_whatsapp.html").read_bytes()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
        self.wfile.write(HTML)

    def log_message(self, *a): pass


@pytest.fixture(scope="module")
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


@pytest.fixture
async def wa(server, tmp_path):
    a = PlaywrightWhatsAppAdapter(tmp_path / "profile", base_url=server, headless=True)
    try:
        await a.connect()
    except AutomationError as e:
        pytest.skip(f"Chromium unavailable: {e.message}")
    yield a
    await a.disconnect()


async def code_of(coro):
    with pytest.raises(AutomationError) as ei:
        await coro
    return ei.value.code


async def test_status_and_masked_account(wa):
    st = await wa.status()
    assert st.state == ConnState.CONNECTED and st.account and st.account.endswith("1111") and "15550001111" not in st.account
    await wa.ensure_ready()


async def test_invalid_number(wa):
    assert await wa.open_chat("15550000000") == OpenResult.INVALID_NUMBER


async def test_full_send_flow_unsaved_contact(wa):
    assert await wa.open_chat("15550000001") == OpenResult.OPENED
    assert "header number" in await wa.verify_recipient("15550000001")
    text = "Hello Priya 🎉\n\nSecond paragraph"
    await wa.insert_message(text)
    base = await wa.outgoing_marker()
    await wa.press_send()
    ev = await wa.confirm_sent(text, base)
    assert ev.level == "sent"


async def test_delivered_icon_is_reported_only_when_visible(wa):
    await wa.open_chat("15550000011")
    await wa.insert_message("hi")
    base = await wa.outgoing_marker(); await wa.press_send()
    assert (await wa.confirm_sent("hi", base)).level == "delivered"


async def test_saved_contact_verified_through_contact_info(wa):
    await wa.open_chat("15550000002")
    assert "contact-info" in await wa.verify_recipient("15550000002")


async def test_saved_contact_with_different_number_is_rejected(wa):
    await wa.open_chat("15550000003")
    assert await code_of(wa.verify_recipient("15550000003")) == "RECIPIENT_UNVERIFIED"


async def test_conversation_jid_mismatch_is_rejected(wa):
    await wa.open_chat("15550000004")
    assert await code_of(wa.verify_recipient("15550000004")) == "RECIPIENT_UNVERIFIED"


async def test_conversation_jid_match_is_accepted(wa):
    await wa.open_chat("15550000008")
    assert "message ids" in await wa.verify_recipient("15550000008")


async def test_stale_draft_blocks_insert(wa):
    await wa.open_chat("15550000007")
    assert await code_of(wa.insert_message("x")) == "DRAFT_PRESENT"


async def test_send_without_visible_outgoing_message_is_uncertain(wa):
    await wa.open_chat("15550000005")
    await wa.insert_message("hello")
    base = await wa.outgoing_marker(); await wa.press_send()
    assert await code_of(_short_confirm(wa, "hello", base)) == "SEND_UNCERTAIN"


async def _short_confirm(wa, text, base):
    # same call, but with a short timeout so the test does not wait the full 20 s
    return await wa.confirm_sent(text, base, timeout=1.5)


async def test_pending_clock_forever_is_uncertain(wa):
    await wa.open_chat("15550000010")
    await wa.insert_message("hello")
    base = await wa.outgoing_marker(); await wa.press_send()
    assert await code_of(_short_confirm(wa, "hello", base)) == "SEND_UNCERTAIN"


async def test_restriction_dialog_is_fatal(wa):
    await wa.open_chat("15550000006")
    with pytest.raises(AutomationError) as ei:
        await wa.check_blockers()
    assert ei.value.code == "RESTRICTION" and ei.value.fatal


async def test_unknown_dialog_means_ui_changed(wa):
    await wa.open_chat("15550000009")
    assert await code_of(wa.check_blockers()) == "UI_CHANGED"


async def test_browser_closed_is_detected(wa):
    await wa._ctx.close()
    assert (await wa.status()).state == ConnState.DISCONNECTED
    assert await code_of(wa.ensure_ready()) == "BROWSER_CLOSED"


async def test_malformed_number_is_refused(wa):
    assert await code_of(wa.open_chat("1555; DROP")) == "RECIPIENT_UNVERIFIED"


async def test_starting_chat_progress_dialog_is_waited_out_not_treated_as_error(wa):
    # Regression: WhatsApp shows "Starting chat / Cancel" while opening a chat; this used to halt the campaign.
    assert await wa.open_chat("15550000012") == OpenResult.OPENED
    await wa.check_blockers()
    assert "header number" in await wa.verify_recipient("15550000012")


async def test_real_world_row_structure_without_tick_or_true_prefix(wa):
    # Regression for the "UNCERTAIN after every send" bug: real WhatsApp ids have no true_ prefix and may expose no tick.
    await wa.open_chat("15550000013")
    await wa.insert_message("hello there")
    base = await wa.outgoing_marker(); await wa.press_send()
    ev = await wa.confirm_sent("hello there", base)
    assert ev.level == "sent" and "tick status not exposed" in ev.detail
    # a second message in the same chat must be recognised as *new* relative to the new baseline
    await wa.insert_message("second")
    base2 = await wa.outgoing_marker(); assert base2 != base
    await wa.press_send()
    assert (await wa.confirm_sent("second", base2)).level == "sent"


def _png(path):
    raw = b"\x00\xff\x00\x00" * 4
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(raw[:5])) + chunk(b"IEND", b""))
    return str(path)


async def test_image_with_caption_flow(wa, tmp_path):
    img = _png(tmp_path / "pic.png")
    await wa.open_chat("15550000001")
    caption = "Hello Priya 🎉\nSee the attached flyer"
    await wa.insert_message(caption, img)
    await wa.check_blockers()                       # preview overlay must not be mistaken for a rogue dialog
    base = await wa.outgoing_marker()
    await wa.press_send()
    ev = await wa.confirm_sent(caption, base)
    assert ev.level == "sent"


async def test_image_flow_fails_closed_when_preview_missing(wa, tmp_path, monkeypatch):
    from app.automation import playwright_adapter as pa
    monkeypatch.setitem(pa.SELECTORS, "media_send", ["#does-not-exist"])
    await wa.open_chat("15550000001")
    assert await code_of(wa.insert_message("x", _png(tmp_path / "p.png"))) == "UI_CHANGED"


async def test_caption_failure_falls_back_to_image_then_text(wa, tmp_path, monkeypatch):
    from app.automation import playwright_adapter as pa
    monkeypatch.setitem(pa.SELECTORS, "caption", ["#no-caption-box"])   # caption path unavailable
    await wa.open_chat("15550000001")
    text = "Hello Priya 🎉\nSecond line"
    await wa.insert_message(text, _png(tmp_path / "pic.png"))
    base = await wa.outgoing_marker()
    await wa.press_send()
    ev = await wa.confirm_sent(text, base)
    assert "Image sent, then text sent as a separate message" in ev.detail
    sent = await wa._page.evaluate("() => Array.from(document.querySelectorAll('#msgs [data-id]')).map(e => e.innerText.trim())")
    assert sent == ["", text.replace("\n", "\n")] or (len(sent) == 2 and sent[0] == "" and sent[1].replace("\n\n", "\n") == text)


async def test_whats_new_announcement_is_dismissed_not_treated_as_error(wa):
    # Regression: "What's new on WhatsApp Web" blocked campaign start with "Unexpected dialog is open".
    await wa.open_chat("15550000014")
    await wa.check_blockers()                         # must not raise
    assert await wa._page.evaluate("document.querySelectorAll('[role=dialog]').length") == 0


async def test_restriction_dialog_is_never_dismissed_even_if_it_has_a_continue_button(wa):
    await wa.open_chat("15550000015")
    assert await code_of(wa.check_blockers()) == "RESTRICTION"
    assert await wa._page.evaluate("document.querySelectorAll('[role=dialog]').length") == 1
