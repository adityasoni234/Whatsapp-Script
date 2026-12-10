from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.models import Contact, utcnow
from .phone import normalize_phone
from .templating import sanitize

FIELDS = ("name", "phone", "email", "company", "custom_field_1", "custom_field_2", "consent")
SYNONYMS = {
    "name": ["name", "fullname", "contactname", "customername", "contact", "customer"],
    "phone": ["phone", "phonenumber", "mobile", "mobilenumber", "whatsapp", "whatsappnumber", "number", "cell",
              "tel", "telephone", "msisdn"],
    "email": ["email", "emailaddress", "mail"],
    "company": ["company", "organization", "organisation", "org", "business", "employer"],
    "custom_field_1": ["customfield1", "custom1", "field1", "customfielda"],
    "custom_field_2": ["customfield2", "custom2", "field2", "customfieldb"],
    "consent": ["consent", "optin", "optedin", "whatsappconsent", "permission", "consented", "marketingconsent"],
}
TRUTHY = {"yes", "y", "true", "1", "optin", "optedin", "opted in", "consented", "agreed", "granted", "ok"}
MAX_UNCOMPRESSED = 50 * 1024 * 1024


class ImportError_(ValueError):
    pass


def _key(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h).lower())


def parse_file(filename: str, content: bytes, max_bytes: int, max_rows: int) -> pd.DataFrame:
    if len(content) > max_bytes:
        raise ImportError_(f"File too large (limit {max_bytes // (1024 * 1024)} MB)")
    if not content:
        raise ImportError_("File is empty")
    ext = (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else ""
    if ext == "csv":
        if b"\x00" in content[:4096]:
            raise ImportError_("File does not look like a CSV")
        text = None
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, sep=None, engine="python")
        except Exception as e:  # noqa: BLE001
            raise ImportError_(f"Could not parse CSV: {e}") from e
    elif ext == "xlsx":
        if not content.startswith(b"PK"):
            raise ImportError_("File is not a valid .xlsx workbook")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_UNCOMPRESSED:
                    raise ImportError_("Workbook is too large when decompressed")
            df = pd.read_excel(io.BytesIO(content), dtype=str, engine="openpyxl", keep_default_na=False)
        except ImportError_:
            raise
        except Exception as e:  # noqa: BLE001
            raise ImportError_(f"Could not read Excel file: {e}") from e
    else:
        raise ImportError_("Unsupported file type. Upload a .csv or .xlsx file")
    if df.shape[1] > 100:
        raise ImportError_("Too many columns")
    if len(df) > max_rows:
        raise ImportError_(f"Too many rows (limit {max_rows})")
    if df.empty:
        raise ImportError_("No data rows found")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def detect_mapping(columns: list[str]) -> dict[str, str | None]:
    keyed = {_key(c): c for c in columns}
    mapping: dict[str, str | None] = {f: None for f in FIELDS}
    used: set[str] = set()
    for field_name, syns in SYNONYMS.items():
        for s in syns:
            if s in keyed and keyed[s] not in used:
                mapping[field_name] = keyed[s]
                used.add(keyed[s])
                break
    return mapping


@dataclass
class ImportResult:
    total_rows: int = 0
    imported: int = 0
    invalid: int = 0
    duplicates_in_file: int = 0
    duplicates_existing: int = 0
    consent_granted: int = 0
    duplicate_rows: list[dict] = field(default_factory=list)


def _cell(row, col) -> str:
    if not col:
        return ""
    v = row.get(col, "")
    return sanitize("" if v is None else str(v)).strip()[:500]


def import_dataframe(session: Session, df: pd.DataFrame, mapping: dict, default_region: str,
                     source: str, attest_consent: bool = False) -> ImportResult:
    if not mapping.get("phone") or mapping["phone"] not in df.columns:
        raise ImportError_("A phone column is required")
    for col in mapping.values():
        if col and col not in df.columns:
            raise ImportError_(f"Mapped column '{col}' not found in file")
    existing = {p for (p,) in session.execute(select(Contact.phone_e164).where(Contact.phone_e164.is_not(None)))}
    seen_in_file: set[str] = set()
    res = ImportResult(total_rows=len(df))
    for _, row in df.iterrows():
        row = row.to_dict()
        raw = _cell(row, mapping["phone"])
        pr = normalize_phone(raw, default_region)
        consent = attest_consent or _cell(row, mapping.get("consent")).lower() in TRUTHY
        name = _cell(row, mapping.get("name"))
        if pr.valid:
            if pr.e164 in seen_in_file:
                res.duplicates_in_file += 1
                res.duplicate_rows.append({"name": name, "phone": pr.e164, "reason": "duplicate in file"})
                continue
            if pr.e164 in existing:
                res.duplicates_existing += 1
                res.duplicate_rows.append({"name": name, "phone": pr.e164, "reason": "already in contacts"})
                continue
            seen_in_file.add(pr.e164)
        c = Contact(
            name=name[:200], phone_raw=raw[:64], phone_e164=pr.e164 if pr.valid else None, phone_valid=pr.valid,
            invalid_reason=None if pr.valid else pr.reason, email=_cell(row, mapping.get("email"))[:300],
            company=_cell(row, mapping.get("company"))[:300], custom_field_1=_cell(row, mapping.get("custom_field_1")),
            custom_field_2=_cell(row, mapping.get("custom_field_2")), consent=consent,
            consent_source=("operator attestation at import" if attest_consent else f"import:{source}")[:200] if consent else None, consent_at=utcnow() if consent else None,
            source=f"import:{source}"[:200],
        )
        session.add(c)
        res.imported += 1
        res.consent_granted += int(consent)
        if not pr.valid:
            res.invalid += 1
    session.commit()
    return res
