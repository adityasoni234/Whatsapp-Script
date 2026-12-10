from __future__ import annotations

from dataclasses import dataclass


class AutomationError(Exception):
    """An adapter-level failure.

    halts_campaign  – the engine must stop processing further contacts.
    safe_to_retry   – only meaningful when raised *before* the send click.
    fatal           – campaign goes to FAILED rather than PAUSED (e.g. WhatsApp restriction / CAPTCHA).
    """

    def __init__(self, code: str, message: str, *, halts_campaign: bool = True, safe_to_retry: bool = True,
                 fatal: bool = False):
        super().__init__(message)
        self.code, self.message = code, message
        self.halts_campaign, self.safe_to_retry, self.fatal = halts_campaign, safe_to_retry, fatal


def invalid_number(msg="Number is not on WhatsApp or is invalid") -> AutomationError:
    return AutomationError("INVALID_NUMBER", msg, halts_campaign=False, safe_to_retry=False)


def disconnected(msg="WhatsApp is not connected") -> AutomationError:
    return AutomationError("DISCONNECTED", msg)


def browser_closed(msg="The browser window was closed") -> AutomationError:
    return AutomationError("BROWSER_CLOSED", msg)


def recipient_unverified(msg="Could not verify that the open chat belongs to the intended recipient") -> AutomationError:
    return AutomationError("RECIPIENT_UNVERIFIED", msg)


def editor_not_found(msg="Message editor not found") -> AutomationError:
    return AutomationError("EDITOR_NOT_FOUND", msg)


def ui_changed(msg="WhatsApp Web interface did not match expectations") -> AutomationError:
    return AutomationError("UI_CHANGED", msg)


def restriction(msg) -> AutomationError:
    return AutomationError("RESTRICTION", msg, safe_to_retry=False, fatal=True)


def network(msg="Network connection problem") -> AutomationError:
    return AutomationError("NETWORK", msg)


def send_uncertain(msg="Could not confirm the outcome of the send") -> AutomationError:
    return AutomationError("SEND_UNCERTAIN", msg, safe_to_retry=False)


@dataclass
class SendEvidence:
    """What the interface showed after clicking send. `level` is one of the strings below."""
    level: str  # "sent" | "delivered" | "read"
    detail: str
