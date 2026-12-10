"""Playwright implementation of the WhatsApp adapter.

Drives a *visible* Chromium window with a persistent profile stored locally. The user scans the QR code manually.
No stealth plugins, fingerprint spoofing or randomised timing are used. If anything does not match expectations the
adapter raises and the engine halts.
"""
from __future__ import annotations

import asyncio
import functools
import logging
import os
import re
import shutil
import time

from ..core.logging import log
from ..core.security import mask_phone
from .base import ConnectionStatus, ConnState, OpenResult, WhatsAppAdapter
from .errors import (AutomationError, SendEvidence, browser_closed, disconnected, editor_not_found, network,
                     recipient_unverified, restriction, send_uncertain, ui_changed)
from .selectors import (ANNOUNCEMENT_PHRASES, BLOCKER_PHRASES, INVALID_NUMBER_PHRASES, NETWORK_PHRASES, SELECTORS, STATUS_ICONS,
                        TRANSIENT_PHRASES)

logger = logging.getLogger("wa.adapter")

_JS_HELPERS = """
const q = (list) => { for (const s of list) { try { const e = document.querySelector(s); if (e) return e; } catch (_) {} } return null; };
const qa = (list) => { for (const s of list) { try { const n = document.querySelectorAll(s); if (n.length) return Array.from(n); } catch (_) {} } return []; };
"""

JS_STATE = "(sel) => {" + _JS_HELPERS + """
  let wid = null; try { wid = localStorage.getItem('last-wid-md') || localStorage.getItem('last-wid'); } catch (_) {}
  return { chat: !!q(sel.chat_list), qr: !!q(sel.qr), wid, url: location.href };
}"""

JS_DIALOGS = "(sel) => {" + _JS_HELPERS + """
  return qa(sel.dialogs).map(d => (d.innerText || '').trim().slice(0, 300)).filter(t => t.length);
}"""

JS_CHAT_READY = "(sel) => {" + _JS_HELPERS + """
  return { composer: !!q(sel.composer), header: !!q(sel.header), qr: !!q(sel.qr),
           dialogs: qa(sel.dialogs).map(d => (d.innerText || '').trim().slice(0, 300)).filter(t => t.length) };
}"""

JS_IDENTITY = "(sel) => {" + _JS_HELPERS + """
  const header = q(sel.header);
  let title = '';
  if (header) {
    const t = header.querySelector('span[dir="auto"]');
    title = (t ? (t.getAttribute('title') || t.textContent) : (header.innerText || '').split('\\n')[0]) || '';
  }
  const ids = qa(sel.all_messages).slice(-30).map(e => e.getAttribute('data-id') || '');
  return { hasHeader: !!header, title, ids };
}"""

JS_DRAWER_TEXT = "() => {" + """
  const cands = document.querySelectorAll('[data-testid="contact-info-drawer"], #app section, #app div[role="complementary"]');
  return Array.from(cands).map(e => (e.innerText || '').slice(0, 1500));
}"""

JS_COMPOSER_TEXT = "(sel) => {" + _JS_HELPERS + """
  const c = q(sel.composer); return c ? (c.innerText || '') : null;
}"""

_JS_ROWS = """
const rows = () => Array.from(document.querySelectorAll('#main [data-id]'));
const isOut = (r) => /^true_/.test(r.getAttribute('data-id') || '') || r.classList.contains('message-out') ||
  !!r.querySelector('span[aria-label="You:"], [data-icon="tail-out"], [data-icon^="msg-"], .message-out');
const outRows = () => rows().filter(isOut);
const rowText = (r) => {
  for (const s of ['span.selectable-text', 'span[data-testid="selectable-text"]']) {
    const n = r.querySelectorAll(s); if (n.length) return Array.from(n).map(x => x.innerText).join('\\n');
  }
  const p = r.querySelector('[data-pre-plain-text]'); return p ? p.innerText : '';
};
const rowLevel = (r) => {
  for (const [name, lvl] of [['msg-dblcheck-ack', 'read'], ['msg-dblcheck', 'delivered'], ['msg-check', 'sent'], ['msg-time', 'pending']])
    if (r.querySelector('[data-icon="' + name + '"]')) return lvl;
  for (const [label, lvl] of [['Read', 'read'], ['Delivered', 'delivered'], ['Sent', 'sent'], ['Pending', 'pending']])
    if (r.querySelector('[aria-label="' + label + '"]')) return lvl;
  return '';
};
"""

