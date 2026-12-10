import io

import pytest
from openpyxl import Workbook

from app.services import importer, templating
from app.services.phone import normalize_phone
from app.services.reports import neutralize
from app.services.state import InvalidTransition, can_transition, transition
from app.models.models import Campaign, Contact


# ---- phone validation --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("raw,region,expected", [
    ("+91 98765 43210", "US", "+919876543210"),
    ("919876543210", "US", "+919876543210"),          # country code without '+'
    ("09876543210", "IN", "+919876543210"),           # national format + default region
    ("0091 98765-43210", "US", "+919876543210"),      # 00 prefix
    ("919876543210.0", "US", "+919876543210"),        # Excel float artefact
    ("(415) 555-2671", "US", "+14155552671"),
])
def test_phone_valid(raw, region, expected):
    r = normalize_phone(raw, region)
    assert r.valid and r.e164 == expected and r.digits == expected[1:]


@pytest.mark.parametrize("raw", ["", "abc", "12345", "+1 23", "9.19E+11", "+999999999999999"])
def test_phone_invalid(raw):
    r = normalize_phone(raw, "US")
    assert not r.valid and r.reason


# ---- templating ----------------------------------------------------------------------------------------------------
def values(**kw):
    base = dict(name="Priya Rao", first_name="Priya", company="Acme", email="p@x.io", phone="+1",
                custom_field_1="A", custom_field_2="B")
    base.update(kw)
    return base


def test_render_substitutes_all_variables():
    r = templating.render("Hi {{name}} / {{ first_name }} @ {{company}}\n{{custom_field_1}}", values())
    assert r.ok and r.text == "Hi Priya Rao / Priya @ Acme\nA"


def test_render_flags_empty_and_unknown():
    r = templating.render("{{name}} {{company}} {{bogus}}", values(company=""))
    assert not r.ok and r.empty_variables == ["company"] and r.unknown_variables == ["bogus"]


def test_values_are_not_re_expanded():
    r = templating.render("{{name}}", values(name="{{company}}"))
    assert r.text == "{{company}}"  # single pass; flagged malformed
    assert not r.ok


def test_validate_body():
    assert templating.validate_body("Hello {{name}} 😀") == []
    assert templating.validate_body("   ")
    assert any("Unknown" in p for p in templating.validate_body("{{nope}}"))
    assert any("Malformed" in p for p in templating.validate_body("Hi {{name"))
    assert templating.validate_body("x" * 5000)


def test_sanitize_strips_control_and_bidi():
    assert templating.sanitize("a\x00b‮c\r\nd") == "abc\nd"


# ---- importer ------------------------------------------------------------------------------------------------------
CSV = (b"Full Name,Mobile Number,E-mail,Organisation,Opt-in\n"
       b"Asha Verma,+919876543210,a@x.io,Acme,yes\n"
       b"Bad Number,12345,b@x.io,Acme,yes\n"
       b"Dup One,+91 98765 43210,c@x.io,Acme,no\n"
       b"No Consent,+919876543211,d@x.io,Beta,\n")


def test_detect_mapping():
    m = importer.detect_mapping(["Full Name", "Mobile Number", "E-mail", "Organisation", "Opt-in", "Custom Field 1"])
    assert m["name"] == "Full Name" and m["phone"] == "Mobile Number" and m["email"] == "E-mail"
    assert m["company"] == "Organisation" and m["consent"] == "Opt-in" and m["custom_field_1"] == "Custom Field 1"


def test_import_csv(db):
    df = importer.parse_file("c.csv", CSV, 10_000, 100)
    res = importer.import_dataframe(db, df, importer.detect_mapping(list(df.columns)), "US", "c.csv")
    assert (res.total_rows, res.imported, res.invalid, res.duplicates_in_file) == (4, 3, 1, 1)
    assert res.consent_granted == 2  # Asha + the invalid-number row (still not sendable)
    contacts = {c.name: c for c in db.query(Contact).all()}
    assert contacts["Asha Verma"].consent and contacts["Asha Verma"].phone_e164 == "+919876543210"
    assert not contacts["No Consent"].consent                      # absent consent is never assumed
    assert not contacts["Bad Number"].phone_valid and contacts["Bad Number"].invalid_reason


def test_import_detects_duplicates_against_existing(db):
    df = importer.parse_file("c.csv", CSV, 10_000, 100)
    m = importer.detect_mapping(list(df.columns))
    importer.import_dataframe(db, df, m, "US", "c.csv")
    res = importer.import_dataframe(db, df, m, "US", "again.csv")
    assert res.duplicates_existing >= 2 and res.imported == 1  # only the invalid row is re-added


def test_import_xlsx(db):
    wb = Workbook(); ws = wb.active
    ws.append(["Name", "Phone", "Company", "Consent"])
    ws.append(["Xavier", "+14155552671", "Globex", "TRUE"])
    ws.append(["Yara", "+14155552672", "Globex", "no"])
    buf = io.BytesIO(); wb.save(buf)
    df = importer.parse_file("c.xlsx", buf.getvalue(), 10_000, 100)
    res = importer.import_dataframe(db, df, importer.detect_mapping(list(df.columns)), "US", "c.xlsx")
    assert res.imported == 2 and res.consent_granted == 1


@pytest.mark.parametrize("name,content,msg", [
    ("a.exe", b"x", "Unsupported"),
    ("a.xlsx", b"not a zip", "valid .xlsx"),
    ("a.csv", b"", "empty"),
    ("a.csv", b"a,b\n" + b"1,2\n" * 5, "Too many rows"),
    ("a.csv", b"x" * 20_000, "too large"),
])
def test_parse_rejects(name, content, msg):
    with pytest.raises(importer.ImportError_, match=msg):
        importer.parse_file(name, content, 10_000, 3)


def test_phone_column_required(db):
    df = importer.parse_file("c.csv", CSV, 10_000, 100)
    with pytest.raises(importer.ImportError_):
        importer.import_dataframe(db, df, {"name": "Full Name", "phone": None}, "US", "c.csv")


def test_formula_injection_neutralised():
    assert neutralize("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert neutralize("+1 555") == "'+1 555" and neutralize("safe") == "safe"


# ---- state machine ---------------------------------------------------------------------------------------------
def test_state_transitions():
    c = Campaign(name="x", status="IDLE")
    for s in ("VALIDATING", "AWAITING_APPROVAL", "RUNNING", "PAUSED", "RUNNING", "COMPLETED", "AWAITING_APPROVAL"):
        transition(c, s)
    assert c.status == "AWAITING_APPROVAL"


@pytest.mark.parametrize("a,b", [("IDLE", "RUNNING"), ("AWAITING_APPROVAL", "PAUSED"), ("STOPPED", "RUNNING"),
                                 ("COMPLETED", "RUNNING"), ("FAILED", "RUNNING"), ("PAUSED", "COMPLETED")])
def test_illegal_transitions(a, b):
    assert not can_transition(a, b)
    with pytest.raises(InvalidTransition):
        transition(Campaign(name="x", status=a), b)
