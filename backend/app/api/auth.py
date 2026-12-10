"""Login for remote use. Public routes (no session needed): status and login."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..core.security import (LoginLimiter, client_key, is_authenticated, is_loopback_host, make_session,
                             verify_password)

router = APIRouter(prefix="/auth", tags=["auth"])
limiter = LoginLimiter()


class LoginIn(BaseModel):
    password: str = Field(..., max_length=200)


@router.get("/status")
def auth_status(request: Request):
    cfg = request.app.state.ctx.config
    local = is_loopback_host(request)
    ok = is_authenticated(request) or (not cfg.password_hash and local)
    return {"password_required": bool(cfg.password_hash), "key_required": (not local) and not cfg.password_hash,
            "authenticated": ok}


@router.post("/login")
def login(body: LoginIn, request: Request):
    cfg = request.app.state.ctx.config
    if not cfg.password_hash:
        raise HTTPException(400, "No password is set on this server")
    key = client_key(request)
    limiter.check(key)
    if not verify_password(body.password, cfg.password_hash):
        limiter.failed(key)
        raise HTTPException(401, "Wrong password")
    limiter.ok(key)
    return {"token": make_session(cfg.session_secret, cfg.session_days), "days": cfg.session_days}
