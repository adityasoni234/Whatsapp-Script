from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from .errors import SendEvidence


class ConnState(str, Enum):
    DISCONNECTED = "DISCONNECTED"   # no browser
    LAUNCHING = "LAUNCHING"
    LOADING = "LOADING"             # browser open, WhatsApp Web not yet in a recognised state
    WAITING_QR = "WAITING_QR"       # QR visible, user must scan
    CONNECTED = "CONNECTED"         # chat list visible
    ERROR = "ERROR"


@dataclass
class ConnectionStatus:
    state: ConnState
    detail: str = ""
    account: str | None = None  # masked; only when reliably available

    def as_dict(self) -> dict:
        return {"state": self.state.value, "detail": self.detail, "account": self.account,
                "connected": self.state == ConnState.CONNECTED}


class OpenResult(str, Enum):
    OPENED = "OPENED"
    INVALID_NUMBER = "INVALID_NUMBER"


class WhatsAppAdapter(ABC):
    """Everything the engine needs from WhatsApp Web. The engine never touches the DOM.

    Implementations MUST raise `AutomationError` subclasses from errors.py and must fail closed: if something looks
    unexpected, raise rather than guess.
    """

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def disconnect(self) -> None: ...

    @abstractmethod
    async def forget_session(self) -> None: ...

    @abstractmethod
    async def status(self) -> ConnectionStatus: ...

    async def qr_png(self) -> bytes | None:
        """Screenshot of the login QR code, if one is showing (default: none)."""
        return None

    @abstractmethod
    async def ensure_ready(self) -> None:
        """Raise unless logged in, browser alive and no blocking dialog."""

    @abstractmethod
    async def check_blockers(self) -> None:
        """Raise `restriction`/`ui_changed` if WhatsApp shows a warning, restriction, CAPTCHA or unknown dialog."""

    @abstractmethod
    async def open_chat(self, phone_digits: str) -> OpenResult: ...

    @abstractmethod
    async def verify_recipient(self, phone_digits: str) -> str:
        """Return a short description of the evidence, or raise `recipient_unverified`."""

    @abstractmethod
    async def insert_message(self, text: str, image_path: str | None = None) -> None:
        """Type into an *empty* composer (or, with an image, attach it and type the caption) and read it back.
        Raise on draft present / mismatch."""

    @abstractmethod
    async def clear_composer(self) -> None:
        """Best-effort removal of any unsent text. Must never raise."""

    @abstractmethod
    async def outgoing_marker(self) -> str:
        """Opaque id of the newest outgoing message currently visible in the open chat ('' if none)."""

    @abstractmethod
    async def press_send(self) -> None: ...

    @abstractmethod
    async def confirm_sent(self, text: str, baseline: str) -> SendEvidence:
        """Raise `send_uncertain` unless a new outgoing message with matching text is visible."""