JS_OUT_MARKER = "(sel) => {" + _JS_HELPERS + _JS_ROWS + """
  const o = outRows(); return o.length ? (o[o.length - 1].getAttribute('data-id') || '') : '';
}"""

JS_LAST_OUT = "(sel) => {" + _JS_HELPERS + _JS_ROWS + """
  const o = outRows(); const last = o.length ? o[o.length - 1] : null;
  const c = q(sel.composer);
  return { id: last ? (last.getAttribute('data-id') || '') : '', text: last ? rowText(last) : '',
           level: last ? rowLevel(last) : '', composer: c ? (c.innerText || '') : null };
}"""


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").replace(" ", " "))


def guarded(fn):
    """Map raw Playwright errors onto AutomationError so the engine only has one error vocabulary."""
    @functools.wraps(fn)
    async def wrapper(self, *a, **kw):
        try:
            return await fn(self, *a, **kw)
        except AutomationError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - Playwright raises a broad family
            msg = str(e).lower()
            if "closed" in msg or "has been closed" in msg or "disconnected" in msg:
                self._unexpected_close = True
                raise browser_closed() from e
            if "net::" in msg or "err_internet" in msg or "err_name" in msg:
                raise network(f"Navigation failed ({type(e).__name__})") from e
            log(logger, logging.ERROR, "adapter error", op=fn.__name__, error=type(e).__name__)
            raise ui_changed(f"Browser automation error in {fn.__name__}: {type(e).__name__}") from e
    return wrapper


