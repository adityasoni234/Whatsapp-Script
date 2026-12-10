from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


@dataclass
class Config:
    data_dir: Path
    api_token: str
    min_interval_seconds: int = 15
    default_interval_seconds: int = 30
    default_daily_limit: int = 100
    max_upload_bytes: int = 5 * 1024 * 1024
    max_import_rows: int = 10_000
    allowed_hosts: tuple = ("localhost", "127.0.0.1", "[::1]", "::1", "testserver")
    allowed_origins: tuple = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    )
    # Extra browser origins allowed to call this backend (e.g. a Firebase-hosted UI): WA_ALLOWED_ORIGINS=https://x.web.app
    whatsapp_url: str = "https://web.whatsapp.com/"
    browser_channel: str | None = None
    frontend_dist: Path | None = field(default=None)

    @property
    def db_url(self) -> str:
        return os.environ.get("WA_DATABASE_URL") or f"sqlite:///{self.data_dir / 'app.db'}"

    @property
    def profile_dir(self) -> Path:
        return self.data_dir / "browser_profile"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"


def _secure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def load_config(data_dir: Path | str | None = None, **overrides) -> Config:
    data_dir = Path(data_dir or os.environ.get("WA_DATA_DIR") or ROOT / "data").resolve()
    _secure_dir(data_dir)
    token = overrides.pop("api_token", None) or os.environ.get("WA_API_TOKEN")
    token_file = data_dir / ".api_token"
    if not token:
        if token_file.exists():
            token = token_file.read_text().strip()
        if not token:
            token = secrets.token_urlsafe(32)
            token_file.write_text(token)
            os.chmod(token_file, 0o600)
    dist = ROOT / "frontend" / "dist"
    cfg = Config(
        data_dir=data_dir,
        api_token=token,
        browser_channel=os.environ.get("WA_BROWSER_CHANNEL") or None,
        frontend_dist=dist if dist.exists() else None,
    )
    extra = tuple(o.strip().rstrip("/") for o in os.environ.get("WA_ALLOWED_ORIGINS", "").split(",")
                  if o.strip().startswith("https://") and "*" not in o)
    cfg.allowed_origins = cfg.allowed_origins + extra
    for k, v in overrides.items():
        setattr(cfg, k, v)
    _secure_dir(cfg.log_dir)
    _secure_dir(cfg.media_dir)
    return cfg
