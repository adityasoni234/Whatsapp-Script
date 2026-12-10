from __future__ import annotations

import secrets

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


def mask_phone(phone: str | None) -> str:
    if not phone:
        return ""
    digits = "".join(c for c in phone if c.isdigit())
    return f"+{'•' * max(len(digits) - 4, 0)}{digits[-4:]}"


class HostCheckMiddleware(BaseHTTPMiddleware):
    """Reject requests whose Host header is not loopback (DNS-rebinding defence)."""

    def __init__(self, app, allowed_hosts):
        super().__init__(app)
        self.allowed = set(allowed_hosts)

    async def dispatch(self, request: Request, call_next):
        host = request.headers.get("host", "")
        name = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
        if name not in self.allowed:
            return JSONResponse({"detail": "Forbidden host"}, status_code=403)
        return await call_next(request)


def require_token(request: Request) -> None:
    """No token to type. Browsers always attach an Origin header to cross-site requests, so a request is refused
    when it comes from a web page that is not this app or the configured hosted UI. A valid token is still accepted."""
    ctx = request.app.state.ctx
    supplied = request.headers.get("x-api-token", "")
    if supplied and secrets.compare_digest(supplied.encode(), ctx.config.api_token.encode()):
        return
    origin = request.headers.get("origin")
    if origin is None or origin in ctx.config.allowed_origins:
        return
    raise HTTPException(status_code=403, detail="Request from an unknown website was refused")
