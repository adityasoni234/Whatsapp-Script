from __future__ import annotations

import json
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
    # Remote use: with a password set the app may listen on other interfaces (WA_HOST) and answer other host names
    # (WA_ALLOWED_HOSTS). Without a password it only ever serves loopback.
    username: str = ""
    allow_any_google: bool = False                      # WA_ALLOW_ANY_GOOGLE=1: ANY verified Google account may log in
    allowed_emails: set = field(default_factory=set)   # Google accounts allowed to log in (Firebase Auth)
    firebase_project: str = "whatsapp-d8c76"
    password_hash: str | None = None
    session_secret: str = ""
    host: str = "127.0.0.1"
    session_days: int = 14
    trust_proxy: bool = False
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
    def has_login(self) -> bool:
        return bool(self.password_hash or self.allowed_emails or self.allow_any_google)

    @property
    def owner_file(self) -> Path:
        return self.data_dir / ".owner_email"

    @property
    def owner_email(self) -> str:
        """The Google account whose data (and WhatsApp) is the main data folder. Everyone else gets their own."""
        if self.owner_file.exists():
            return self.owner_file.read_text().strip().lower()
        return ""

    @property
    def users_dir(self) -> Path:
        return self.data_dir / "users"

    @property
    def emails_file(self) -> Path:
        return self.data_dir / ".allowed_emails"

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
    from .security import hash_password
    cred_file = data_dir / ".credentials"
    username = overrides.pop("username", "")
    password_hash = overrides.pop("password_hash", None)
    if password_hash is None:
        if os.environ.get("WA_PASSWORD"):
            username, password_hash = os.environ.get("WA_USERNAME", "admin"), hash_password(os.environ["WA_PASSWORD"])
        elif cred_file.exists():
            try:
                c = json.loads(cred_file.read_text())
                username, password_hash = c["username"], c["hash"]
            except (ValueError, KeyError):
                password_hash = None
    secret_file = data_dir / ".session_secret"
    if not secret_file.exists():
        secret_file.write_text(secrets.token_urlsafe(48))
        os.chmod(secret_file, 0o600)
    cfg = Config(
        data_dir=data_dir,
        api_token=token,
        browser_channel=os.environ.get("WA_BROWSER_CHANNEL") or None,
        username=username or "admin", password_hash=password_hash, session_secret=secret_file.read_text().strip(),
        host=os.environ.get("WA_HOST", "127.0.0.1"), trust_proxy=os.environ.get("WA_TRUST_PROXY") == "1",
        frontend_dist=dist if dist.exists() else None,
    )
    extra = tuple(o.strip().rstrip("/") for o in os.environ.get("WA_ALLOWED_ORIGINS", "").split(",")
                  if o.strip().startswith("https://") and "*" not in o)
    cfg.allowed_origins = cfg.allowed_origins + extra
    cfg.allowed_hosts = cfg.allowed_hosts + tuple(h.strip().lower() for h in os.environ.get("WA_ALLOWED_HOSTS", "").split(",")
                                                  if h.strip() and "*" not in h)
    emails = {e.strip().lower() for e in os.environ.get("WA_ALLOWED_EMAILS", "").split(",") if e.strip()}
    if cfg.emails_file.exists():
        emails |= {e.strip().lower() for e in cfg.emails_file.read_text().splitlines() if e.strip() and not e.startswith("#")}
    cfg.allowed_emails = emails
    cfg.allow_any_google = os.environ.get("WA_ALLOW_ANY_GOOGLE") == "1"
    cfg.firebase_project = os.environ.get("WA_FIREBASE_PROJECT", cfg.firebase_project)
    for k, v in overrides.items():
        setattr(cfg, k, v)
    _secure_dir(cfg.log_dir)
    _secure_dir(cfg.media_dir)
    return cfg
