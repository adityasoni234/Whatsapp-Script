from __future__ import annotations

import csv
import io

from openpyxl import Workbook

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def neutralize(value):
    """Prevent spreadsheet formula injection when a report is opened in Excel/Sheets."""
    if isinstance(value, str) and value.startswith(_DANGEROUS):
        return "'" + value
    return value


def to_csv(headers: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow([neutralize(v) for v in r])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(headers: list[str], rows: list[list], title: str = "Report") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(headers)
    for r in rows:
        ws.append([neutralize(v) if isinstance(v, str) else v for v in r])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


RECIPIENT_HEADERS = ["campaign_id", "contact_name", "phone", "status", "message", "attempted_at", "completed_at",
                     "error_code", "error_detail", "skip_reason", "retry_count", "ui_confirmation"]


def recipient_row(r) -> list:
    return [r.campaign_id, r.contact_name, r.phone, r.status, r.message,
            r.attempted_at.isoformat() + "Z" if r.attempted_at else "",
            r.completed_at.isoformat() + "Z" if r.completed_at else "", r.error_code or "", r.error_detail or "",
            r.skip_reason or "", r.retry_count, r.ui_confirmation or ""]


def export(headers, rows, fmt: str, title: str = "Report"):
    if fmt == "xlsx":
        return (to_xlsx(headers, rows, title),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx")
    return to_csv(headers, rows), "text/csv; charset=utf-8", "csv"
