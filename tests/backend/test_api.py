import io
import json
import time

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine, inspect

from app.models.models import Base

CSV = (b"Name,Phone,Company,Consent\nAsha,+919876543210,Acme,yes\nBen,+919876543211,Acme,yes\n"
       b"Cy,12345,Acme,yes\nDee,+919876543212,,yes\n")


def test_token_and_host_protection(app):
    with TestClient(app) as c:
        assert c.get("/api/settings").status_code == 200  # no token needed from a non-browser / same-origin caller
        assert c.get("/api/settings", headers={"Origin": "https://evil.example.com"}).status_code == 403
        assert c.post("/api/campaigns/stop-all", headers={"Origin": "https://evil.example.com"}).status_code == 403
        assert c.get("/api/settings", headers={"Origin": "http://127.0.0.1:8000"}).status_code == 200
        assert c.get("/api/settings", headers={"X-API-Token": "test-token"}).status_code == 200
        # a non-loopback Host (tunnel, domain, DNS-rebinding page) gets nothing without the private key
        assert c.get("/api/settings", headers={"Host": "evil.example.com"}).status_code == 401
        assert c.get("/api/settings", headers={"Host": "evil.example.com", "Authorization": "Bearer wrong"}).status_code == 401
        assert c.get("/api/settings", headers={"Host": "x.trycloudflare.com", "Authorization": "Bearer test-token"}).status_code == 200
        page = c.get("/", headers={"Host": "x.trycloudflare.com"})
        assert "wa-token" not in page.text      # the key is never embedded in a page served over a tunnel
        assert c.get("/healthz").status_code == 200


def test_import_flow_via_api(client):
    prev = client.post("/api/contacts/import/preview", files={"file": ("c.csv", CSV)}).json()
    assert prev["mapping"]["phone"] == "Phone" and prev["rows"] == 4
    res = client.post("/api/contacts/import", files={"file": ("c.csv", CSV)},
                      data={"mapping": json.dumps(prev["mapping"]), "country": "IN"}).json()
    assert res["imported"] == 4 and res["invalid"] == 1
    lst = client.get("/api/contacts").json()
    assert lst["stats"]["total"] == 4 and lst["stats"]["invalid"] == 1 and lst["stats"]["eligible"] == 3
    inv = client.get("/api/contacts/export-invalid")
    assert inv.status_code == 200 and b"12345" in inv.content
    again = client.post("/api/contacts/import", files={"file": ("c.csv", CSV)},
                        data={"mapping": json.dumps(prev["mapping"]), "country": "IN"}).json()
    assert again["duplicates_existing"] == 3
    bad = client.post("/api/contacts/import/preview", files={"file": ("evil.exe", b"MZ")})
    assert bad.status_code == 422


def test_manual_contact_validation_and_duplicates(client):
    r = client.post("/api/contacts", json={"name": "A", "phone": "+91 98765 43210", "consent": True})
    assert r.status_code == 201 and r.json()["phone_e164"] == "+919876543210"
    assert client.post("/api/contacts", json={"name": "B", "phone": "919876543210"}).status_code == 409
    r = client.post("/api/contacts", json={"name": "C", "phone": "nope"})
    assert r.status_code == 201 and r.json()["phone_valid"] is False
    cid = r.json()["id"]
    assert client.patch(f"/api/contacts/{cid}", json={"selected": False}).json()["selected"] is False


def test_bulk_consent_needs_attestation(client):
    cid = client.post("/api/contacts", json={"name": "A", "phone": "+919876543210"}).json()["id"]
    assert client.post("/api/contacts/bulk", json={"action": "grant_consent", "ids": [cid]}).status_code == 422
    ok = client.post("/api/contacts/bulk", json={"action": "grant_consent", "ids": [cid], "attest": True})
    assert ok.json()["affected"] == 1
    c = client.get("/api/contacts").json()["items"][0]
    assert c["consent"] and c["consent_source"] == "bulk attestation by operator"


