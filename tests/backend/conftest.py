import pytest
from fastapi.testclient import TestClient

from app.core.config import load_config
from app.main_app import create_app
from fakes import FakeAdapter

TOKEN = "test-token"


@pytest.fixture
def cfg(tmp_path):
    return load_config(tmp_path, api_token=TOKEN, min_interval_seconds=0, default_interval_seconds=0)


@pytest.fixture
def fake():
    return FakeAdapter()


@pytest.fixture
def app(cfg, fake):
    return create_app(cfg, adapter=fake, nav_gap=0)


@pytest.fixture
def ctx(app):
    return app.state.ctx


@pytest.fixture
def client(app):
    with TestClient(app, headers={"X-API-Token": TOKEN}) as c:
        yield c


@pytest.fixture
def db(ctx):
    with ctx.session_factory() as s:
        yield s


def make_contacts(db, n=3, consent=True, company="Acme"):
    """Synthetic, clearly fake numbers (+1 555-01xx range is reserved for fiction but libphonenumber rejects it,
    so we use valid-format IN numbers that belong to no one in this test-suite)."""
    from app.models.models import Contact
    out = []
    for i in range(n):
        c = Contact(name=f"Test User {i}", phone_raw=f"+9198765432{i:02d}", phone_e164=f"+9198765432{i:02d}",
                    phone_valid=True, company=company, consent=consent, source="test")
        db.add(c)
        out.append(c)
    db.commit()
    return out


@pytest.fixture
def mk(db):
    return lambda **kw: make_contacts(db, **kw)
