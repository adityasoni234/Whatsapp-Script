"""Username + password login. Public routes: status, setup (first time, from this computer only), login."""
from __future__ import annotations

import json
import os
import secrets

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..core.security import (OWNER, LoginLimiter, user_id_for, client_key, hash_password, is_authenticated, is_loopback_host,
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
    has_login = cfg.has_login
    ok = is_authenticated(request) or (not has_login and local)
    return {"password_required": has_login, "has_password": bool(cfg.password_hash), "google": True,
            "firebase_project": cfg.firebase_project, "setup_available": (not has_login) and local,
            "key_required": (not has_login) and (not local), "authenticated": ok}


@router.post("/setup")
def setup(body: SetupIn, request: Request):
    """Creates the login. Only possible while none exists and only from the computer running the app, so a stranger
    reaching a tunnel can never create one."""
    cfg = request.app.state.ctx.config
    if cfg.has_login:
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
        raise HTTPException(400, "No username/password login exists. Use Google sign-in or create one first")
    key = client_key(request)
    limiter.check(key)
    user_ok = secrets.compare_digest(body.username.strip().lower().encode(), cfg.username.lower().encode())
    pass_ok = verify_password(body.password, cfg.password_hash)        # always run: constant work either way
    if not (user_ok and pass_ok):
        limiter.failed(key)
        raise HTTPException(401, "Wrong username or password")
    limiter.ok(key)
    return {"token": make_session(cfg.session_secret, cfg.session_days), "days": cfg.session_days}


class GoogleIn(BaseModel):
    id_token: str = Field(..., min_length=20, max_length=6000)


def verify_google(id_token: str, project: str) -> dict:
    """Verifies a Firebase Auth ID token (signature, expiry, audience/issuer for this project). Overridden in tests."""
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token as g_id_token
    return g_id_token.verify_firebase_token(id_token, g_requests.Request(), audience=project)


@router.post("/google")
def google_login(body: GoogleIn, request: Request):
    """Sign in with Google (Firebase Auth). The account must be on the allow-list. The very first one, signed in on the
    computer running the app while no login exists, becomes the owner."""
    cfg = request.app.state.ctx.config
    key = client_key(request)
    limiter.check(key)
    try:
        claims = verify_google(body.id_token, cfg.firebase_project)
    except Exception:  # noqa: BLE001
        limiter.failed(key)
        raise HTTPException(401, "Google sign-in could not be verified")
    email = (claims.get("email") or "").lower()
    if not email or not claims.get("email_verified"):
        raise HTTPException(401, "Your Google account has no verified email")
    if email not in cfg.allowed_emails and not cfg.allow_any_google:
        if not cfg.has_login and is_loopback_host(request):      # first-time owner registration, from this computer only
            cfg.allowed_emails.add(email)
            cfg.emails_file.write_text("\n".join(sorted(cfg.allowed_emails)) + "\n")
            os.chmod(cfg.emails_file, 0o600)
            cfg.session_secret = secrets.token_urlsafe(48)
            (cfg.data_dir / ".session_secret").write_text(cfg.session_secret)
        else:
            limiter.failed(key)
            raise HTTPException(403, f"{email} is not allowed to use this messenger")
    limiter.ok(key)
    if not cfg.owner_file.exists() and cfg.allowed_emails == {email}:
        cfg.owner_file.write_text(email)               # very first account becomes the owner (keeps the existing data)
        os.chmod(cfg.owner_file, 0o600)
    # The owner keeps the main workspace (and the WhatsApp already linked there); every other account is isolated.
    uid = OWNER if email == cfg.owner_email else user_id_for(email)
    return {"token": make_session(cfg.session_secret, cfg.session_days, uid), "email": email}