def test_template_preview_and_validation(client):
    r = client.post("/api/templates", json={"name": "t", "body": "Hi {{name}} 😀\nfrom {{company}}"})
    assert r.status_code == 201
    assert client.post("/api/templates", json={"name": "t", "body": "x"}).status_code == 409
    assert client.post("/api/templates", json={"name": "bad", "body": "Hi {{nope}}"}).status_code == 422
    p = client.post("/api/templates/preview", json={"body": "Hi {{name}} {{company}}"}).json()
    assert p["text"] == "Hi Alex Example Example Co" and p["length"] == 26 and p["sample"]


def _seed(client):
    client.post("/api/contacts/import", files={"file": ("c.csv", CSV)},
                data={"mapping": json.dumps({"name": "Name", "phone": "Phone", "company": "Company",
                                             "consent": "Consent"}), "country": "IN"})
    return client.post("/api/templates", json={"name": "t", "body": "Hi {{name}} at {{company}}"}).json()["id"]


def test_campaign_lifecycle_via_api(client, fake):
    tid = _seed(client)
    r = client.post("/api/campaigns", json={"template_id": tid, "name": "Launch"})
    assert r.status_code == 201
    snap = r.json()
    assert snap["status"] == "AWAITING_APPROVAL" and snap["eligible"] == 2 and snap["skipped"] == 2
    cid = snap["id"]
    # approval is mandatory and explicit
    assert client.post(f"/api/campaigns/{cid}/approve", json={"confirm": False, "expected_pending": 2}).status_code == 422
    assert client.post(f"/api/campaigns/{cid}/approve", json={"confirm": True, "expected_pending": 7}).status_code == 409
    assert fake.sent == []
    assert client.post(f"/api/campaigns/{cid}/approve", json={"confirm": True, "expected_pending": 2}).status_code == 200
    for _ in range(100):
        s = client.get(f"/api/campaigns/{cid}").json()
        if s["status"] == "COMPLETED":
            break
        time.sleep(0.05)
    assert s["status"] == "COMPLETED" and s["sent"] == 2
    recips = client.get(f"/api/campaigns/{cid}/recipients", params={"status": "SKIPPED"}).json()
    assert recips["total"] == 2 and {r["skip_reason"].split(":")[0] for r in recips["items"]} == {
        "Invalid phone", "Unresolved variables"}
    # history, export
    h = client.get("/api/history/messages", params={"search": "asha"}).json()
    assert h["total"] == 1 and h["items"][0]["status"] == "SENT_CONFIRMED"
    csv_rep = client.get(f"/api/campaigns/{cid}/report")
    assert b"SENT_CONFIRMED" in csv_rep.content
    wb = load_workbook(io.BytesIO(client.get(f"/api/campaigns/{cid}/report", params={"format": "xlsx"}).content))
    assert wb.active.max_row == 5
    assert client.get("/api/history/duplicates").json() == []
    d = client.get("/api/dashboard").json()
    assert d["totals"]["messages_sent"] == 2 and d["whatsapp"]["connected"]


def test_campaign_validation_errors(client):
    assert client.post("/api/campaigns", json={"template_id": 999}).status_code == 404
    tid = client.post("/api/templates", json={"name": "t", "body": "Hi {{name}}"}).json()["id"]
    r = client.post("/api/campaigns", json={"template_id": tid})
    assert r.status_code == 422 and "No selected contacts" in r.json()["detail"]["problems"][0]
    client.post("/api/contacts", json={"name": "NoConsent", "phone": "+919876543210"})
    r = client.post("/api/campaigns", json={"template_id": tid})
    assert r.status_code == 422 and "No eligible" in r.json()["detail"]["problems"][0]


def test_stop_all_and_data_deletion(client, fake):
    tid = _seed(client)
    cid = client.post("/api/campaigns", json={"template_id": tid}).json()["id"]
    assert client.post("/api/campaigns/stop-all").json() == {"stopped": []}
    assert client.post(f"/api/campaigns/{cid}/stop").json()["status"] == "STOPPED"
    assert client.post("/api/data/delete", json={"confirm": "no"}).status_code == 422
    assert client.post("/api/data/delete", json={"confirm": "DELETE"}).json()["deleted"] is True
    assert client.get("/api/contacts").json()["total"] == 0
    assert client.get("/api/campaigns").json() == []


