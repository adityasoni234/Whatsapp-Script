from __future__ import annotations

from sqlalchemy.orm import Session

from ..core.config import Config
from ..models.models import AppSetting


def get_settings(session: Session, cfg: Config) -> dict:
    stored = {s.key: s.value for s in session.query(AppSetting).all()}
    return {
        "default_country": stored.get("default_country", "IN"),
        "interval_seconds": max(int(stored.get("interval_seconds", cfg.default_interval_seconds)),
                                cfg.min_interval_seconds),
        "daily_limit": int(stored.get("daily_limit", cfg.default_daily_limit)),
        "min_interval_seconds": cfg.min_interval_seconds,
    }


def update_settings(session: Session, cfg: Config, data: dict) -> dict:
    for key in ("default_country", "interval_seconds", "daily_limit"):
        if key in data and data[key] is not None:
            val = data[key]
            if key == "interval_seconds":
                val = max(int(val), cfg.min_interval_seconds)
            if key == "daily_limit":
                val = max(int(val), 1)
            if key == "default_country":
                val = str(val).upper()[:2]
            row = session.get(AppSetting, key)
            if row:
                row.value = str(val)
            else:
                session.add(AppSetting(key=key, value=str(val)))
    session.commit()
    return get_settings(session, cfg)
