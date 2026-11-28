"""CSV exports neutralise formula-looking cells (=, +, -, @, tab, CR), and our own import undoes it."""
import csv
import io

import pytest

from app import csvutil


# ─── The helper ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("value", [
    "=HYPERLINK(\"http://evil\",\"x\")", "=cmd|' /C calc'!A0", "+1 514 555 0100", "-1+1", "@SUM(A1)",
    "\t=1+1", "\r=1+1", "=1+1", "-abc", "+abc",
])
def test_formula_like_cells_are_prefixed(value):
    assert csvutil.sanitize_cell(value) == "'" + value


@pytest.mark.parametrize("value", ["hello", "", "Acme Corp", "a=b", "x+y", "50.00", "-50.00", "+5", "-12", 42, 3.14, -7, None, True])
def test_ordinary_cells_are_left_alone(value):
    assert csvutil.sanitize_cell(value) == value


def test_unescape_inverts_sanitize_for_every_trigger():
    for value in ["=1+1", "+1 514", "-x", "@a", "\t=1", "\r=1"]:
        assert csvutil.unescape_cell(csvutil.sanitize_cell(value)) == value


def test_unescape_does_not_touch_a_legitimate_leading_apostrophe():
    assert csvutil.unescape_cell("'tis the season") == "'tis the season"
    assert csvutil.unescape_cell("'") == "'"
    assert csvutil.unescape_cell("plain") == "plain"


def test_writer_sanitises_every_cell_and_still_quotes_properly():
    buf = io.StringIO()
    w = csvutil.writer(buf)
    w.writerow(["=evil", "ok", "a,b", "-5.00"])
    w.writerows([["@x", 1, None]])
    rows = list(csv.reader(io.StringIO(buf.getvalue())))
    assert rows[0] == ["'=evil", "ok", "a,b", "-5.00"]
    assert rows[1] == ["'@x", "1", ""]


# ─── Real exports ─────────────────────────────────────────────────────────────

def _no_cell_starts_with_a_trigger(text):
    for row in csv.reader(io.StringIO(text)):
        for cell in row:
            if cell.startswith(("=", "@", "\t", "\r")) or (cell.startswith(("+", "-")) and not _is_number(cell)):
                return False, cell
    return True, None


def _is_number(cell):
    try:
        float(cell)
        return True
    except ValueError:
        return False


def test_ticket_export_neutralises_attacker_controlled_fields(client, admin_headers):
    from tests.test_tickets import TICKET_BASE
    payload = {**TICKET_BASE, "title": "=HYPERLINK(\"http://evil\",\"click\")", "client_name": "@evil",
               "description": "+cmd", "service_lines": [], "hour_logs": [], "materials_used": []}
    assert client.post("/api/tickets", json=payload, headers=admin_headers).status_code == 201
    r = client.get("/api/tickets/export", headers=admin_headers)
    assert r.status_code == 200
    ok, bad = _no_cell_starts_with_a_trigger(r.text)
    assert ok, f"unescaped formula cell in export: {bad!r}"
    assert "'=HYPERLINK" in r.text and "'@evil" in r.text


def test_lead_export_neutralises_formulas_and_phone_numbers(client, admin_headers):
    r = client.post("/api/leads", json={"business_name": "=SUM(1+1)", "phone": "+1 514 555 0100",
                                         "notes": "@attack"}, headers=admin_headers)
    assert r.status_code == 201
    export = client.get("/api/leads/export", headers=admin_headers)
    ok, bad = _no_cell_starts_with_a_trigger(export.text)
    assert ok, f"unescaped formula cell in export: {bad!r}"


def test_lead_export_then_import_round_trips_formula_looking_values(client, admin_headers):
    lead = client.post("/api/leads", json={"business_name": "=RoundTrip Evil Co", "phone": "+1 514 555 0199",
                                            "notes": "-dash note"}, headers=admin_headers).json()
    export = client.get("/api/leads/export", headers=admin_headers)
    files = {"file": ("export.csv", io.BytesIO(export.text.encode("utf-8")), "text/csv")}
    imp = client.post("/api/leads/import", headers=admin_headers, files=files)
    assert imp.status_code == 200, imp.text
    again = next(l for l in client.get("/api/leads", headers=admin_headers).json() if l["id"] == lead["id"])
    assert again["business_name"] == "=RoundTrip Evil Co"      # no stray apostrophe added by the round trip
    assert again["phone"] == "+1 514 555 0199"
    assert again["notes"] == "-dash note"


def test_materials_import_unescapes_cells(client, admin_headers):
    csv_text = "name,description,unit_price\n'=Router,'+boxed,10\n"
    files = {"file": ("m.csv", io.BytesIO(csv_text.encode()), "text/csv")}
    r = client.post("/api/materials/import", headers=admin_headers, files=files)
    assert r.status_code in (200, 201), r.text
    names = [m["name"] for m in client.get("/api/materials", headers=admin_headers).json()]
    assert "=Router" in names and "'=Router" not in names
