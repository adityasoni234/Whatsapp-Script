"""Strict, side-effect-free template rendering. No eval, no Jinja: only whitelisted {{variables}} are substituted."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

ALLOWED_VARIABLES = ("name", "first_name", "company", "email", "phone", "custom_field_1", "custom_field_2")
MAX_BODY = 4000
VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f‪-‮⁦-⁩]")  # control + bidi override chars


class TemplateError(ValueError):
    pass


def sanitize(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return _CTRL.sub("", text)


def extract_variables(body: str) -> list[str]:
    seen: list[str] = []
    for m in VAR_RE.finditer(body or ""):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


def validate_body(body: str) -> list[str]:
    """Returns a list of blocking problems (empty = OK)."""
    problems = []
    clean = sanitize(body)
    if not clean.strip():
        problems.append("Template is empty")
    if len(clean) > MAX_BODY:
        problems.append(f"Template exceeds {MAX_BODY} characters")
    unknown = [v for v in extract_variables(clean) if v not in ALLOWED_VARIABLES]
    if unknown:
        problems.append("Unknown variables: " + ", ".join("{{%s}}" % v for v in unknown))
    stripped = VAR_RE.sub("", clean)
    if "{{" in stripped or "}}" in stripped:
        problems.append("Malformed placeholder: unmatched '{{' or '}}'")
    return problems


@dataclass
class Rendered:
    text: str
    empty_variables: list[str] = field(default_factory=list)  # known variable but contact has no value
    unknown_variables: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.empty_variables and not self.unknown_variables


def contact_values(contact) -> dict[str, str]:
    name = (contact.name or "").strip()
    return {
        "name": name,
        "first_name": name.split()[0] if name else "",
        "company": (contact.company or "").strip(),
        "email": (contact.email or "").strip(),
        "phone": contact.phone_e164 or "",
        "custom_field_1": (contact.custom_field_1 or "").strip(),
        "custom_field_2": (contact.custom_field_2 or "").strip(),
    }


def render(body: str, values: dict[str, str]) -> Rendered:
    body = sanitize(body)
    empty, unknown = [], []

    def sub(m: re.Match) -> str:
        var = m.group(1)
        if var not in ALLOWED_VARIABLES:
            if var not in unknown:
                unknown.append(var)
            return m.group(0)
        val = sanitize(values.get(var, "")).strip()
        if not val:
            if var not in empty:
                empty.append(var)
            return m.group(0)
        return val

    text = VAR_RE.sub(sub, body)  # single pass: substituted values are never re-expanded
    if ("{{" in text or "}}" in text) and not (empty or unknown):
        unknown.append("<malformed>")
    return Rendered(text=text, empty_variables=empty, unknown_variables=unknown)