def test_settings_enforce_minimum_interval(app):
    app.state.ctx.config.min_interval_seconds = 15
    with TestClient(app, headers={"X-API-Token": "test-token"}) as c:
        assert c.put("/api/settings", json={"interval_seconds": 5}).json()["interval_seconds"] == 15
        assert c.put("/api/settings", json={"default_country": "in"}).json()["default_country"] == "IN"


def test_migrations_match_models(cfg, app):
    insp = inspect(create_engine(cfg.db_url))
    for table in Base.metadata.sorted_tables:
        cols = {c["name"] for c in insp.get_columns(table.name)}
        assert cols == {c.name for c in table.columns}, table.name
    assert "alembic_version" in insp.get_table_names()


PNG = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)


def test_template_image_upload_validation_and_campaign_snapshot(client, fake, cfg):
    tid = _seed(client)
    bad = client.post(f"/api/templates/{tid}/image", files={"file": ("x.png", b"not an image")})
    assert bad.status_code == 422
    big = client.post(f"/api/templates/{tid}/image", files={"file": ("x.png", PNG + b"0" * (5 * 1024 * 1024))})
    assert big.status_code == 422
    ok = client.post(f"/api/templates/{tid}/image", files={"file": ("x.png", PNG)})
    assert ok.status_code == 200 and ok.json()["image_file"].endswith(".png")
    assert client.get(f"/api/templates/{tid}/image").content == PNG
    snap = client.post("/api/campaigns", json={"template_id": tid}).json()
    assert snap["has_image"]
    cid = snap["id"]
    client.post(f"/api/campaigns/{cid}/approve", json={"confirm": True, "expected_pending": 2})
    for _ in range(100):
        if client.get(f"/api/campaigns/{cid}").json()["status"] == "COMPLETED":
            break
        time.sleep(0.05)
    # every message carried the image, and the template can drop it without affecting the finished campaign
    assert len(fake.images) == 2 and all(p and p.endswith(".png") for _, p in fake.images)
    assert client.delete(f"/api/templates/{tid}/image").json()["image_file"] is None
    assert client.get(f"/api/campaigns/{cid}").json()["has_image"]


def test_long_message_rejected_for_image_caption(client):
    tid = client.post("/api/templates", json={"name": "long", "body": "Hi {{name}} " + "x" * 1100}).json()["id"]
    r = client.post(f"/api/templates/{tid}/image", files={"file": ("x.png", PNG)})
    assert r.status_code == 422 and "caption" in r.json()["detail"]


def test_card_upload_by_mobile_number_and_matching(client, db):
    import io, zipfile
    from conftest import make_contacts
    contacts = make_contacts(db, 2)                       # +919876543200, +919876543201
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("9876543201.png", PNG + b"1")
        zf.writestr("__MACOSX/._9876543201.png", b"junk")
    files = [("files", ("9876543200.png", PNG + b"0")), ("files", ("cards.zip", z.getvalue())),
             ("files", ("Dr_Mehta.png", PNG)), ("files", ("9876543299.png", b"not an image")),
             ("files", ("+91 98765 43200.png", PNG))]
    r = client.post("/api/cards", files=files).json()
    assert r["saved"] == 2
    reasons = {x["file"]: x["reason"] for x in r["rejected"]}
    assert "mobile number" in reasons["Dr_Mehta.png"] and "JPG" in reasons["9876543299.png"]
    assert "Same number" in reasons["+91 98765 43200.png"]
    listing = client.get("/api/cards").json()
    assert {c["phone"]: c["contact_name"] for c in listing["cards"]} == {
        "+919876543200": "Test User 0", "+919876543201": "Test User 1"}
    again = client.post("/api/cards", files=[("files", ("9876543200.png", PNG + b"9"))]).json()
    assert again["replaced"] == 1 and again["saved"] == 0
