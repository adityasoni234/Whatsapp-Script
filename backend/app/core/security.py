from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


def mask_phone(phone: str | None) -> str:
    if not phone:
        return ""
    digits = "".join(c for c in phone if c.isdigit())
    return f"+{'•' * max(len(digits) - 4, 0)}{digits[-4:]}"


LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1", "testserver"}


def host_name(request: Request) -> str:
    host = request.headers.get("host", "")
    return (host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]").lower()


def is_loopback_host(request: Request) -> bool:
    return host_name(request) in LOOPBACK_HOSTS


class HostCheckMiddleware(BaseHTTPMiddleware):
    """Kept for compatibility: unknown Host names (a tunnel, a domain, or a DNS-rebinding page) are not refused here.
    They simply get no automatic access: every /api call from a non-loopback Host needs the private key (see
    require_token), which a rebinding page can never know."""

    def __init__(self, app, allowed_hosts):
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):
        return await call_next(request)


# ---- password + signed session tokens -------------------------------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        calc = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(h))
    except Exception:  # noqa: BLE001
        return False


OWNER = "owner"      # the account whose data lives in the main data folder (password login, local token, owner's Google)


def user_id_for(email: str) -> str:
    """Stable folder-safe id for a Google account: every account gets its own data and its own WhatsApp."""
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:20]


def make_session(secret: str, days: int, uid: str = OWNER) -> str:
    exp = str(int(time.time()) + days * 86400)
    if uid == OWNER:
        return f"{exp}.{hmac.new(secret.encode(), exp.encode(), hashlib.sha256).hexdigest()}"
    msg = f"{uid}.{exp}"
    return f"u.{uid}.{exp}.{hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()}"


def session_user(secret: str, token: str) -> str | None:
    """The user id a valid session token belongs to, else None."""
    try:
        parts = token.split(".")
        if len(parts) == 2:
            exp, sig = parts
            msg, uid = exp, OWNER
        elif len(parts) == 4 and parts[0] == "u" and parts[1].isalnum():
            _, uid, exp, sig = parts
            msg = f"{uid}.{exp}"
        else:
            return None
        good = hmac.compare_digest(sig, hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest())
        return uid if good and int(exp) > time.time() else None
    except Exception:  # noqa: BLE001
        return None


def session_valid(secret: str, token: str) -> bool:
    return session_user(secret, token) is not None


def request_user(request: Request) -> str | None:
    """Which user's data this request is for (None = not authenticated)."""
    cfg = request.app.state.ctx.config
    if not is_authenticated(request):
        return OWNER if (not cfg.has_login and is_loopback_host(request)) else None
    if cfg.has_login:
        supplied = request.headers.get("x-api-token", "")
        if supplied and secrets.compare_digest(supplied.encode(), cfg.api_token.encode()):
            return OWNER
        return session_user(cfg.session_secret, _bearer(request))
    return OWNER


def _bearer(request: Request) -> str:
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else ""


def is_authenticated(request: Request) -> bool:
    cfg = request.app.state.ctx.config
    supplied = request.headers.get("x-api-token", "")
    # The local api token is a same-computer convenience (scripts, dev proxy): never honoured through a tunnel/domain
    # once a login exists.
    if supplied and secrets.compare_digest(supplied.encode(), cfg.api_token.encode()) and (
            not cfg.has_login or is_loopback_host(request)):
        return True
    bearer = _bearer(request)
    if cfg.has_login:
        return session_valid(cfg.session_secret, bearer)
    if bearer and secrets.compare_digest(bearer.encode(), cfg.api_token.encode()):   # private-link key (no login set)
        return True
    return False


class LoginLimiter:
    """Slows password guessing: 5 failures per client lock that client out for a minute (doubling)."""

    def __init__(self):
        self.fails: dict[str, tuple[int, float]] = {}

    def check(self, key: str) -> None:
        n, until = self.fails.get(key, (0, 0.0))
        if until > time.time():
            raise HTTPException(status_code=429, detail=f"Too many attempts. Try again in {int(until - time.time()) + 1}s")

    def failed(self, key: str) -> None:
        n, _ = self.fails.get(key, (0, 0.0))
        n += 1
        self.fails[key] = (n, time.time() + min(60 * 2 ** (n // 5 - 1), 3600) if n % 5 == 0 else 0.0)

    def ok(self, key: str) -> None:
        self.fails.pop(key, None)


def client_key(request: Request) -> str:
    if request.app.state.ctx.config.trust_proxy:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "?"


def require_token(request: Request) -> None:
    """With a password configured, every API call needs a valid session (or the local api token). Without one, the
    app is loopback-only and protected by the Origin check below: browsers always attach an Origin header to
    cross-site requests, so pages from unknown websites are refused."""
    ctx = request.app.state.ctx
    if ctx.config.has_login:
        if is_authenticated(request):
            return
        raise HTTPException(status_code=401, detail="Login required")
    if is_authenticated(request):
        return
    if not is_loopback_host(request):      # reached through a tunnel / domain: the private key is mandatory
        raise HTTPException(status_code=401, detail="Private access link required")
    origin = request.headers.get("origin")
    if origin is None or origin in ctx.config.allowed_origins:
        return
    raise HTTPException(status_code=403, detail="Request from an unknown website was refused")
