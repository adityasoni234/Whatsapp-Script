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
    expected = request.app.state.ctx.config.api_token
    supplied = request.headers.get("x-api-token", "")
    if not secrets.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or invalid API token")
