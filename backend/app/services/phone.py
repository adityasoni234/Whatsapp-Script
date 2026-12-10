from __future__ import annotations

import re
from dataclasses import dataclass

import phonenumbers


@dataclass
class PhoneResult:
    valid: bool
    e164: str | None = None  # "+919876543210"
    reason: str | None = None

    @property
    def digits(self) -> str | None:
        return self.e164[1:] if self.e164 else None


def _clean(raw: str) -> str:
    s = (raw or "").strip()
    if re.fullmatch(r"\d+\.0+", s):  # Excel numeric cell exported as 919876543210.0
        s = s.split(".")[0]
    if re.fullmatch(r"\d(\.\d+)?[eE]\+?\d+", s):  # scientific notation = data already corrupted
        return ""
    s = re.sub(r"[\s\-().]", "", s)
    if s.startswith("00"):
        s = "+" + s[2:]
    return s


def normalize_phone(raw: str | None, default_region: str = "US") -> PhoneResult:
    s = _clean(raw or "")
    if not s:
        return PhoneResult(False, reason="Missing or unreadable phone number")
    if not re.fullmatch(r"\+?\d{6,17}", s):
        return PhoneResult(False, reason="Contains invalid characters")
    candidates: list[tuple[str, str | None]] = []
    if s.startswith("+"):
        candidates.append((s, None))
    else:
        candidates.append((s, default_region.upper() or None))
        candidates.append(("+" + s, None))  # country code supplied without '+'
    for text, region in candidates:
        try:
            num = phonenumbers.parse(text, region)
        except phonenumbers.NumberParseException:
            continue
        if phonenumbers.is_valid_number(num):
            return PhoneResult(True, phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164))
    if not s.startswith("+") and not default_region:
        return PhoneResult(False, reason="Country code required")
    return PhoneResult(False, reason="Not a valid phone number for the given country code")
