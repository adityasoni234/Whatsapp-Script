"""Username + password login. Public routes: status, setup (first time, from this computer only), login."""
from __future__ import annotations

import json
import os
import secrets

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..core.security import (LoginLimiter, client_key, hash_password, is_authenticated, is_loopback_host,
                             make_session, verify_password)

router = APIRouter(prefix="/auth", tags=["auth"])
limiter = LoginLimiter()


class LoginIn(BaseModel):
    username: str = Field("", max_length=100)
    password: str = Field(..., max_length=200)


class SetupIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=100)
    password: str = Field(..., min_length=8, max_length=200)


@router.get("/status")
def auth_status(request: Request):
    cfg = request.app.state.ctx.config
    local = is_loopback_host(request)
    has_login = bool(cfg.password_hash)
    ok = is_authenticated(request) or (not has_login and local)
    return {"password_required": has_login, "setup_available": (not has_login) and local,
            "key_required": (not has_login) and (not local), "authenticated": ok}


@router.post("/setup")
def setup(body: SetupIn, request: Request):
    """Creates the login. Only possible while none exists and only from the computer running the app, so a stranger
    reaching a tunnel can never create one."""
    cfg = request.app.state.ctx.config
    if cfg.password_hash:
        raise HTTPException(409, "A login already exists")
    if not is_loopback_host(request):
        raise HTTPException(403, "Create the login on the computer running the messenger")
    cfg.username, cfg.password_hash = body.username.strip(), hash_password(body.password)
    cfg.session_secret = secrets.token_urlsafe(48)           # invalidates anything issued before
    cred = cfg.data_dir / ".credentials"
    cred.write_text(json.dumps({"username": cfg.username, "hash": cfg.password_hash}))
    os.chmod(cred, 0o600)
    sec = cfg.data_dir / ".session_secret"
    sec.write_text(cfg.session_secret)
    os.chmod(sec, 0o600)
    return {"token": make_session(cfg.session_secret, cfg.session_days)}


@router.post("/login")
def login(body: LoginIn, request: Request):
    cfg = request.app.state.ctx.config
    if not cfg.password_hash:
        raise HTTPException(400, "No login has been created yet")
    key = client_key(request)
    limiter.check(key)
    user_ok = secrets.compare_digest(body.username.strip().lower().encode(), cfg.username.lower().encode())
    pass_ok = verify_password(body.password, cfg.password_hash)        # always run: constant work either way
    if not (user_ok and pass_ok):
        limiter.failed(key)
        raise HTTPException(401, "Wrong username or password")
    limiter.ok(key)
    return {"token": make_session(cfg.session_secret, cfg.session_days), "days": cfg.session_days}
