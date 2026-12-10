"""Structured JSON logging with redaction of phone numbers and tokens.

Message bodies are never passed to the logger by application code; the filter below is a second line of defence.
"""
from __future__ import annotations

import json
import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s\-()]{7,}\d")
_TOKEN = re.compile(r"(?i)(token|authorization|cookie|secret)([\"'=:\s]+)([^\s\"',}]+)")


def redact(text: str) -> str:
    text = _TOKEN.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    return _PHONE.sub(lambda m: "***" + re.sub(r"\D", "", m.group(0))[-2:], text)


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        for k, v in list(getattr(record, "ctx", {}).items()):
            if isinstance(v, str):
                record.ctx[k] = redact(v)
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        ctx = getattr(record, "ctx", None)
        if ctx:
            payload.update(ctx)
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(log_dir: Path, level: int = logging.INFO) -> None:
    root = logging.getLogger("wa")
    if getattr(root, "_configured", False):
        return
    root.setLevel(level)
    fmt = JsonFormatter()
    file_h = RotatingFileHandler(log_dir / "app.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    stream_h = logging.StreamHandler()
    for h in (file_h, stream_h):
        h.setFormatter(fmt)
        h.addFilter(RedactFilter())
        root.addHandler(h)
    root._configured = True  # type: ignore[attr-defined]


def log(logger: logging.Logger, level: int, msg: str, **ctx) -> None:
    logger.log(level, msg, extra={"ctx": ctx})