class PlaywrightWhatsAppAdapter(WhatsAppAdapter):
    def __init__(self, profile_dir, base_url="https://web.whatsapp.com/", channel: str | None = None,
                 headless: bool = False):
        self.profile_dir, self.base_url, self.channel, self.headless = profile_dir, base_url, channel, headless
        self._pw = self._ctx = self._page = None
        self._lock = asyncio.Lock()
        self._intentional_close = False
        self._unexpected_close = False
        self._launching = False
        self._media_preview = False
        self._fallback_text: str | None = None

    # ---- lifecycle ----------------------------------------------------------------------------------------
    async def connect(self) -> None:
        async with self._lock:
            if self._ctx and self._page and not self._page.is_closed():
                await self._page.bring_to_front()
                return
            self._launching, self._intentional_close, self._unexpected_close = True, False, False
            try:
                from playwright.async_api import async_playwright
                self.profile_dir.mkdir(parents=True, exist_ok=True)
                os.chmod(self.profile_dir, 0o700)
                self._pw = await async_playwright().start()
                kwargs = dict(user_data_dir=str(self.profile_dir), headless=self.headless,
                              viewport={"width": 1280, "height": 900})
                if self.channel:
                    kwargs["channel"] = self.channel
                if os.environ.get("WA_NO_SANDBOX") == "1":   # needed when Chromium runs as root inside Docker
                    kwargs["args"] = ["--no-sandbox", "--disable-dev-shm-usage"]
                self._ctx = await self._pw.chromium.launch_persistent_context(**kwargs)
                self._ctx.on("close", self._on_close)
                self._page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()
                self._page.on("dialog", self._on_dialog)
                await self._page.goto(self.base_url, wait_until="domcontentloaded", timeout=60_000)
            except Exception as e:  # noqa: BLE001
                await self._teardown()
                raise AutomationError("LAUNCH_FAILED", f"Could not start the browser: {type(e).__name__}: {e}"[:300],
                                      safe_to_retry=True) from e
            finally:
                self._launching = False

    def _on_close(self, *_):
        if not self._intentional_close:
            self._unexpected_close = True
            log(logger, logging.WARNING, "browser closed unexpectedly")
        self._ctx = self._page = None

    async def _on_dialog(self, dialog):
        # Only the "Leave site?" prompt triggered by our own navigation is auto-accepted.
        try:
            if dialog.type == "beforeunload":
                await dialog.accept()
            else:
                await dialog.dismiss()
        except Exception:  # noqa: BLE001
            pass

    async def _teardown(self):
        self._intentional_close = True
        try:
            if self._ctx:
                await self._ctx.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._pw:
                await self._pw.stop()
        except Exception:  # noqa: BLE001
            pass
        self._ctx = self._page = self._pw = None

    async def disconnect(self) -> None:
        async with self._lock:
            await self._teardown()

    async def forget_session(self) -> None:
        await self.disconnect()
        shutil.rmtree(self.profile_dir, ignore_errors=True)

    # ---- status ---------------------------------------------------------------------------------------------
    async def status(self) -> ConnectionStatus:
        if self._launching:
            return ConnectionStatus(ConnState.LAUNCHING, "Starting browser…")
        if not self._ctx or not self._page or self._page.is_closed():
            if self._unexpected_close:
                return ConnectionStatus(ConnState.DISCONNECTED, "The browser window was closed")
            return ConnectionStatus(ConnState.DISCONNECTED, "Not connected")
        try:
            st = await self._page.evaluate(JS_STATE, SELECTORS)
        except Exception as e:  # noqa: BLE001
            return ConnectionStatus(ConnState.ERROR, f"Cannot read page ({type(e).__name__})")
        if st["chat"]:
            account = None
            m = re.match(r'^"?(\d{7,15})[:@]', st.get("wid") or "")
            if m:
                account = mask_phone(m.group(1))
            return ConnectionStatus(ConnState.CONNECTED, "WhatsApp Web is connected", account)
        if st["qr"]:
            return ConnectionStatus(ConnState.WAITING_QR, "Scan the QR code in the browser window")
        return ConnectionStatus(ConnState.LOADING, "Waiting for WhatsApp Web to load…")

    @guarded
    async def ensure_ready(self) -> None:
        st = await self.status()
        if st.state == ConnState.CONNECTED:
            await self.check_blockers()
            return
        if st.state == ConnState.WAITING_QR:
            raise disconnected("Session expired – the QR code is showing again")
        if self._unexpected_close or st.state == ConnState.DISCONNECTED:
            raise browser_closed() if self._unexpected_close else disconnected()
        raise disconnected(f"WhatsApp Web is not ready ({st.state.value})")

    # ---- safety checks -------------------------------------------------------------------------------------
    @staticmethod
    def _is_announcement(text: str) -> bool:
        low = text.lower()
        return (any(p in low for p in ANNOUNCEMENT_PHRASES) and not any(p in low for p in BLOCKER_PHRASES)
                and not any(p in low for p in NETWORK_PHRASES) and not any(p in low for p in INVALID_NUMBER_PHRASES))

    async def _dismiss_announcements(self) -> None:
        """Closes harmless 'What's new' pop-ups (button 'Got it'/'OK'/'Close'…, else Escape)."""
        names = re.compile(r"^(got it|ok|okay|close|dismiss|not now|maybe later|skip|done|continue)$", re.I)
        for _ in range(3):
            texts = await self._page.evaluate(JS_DIALOGS, SELECTORS)
            if not any(self._is_announcement(t) for t in texts):
                return
            clicked = False
            for sel in SELECTORS["dialogs"]:
                btn = self._page.locator(sel).get_by_role("button", name=names)
                try:
                    if await btn.count() and await btn.first.is_visible():
                        await btn.first.click(timeout=3000)
                        clicked = True
                        break
                except Exception:  # noqa: BLE001
                    continue
            if not clicked:
                await self._page.keyboard.press("Escape")
            await asyncio.sleep(0.8)

    @guarded
    async def check_blockers(self) -> None:
        await self._dismiss_announcements()
        texts = await self._page.evaluate(JS_DIALOGS, SELECTORS)
        for t in texts:
            low = t.lower()
            if any(p in low for p in INVALID_NUMBER_PHRASES) or any(p in low for p in TRANSIENT_PHRASES):
                continue
            if any(p in low for p in BLOCKER_PHRASES):
                raise restriction(f"WhatsApp is showing a warning/restriction: “{t[:120]}”")
            if any(p in low for p in NETWORK_PHRASES):
                raise network(f"WhatsApp reports a connection problem: “{t[:80]}”")
            if self._media_preview:
                continue  # the image preview overlay is expected while an image message is being prepared
            raise ui_changed(f"Unexpected dialog is open: “{t[:100]}”")

    # ---- chat operations ----------------------------------------------------------------------------------
    @guarded
    async def open_chat(self, phone_digits: str) -> OpenResult:
        if not re.fullmatch(r"\d{6,17}", phone_digits):
            raise recipient_unverified("Refusing to open a chat for a malformed phone number")
        url = f"{self.base_url}send?phone={phone_digits}&type=phone_number&app_absent=0"
        await self._page.goto(url, wait_until="domcontentloaded", timeout=45_000)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            st = await self._page.evaluate(JS_CHAT_READY, SELECTORS)
            for t in st["dialogs"]:
                if any(p in t.lower() for p in INVALID_NUMBER_PHRASES):
                    await self._page.keyboard.press("Escape")
                    return OpenResult.INVALID_NUMBER
            if st["qr"]:
                raise disconnected("Session expired – the QR code is showing again")
            real = [t for t in st["dialogs"] if not any(p in t.lower() for p in TRANSIENT_PHRASES)]
            if real and all(self._is_announcement(t) for t in real):
                await self._dismiss_announcements()
                continue
            if real:
                return OpenResult.OPENED  # let check_blockers() classify the dialog
            if st["composer"] and st["header"] and not st["dialogs"]:
                return OpenResult.OPENED
            await asyncio.sleep(0.5)  # still on the transient "Starting chat…" screen
        raise ui_changed("Chat did not open within 45 seconds (or the interface changed)")

    @guarded
    async def verify_recipient(self, phone_digits: str) -> str:
        ident = await self._page.evaluate(JS_IDENTITY, SELECTORS)
        if not ident["hasHeader"]:
            raise recipient_unverified("Chat header not found")
        # 1) Message JIDs of the open conversation (strongest evidence when the chat has history).
        jids = set()
        for did in ident["ids"]:
            m = re.match(r"^(?:true|false)_(\d+)@c\.us_", did)
            if m:
                jids.add(m.group(1))
        if jids:
            if jids == {phone_digits}:
                return "conversation message ids match"
            raise recipient_unverified("Open conversation belongs to a different number")
        # 2) Header shows a number (unsaved contacts).
        title_digits = re.sub(r"\D", "", ident["title"])
        if len(title_digits) >= 7 and not re.search(r"[A-Za-z]", ident["title"]):
            if title_digits == phone_digits:
                return "header number matches"
            raise recipient_unverified("Chat header shows a different number")
        # 3) Header shows a saved name: open the contact-info panel and read the number.
        try:
            await self._page.click(SELECTORS["header"][0], timeout=5000)
            await asyncio.sleep(1.2)
            blobs = await self._page.evaluate(JS_DRAWER_TEXT)
        finally:
            await self._page.keyboard.press("Escape")
        for blob in blobs:
            for m in re.finditer(r"\+?\d[\d\s\-()]{6,}\d", blob):
                if re.sub(r"\D", "", m.group(0)) == phone_digits:
                    return "contact-info panel number matches"
        raise recipient_unverified("Chat header shows a name and the number could not be confirmed in contact info")

    async def _composer_text(self):
        return await self._page.evaluate(JS_COMPOSER_TEXT, SELECTORS)

    async def _first_visible(self, selectors: list[str], last: bool = False):
        for sel in selectors:
            loc = self._page.locator(sel)
            n = await loc.count()
            for i in (range(n - 1, -1, -1) if last else range(n)):
                if await loc.nth(i).is_visible():
                    return loc.nth(i)
        return None

    async def _type_lines(self, text: str) -> None:
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if line:
                await self._page.keyboard.insert_text(line)
            if i < len(lines) - 1:
                await self._page.keyboard.press("Shift+Enter")

    async def _discard_preview(self) -> None:
        try:
            for _ in range(3):
                await self._page.keyboard.press("Escape")
                await asyncio.sleep(0.6)
                btn = self._page.get_by_role("button", name=re.compile(r"^(discard|yes|ok)$", re.I))
                if await btn.count() and await btn.first.is_visible():
                    await btn.first.click()
                    await asyncio.sleep(0.6)
                if await self._first_visible(SELECTORS["media_send"], last=True) is None:
                    break
        except Exception:  # noqa: BLE001
            pass
        self._media_preview = False
        await self.clear_composer()  # the caption lives in the normal compose box and survives closing the preview

    async def _open_image_preview(self, image_path: str) -> None:
        btn = await self._first_visible(SELECTORS["attach"])
        if btn is None:
            raise editor_not_found("Attach button not found")
        await btn.click()
        # Must be the "Photos & videos" entry: the bare image input belongs to "New sticker" and would send a sticker.
        item = self._page.get_by_text(re.compile(r"^Photos\s*(&|and)\s*videos$", re.I)).first
        try:
            await item.wait_for(state="visible", timeout=5000)
            async with self._page.expect_file_chooser(timeout=8000) as fc:
                await item.click()
            chooser = await fc.value
            await chooser.set_files(image_path)
        except Exception:  # noqa: BLE001
            await self._page.keyboard.press("Escape")
            raise ui_changed("'Photos & videos' option not found in the attach menu")
        self._media_preview = True
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            # The preview is open only once ITS send control exists (the normal footer send button is excluded).
            if await self._first_visible(SELECTORS["media_send"], last=True) is not None:
                return
            await asyncio.sleep(0.4)
        await self._discard_preview()
        raise ui_changed("Image preview did not open")

    async def _attach_image(self, image_path: str, caption: str) -> None:
        await self._open_image_preview(image_path)
        cap = await self._first_visible(SELECTORS["caption"])
        if cap is None:
            await self._discard_preview()
            raise ui_changed("Caption box not found in the image preview")
        try:
            await cap.click(timeout=2500)
        except Exception:  # noqa: BLE001
            pass  # the preview may overlay the box; WhatsApp routes keystrokes to the caption editor anyway
        await self._type_lines(caption)
        await asyncio.sleep(0.4)
        actual = await cap.inner_text()
        if _norm(actual) != _norm(caption):
            await self._discard_preview()
            raise AutomationError("INSERT_MISMATCH", "Caption in the image preview did not match the intended message")

    @guarded
    async def insert_message(self, text: str, image_path: str | None = None) -> None:
        existing = await self._composer_text()
        if existing is None:
            raise editor_not_found()
        if existing.strip():
            raise AutomationError("DRAFT_PRESENT", "The message box already contains unsent text")
        self._fallback_text = None
        if image_path:
            # Always: the image goes first (no caption), then the text follows as its own message (see confirm_sent).
            await self._open_image_preview(image_path)
            self._fallback_text = text
            return
        for sel in SELECTORS["composer"]:
            loc = self._page.locator(sel).first
            if await loc.count():
                await loc.click()
                break
        else:
            raise editor_not_found()
        await self._type_lines(text)
        actual = await self._composer_text()
        if _norm(actual or "") != _norm(text):
            await self.clear_composer()
            raise AutomationError("INSERT_MISMATCH", "Text in the message box did not match the intended message")

    async def clear_composer(self) -> None:
        if self._media_preview:
            await self._discard_preview()
            return
        try:
            for _ in range(4):
                if not (self._page and not self._page.is_closed()) or not await self._composer_text():
                    return
                for sel in SELECTORS["composer"]:
                    loc = self._page.locator(sel).first
                    if await loc.count():
                        try:
                            await loc.click(timeout=2000)
                        except Exception:  # noqa: BLE001
                            await loc.focus()
                        break
                await self._page.keyboard.press("ControlOrMeta+A")
                await self._page.keyboard.press("Backspace")
                await asyncio.sleep(0.4)
        except Exception:  # noqa: BLE001
            pass

    @guarded
    async def outgoing_marker(self) -> str:
        return await self._page.evaluate(JS_OUT_MARKER, SELECTORS)

    @guarded
    async def press_send(self) -> None:
        if self._media_preview:
            btn = await self._first_visible(SELECTORS["media_send"], last=True)
            if btn is None:
                raise editor_not_found("Send button of the image preview not found")
            self._media_preview = False
            await btn.click(timeout=5000)
            return
        for sel in SELECTORS["send_button"]:
            loc = self._page.locator(sel).first
            if await loc.count() and await loc.is_visible():
                await loc.click(timeout=5000)
                return
        raise editor_not_found("Send button not found")

    @guarded
    async def confirm_sent(self, text: str, baseline: str, timeout: float = 20.0) -> SendEvidence:
        pending_text, self._fallback_text = self._fallback_text, None
        if pending_text is None:
            return await self._confirm_row(text, baseline, timeout)
        # Fallback path: the image was sent without a caption; now send the text as its own message.
        img = await self._confirm_row("", baseline, timeout, match_text=False)
        marker = await self.outgoing_marker()
        try:
            await self.insert_message(pending_text)
            await self.press_send()
            ev = await self._confirm_row(pending_text, marker, timeout)
        except AutomationError as e:
            await self.clear_composer()
            raise send_uncertain(f"Image was sent but the text message was not confirmed ({e.message})")
        return SendEvidence(ev.level, f"Image sent, then text sent as a separate message; {ev.detail}")

    async def _confirm_row(self, text: str, baseline: str, timeout: float = 20.0, match_text: bool = True) -> SendEvidence:
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = await self._page.evaluate(JS_LAST_OUT, SELECTORS)
            if last["id"] and last["id"] != baseline:
                if match_text and _norm(last["text"]) != _norm(text):
                    raise send_uncertain("A new outgoing message appeared but its text does not match")
                if last["level"] in ("sent", "delivered", "read"):
                    return SendEvidence(last["level"], f"New outgoing message with matching text; status '{last['level']}'")
                if last["level"] == "":
                    # WhatsApp does not expose a tick for this row: the bubble itself is the evidence.
                    await asyncio.sleep(1.0)
                    return SendEvidence("sent", "New outgoing message bubble with matching text (tick status not exposed)")
                # level == "pending": clock icon, keep waiting for the server acknowledgement
            await asyncio.sleep(0.5)
        if last and last["id"] and last["id"] != baseline:
            raise send_uncertain("Message bubble appeared but still shows the pending clock icon")
        raise send_uncertain("No new outgoing message appeared after clicking send")

    async def debug_snapshot(self) -> dict:
        """Read-only diagnostics of what the send-confirmation logic sees (no message text, digits masked)."""
        marker = await self._page.evaluate(JS_OUT_MARKER, SELECTORS)
        last = await self._page.evaluate(JS_LAST_OUT, SELECTORS)
        return {"outgoing_marker_found": bool(marker), "marker_shape": re.sub(r"\d", "#", marker)[:12],
                "last_outgoing_text_len": len(last["text"]), "last_outgoing_level": last["level"],
                "composer_empty": (last["composer"] or "").strip() == ""}

    async def debug_preview(self) -> dict:
        """Structure-only description of editable boxes and send-like controls currently on screen."""
        return await self._page.evaluate("""() => {
          const mask = (s) => (s || '').replace(/\\d/g, '#').slice(0, 50);
          const chain = (e) => { const o = []; let c = e; for (let i = 0; i < 5 && c; i++, c = c.parentElement)
            o.push(c.tagName.toLowerCase() + (c.getAttribute('role') ? '[role=' + c.getAttribute('role') + ']' : '') +
              (c.getAttribute('aria-label') ? '[aria=' + mask(c.getAttribute('aria-label')) + ']' : '') + (c.getAttribute('data-testid') ? '[tid=' + c.getAttribute('data-testid') + ']' : '')); return o.join(' < '); };
          const edits = Array.from(document.querySelectorAll('[contenteditable], [role="textbox"], textarea, input[type="text"]')).map(e => ({
            in_footer: !!e.closest('footer'), visible: !!(e.offsetWidth || e.offsetHeight), attrs: Array.from(e.attributes).filter(a => a.name !== 'class' && a.name !== 'style').map(a => a.name + '=' + mask(a.value)).join(' '), chain: chain(e) }));
          const ctrls = Array.from(document.querySelectorAll('[role="button"], button, [data-icon]')).filter(e => !e.closest('footer') && (e.offsetWidth || e.offsetHeight))
            .filter(e => /send|caption|add/i.test((e.getAttribute('aria-label') || '') + (e.getAttribute('data-icon') || '')))
            .map(e => ({ tag: e.tagName.toLowerCase(), role: e.getAttribute('role'), aria: mask(e.getAttribute('aria-label')), icon: e.getAttribute('data-icon'), chain: chain(e) }));
          return { edits, ctrls: ctrls.slice(0, 12) };
        }""")

    async def debug_open_preview(self, image_path: str) -> dict:
        """Diagnostics only: runs the real attach + caption steps and reads back (never sends), then discards."""
        try:
            await self._attach_image(image_path, "diagnostic caption line1\nline2")
            return {"ok": True, "caption_read_back_len": len((await self._composer_text()) or "")}
        except AutomationError as e:
            return {"ok": False, "code": e.code, "message": e.message, "composer_now": repr(await self._composer_text()),
                    "send_btn": await self._first_visible(SELECTORS["media_send"], last=True) is not None}
        finally:
            await self._discard_preview()

    async def debug_inputs(self) -> dict:
        """Diagnostics: lists file inputs (accept values) after opening the attach menu; sends nothing."""
        btn = await self._first_visible(SELECTORS["attach"])
        await btn.click()
        await asyncio.sleep(1.5)
        res = await self._page.evaluate("() => ({inputs: Array.from(document.querySelectorAll('input[type=file]')).map(i => ({accept: i.getAttribute('accept'), parent: (i.parentElement && (i.parentElement.innerText || '').slice(0, 30))})), items: Array.from(document.querySelectorAll('[role=menu] *, [role=menuitem], li, [data-animate-dropdown-item]')).filter(e => e.children.length === 0 && (e.innerText || '').trim()).map(e => e.innerText.trim().slice(0, 30)).slice(0, 15)})")
        await self._page.keyboard.press("Escape")
        return {"inputs": res}

    async def qr_png(self) -> bytes | None:
        if not self._page or self._page.is_closed():
            return None
        for sel in SELECTORS["qr"]:
            loc = self._page.locator(sel).first
            try:
                if await loc.count() and await loc.is_visible():
                    return await loc.screenshot(type="png", timeout=4000)
            except Exception:  # noqa: BLE001
                continue
        return None
