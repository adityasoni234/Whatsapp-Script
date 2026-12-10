"""Password login for remote use."""
import pytest
from fastapi.testclient import TestClient

from app.api import auth as auth_api
from app.core.config import load_config
from app.core.security import hash_password, make_session, session_valid, verify_password
from app.main_app import create_app
from fakes import FakeAdapter


@pytest.fixture
def secured(tmp_path):
    cfg = load_config(tmp_path, api_token="local-token", username="Aditya", password_hash=hash_password("correct horse"),
                      min_interval_seconds=0, default_interval_seconds=0)
    auth_api.limiter.fails.clear()
    app = create_app(cfg, adapter=FakeAdapter(), nav_gap=0)
    with TestClient(app) as c:
        yield c


def test_hashing_and_sessions():
    h = hash_password("pw-12345678")
    assert verify_password("pw-12345678", h) and not verify_password("nope", h)
    assert h != hash_password("pw-12345678")                       # salted
    t = make_session("secret", 1)
    assert session_valid("secret", t) and not session_valid("other", t) and not session_valid("secret", t + "x")
    assert not session_valid("secret", "1.deadbeef")


def test_everything_needs_login_when_a_password_is_set(secured):
    assert secured.get("/api/settings").status_code == 401
    st = secured.get("/api/auth/status").json()
    assert st["password_required"] and not st["authenticated"] and not st["setup_available"]
    assert secured.post("/api/auth/login", json={"username": "aditya", "password": "wrong"}).status_code == 401
    tok = secured.post("/api/auth/login", json={"username": "aditya", "password": "correct horse"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert secured.get("/api/settings", headers=h).status_code == 200
    assert secured.get("/api/auth/status", headers=h).json()["authenticated"] is True
    assert secured.get("/api/settings", headers={"Authorization": "Bearer 1.bad"}).status_code == 401
    # an unknown website can't ride on an Origin either: login is still required
    assert secured.get("/api/settings", headers={"Origin": "http://127.0.0.1:8000"}).status_code == 401


def test_guessing_is_throttled(secured):
    for _ in range(5):
        assert secured.post("/api/auth/login", json={"username": "aditya", "password": "x"}).status_code == 401
    r = secured.post("/api/auth/login", json={"username": "aditya", "password": "correct horse"})
    assert r.status_code == 429                                   # locked out even with the right password


def test_qr_endpoint_requires_login_and_serves_png(secured, tmp_path):
    assert secured.get("/api/whatsapp/qr").status_code == 401
    tok = secured.post("/api/auth/login", json={"username": "aditya", "password": "correct horse"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    secured.app.state.ctx.adapter.connected = False
    r = secured.get("/api/whatsapp/qr", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"


def test_remote_bind_refused_without_password(tmp_path, monkeypatch):
    import asyncio, importlib, sys
    monkeypatch.setenv("WA_DATA_DIR", str(tmp_path)); monkeypatch.setenv("WA_HOST", "0.0.0.0")
    monkeypatch.delenv("WA_PASSWORD", raising=False)
    sys.path.insert(0, "backend")
    sys.modules.pop("main", None)
    m = importlib.import_module("main")
    with pytest.raises(SystemExit, match="password"):
        asyncio.run(m.serve())


def test_wrong_username_is_refused_even_with_right_password(secured):
    assert secured.post("/api/auth/login", json={"username": "someone", "password": "correct horse"}).status_code == 401


def test_local_token_is_not_honoured_through_a_tunnel_once_a_login_exists(secured):
    assert secured.get("/api/settings", headers={"X-API-Token": "local-token"}).status_code == 200            # same computer
    assert secured.get("/api/settings", headers={"X-API-Token": "local-token", "Host": "x.trycloudflare.com"}).status_code == 401
    assert secured.get("/api/settings", headers={"Authorization": "Bearer local-token", "Host": "x.trycloudflare.com"}).status_code == 401


def test_first_time_setup_only_from_this_computer(tmp_path):
    cfg = load_config(tmp_path, api_token="t", min_interval_seconds=0, default_interval_seconds=0)
    auth_api.limiter.fails.clear()
    with TestClient(create_app(cfg, adapter=FakeAdapter(), nav_gap=0)) as c:
        assert c.get("/api/auth/status").json()["setup_available"] is True
        assert c.post("/api/auth/setup", json={"username": "boss", "password": "longenough1"},
                      headers={"Host": "x.trycloudflare.com"}).status_code == 403     # a stranger on the tunnel can't
        r = c.post("/api/auth/setup", json={"username": "boss", "password": "longenough1"})
        assert r.status_code == 200
        assert c.post("/api/auth/setup", json={"username": "x" * 3, "password": "anotherpass1"}).status_code == 409
        assert c.get("/api/settings").status_code == 401                               # now locked, even locally
        tok = c.post("/api/auth/login", json={"username": "BOSS", "password": "longenough1"}).json()["token"]
        assert c.get("/api/settings", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
    assert (tmp_path / ".credentials").exists()
    again = load_config(tmp_path, api_token="t")           # survives a restart
    assert again.username == "boss" and again.password_hash


# ---- Google sign-in (Firebase Auth ID tokens; verification stubbed) ------------------------------------------------
def _stub_google(monkeypatch, claims):
    def fake(token, project):
        if token.startswith("bad"):
            raise ValueError("bad token")
        assert project == "whatsapp-d8c76"
        return claims
    monkeypatch.setattr(auth_api, "verify_google", fake)


def test_google_first_owner_then_only_allowed_accounts(tmp_path, monkeypatch):
    cfg = load_config(tmp_path, api_token="t", min_interval_seconds=0, default_interval_seconds=0)
    auth_api.limiter.fails.clear()
    tok = "g" * 40
    with TestClient(create_app(cfg, adapter=FakeAdapter(), nav_gap=0)) as c:
        _stub_google(monkeypatch, {"email": "Owner@Example.com", "email_verified": True})
        # a stranger on the tunnel cannot claim ownership
        assert c.post("/api/auth/google", json={"id_token": tok}, headers={"Host": "x.trycloudflare.com"}).status_code == 403
        r = c.post("/api/auth/google", json={"id_token": tok})                       # from this computer: becomes owner
        assert r.status_code == 200 and r.json()["email"] == "owner@example.com"
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        assert c.get("/api/settings").status_code == 401 and c.get("/api/settings", headers=h).status_code == 200
        # another Google account is refused, from anywhere
        _stub_google(monkeypatch, {"email": "other@example.com", "email_verified": True})
        assert c.post("/api/auth/google", json={"id_token": tok}).status_code == 403
        # the owner can log in again through the tunnel host
        _stub_google(monkeypatch, {"email": "owner@example.com", "email_verified": True})
        assert c.post("/api/auth/google", json={"id_token": tok}, headers={"Host": "x.trycloudflare.com"}).status_code == 200
        # unverified email / invalid token
        _stub_google(monkeypatch, {"email": "owner@example.com", "email_verified": False})
        assert c.post("/api/auth/google", json={"id_token": tok}).status_code == 401
        assert c.post("/api/auth/google", json={"id_token": "bad" + "x" * 40}).status_code == 401
    assert load_config(tmp_path, api_token="t").allowed_emails == {"owner@example.com"}      # remembered across restarts
