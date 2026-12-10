"""Mock WhatsApp interface used by all automated tests. No real contacts, no browser."""
from __future__ import annotations

import asyncio

from app.automation.base import ConnectionStatus, ConnState, OpenResult, WhatsAppAdapter
from app.automation.errors import (SendEvidence, browser_closed, disconnected, editor_not_found,
                                   recipient_unverified, restriction, send_uncertain)


class FakeAdapter(WhatsAppAdapter):
    def __init__(self):
        self.connected = True
        self.invalid: set[str] = set()          # digits WhatsApp says are not on WhatsApp
        self.unverifiable: set[str] = set()     # digits whose chat cannot be verified
        self.uncertain: set[str] = set()        # digits whose send cannot be confirmed
        self.no_editor: set[str] = set()
        self.restricted_on: str | None = None   # digits at which a restriction dialog appears
        self.close_browser_after_sends: int | None = None
        self.level = "sent"
        self.sent: list[tuple[str, str]] = []   # what really "left" the fake
        self.opened: list[str] = []
        self.images: list[tuple] = []
        self.composer = ""
        self.current = ""
        self._marker = 0
        self.hooks: dict[str, callable] = {}

    async def _hook(self, name, *a):
        h = self.hooks.get(name)
        if h:
            r = h(*a)
            if asyncio.iscoroutine(r):
                await r
            await asyncio.sleep(0)

    async def qr_png(self): return None if self.connected else b"\x89PNG\r\n\x1a\nqr"
    async def connect(self): self.connected = True
    async def disconnect(self): self.connected = False
    async def forget_session(self): self.connected = False

    async def status(self):
        return ConnectionStatus(ConnState.CONNECTED if self.connected else ConnState.DISCONNECTED, "", "+••••1234")

    async def ensure_ready(self):
        if not self.connected:
            raise browser_closed()
        if self.close_browser_after_sends is not None and len(self.sent) >= self.close_browser_after_sends:
            self.connected = False
            raise browser_closed()

    async def check_blockers(self):
        if self.restricted_on and self.current == self.restricted_on:
            raise restriction("Your account is restricted")

    async def open_chat(self, digits):
        await self._hook("open", digits)
        self.current = digits
        self.opened.append(digits)
        self.composer = ""
        return OpenResult.INVALID_NUMBER if digits in self.invalid else OpenResult.OPENED

    async def verify_recipient(self, digits):
        if digits in self.unverifiable:
            raise recipient_unverified()
        return "fake jid match"

    async def insert_message(self, text, image_path=None):
        self.images.append((self.current, image_path))
        await self._hook("insert", self.current)
        if self.current in self.no_editor:
            raise editor_not_found()
        self.composer = text

    async def clear_composer(self): self.composer = ""
    async def outgoing_marker(self): return str(self._marker)

    async def press_send(self):
        await self._hook("send", self.current)
        self.sent.append((self.current, self.composer))
        if self.current not in self.uncertain:
            self._marker += 1
        self.composer = ""

    async def confirm_sent(self, text, baseline):
        if self.current in self.uncertain:
            raise send_uncertain()
        return SendEvidence(self.level, "fake bubble")
