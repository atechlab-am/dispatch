"""An invoice must bill exactly what its ticket shows, exactly once.

Regression tests for: hourly services billed on top of their hour logs, travel fees left out, tickets
staying "unbilled" after being invoiced, and tickets closed as paid by an invoice with money owing.
"""
import itertools

import pytest

from app import config
from app import database as _db
from app.models.models import AuditLog, Ticket

_n = itertools.count(1)


def _svc(type_, **kw):
    return {"service_id": "s", "name": "Service", "type": type_, **kw}


def _log(hours, rate, description="work"):
    return {"date": "2026-12-01", "hours": hours, "rate": rate, "description": description}


def _ticket(client, headers, **kw):
    body = {"client_name": f"Billing Co {next(_n)}", "title": "Work", "status": "Resolved", **kw}
    r = client.post("/api/tickets", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _invoice(client, headers, *, amount=None, **kw):
    lines = [{"description": "x", "qty": 1, "unit_price": amount}] if amount else []
    r = client.post("/api/invoices", json={"client_name": "Billing Co", "tax_rate": 0, "lines": lines, **kw}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _attach(client, headers, inv, *tickets):
    return client.post(f"/api/invoices/{inv['id']}/tickets", json={"ticket_ids": [t["id"] for t in tickets]}, headers=headers)


def _shown_total(client, headers, ticket):
    items = client.get("/api/tickets", params={"search": ticket["id"]}, headers=headers).json()["items"]
    return next(t["grand_total"] for t in items if t["id"] == ticket["id"])


def _get(client, headers, kind, id_):
    return client.get(f"/api/{kind}/{id_}", headers=headers).json()


def _save_unchanged(client, headers, inv):
    keys = ("ticket_id", "client_id", "client_name", "client_email", "client_address", "status",
            "issue_date", "due_date", "notes", "tax_rate", "lines")
    r = client.put(f"/api/invoices/{inv['id']}", json={k: inv[k] for k in keys}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ── the invoice bills what the ticket shows ───────────────────────────────────

@pytest.mark.parametrize("work,expected", [
    pytest.param({"service_lines": [_svc("hourly", rate=110)], "hour_logs": [_log(2, 110)]}, 220, id="hourly-service-with-hours"),
    pytest.param({"service_lines": [_svc("hourly", rate=110)]}, 0, id="hourly-service-without-hours"),
    pytest.param({"travel_fee": "travel_30", "hour_logs": [_log(1, 100)]}, 160, id="travel-fee"),
    pytest.param({"service_lines": [_svc("flat", base=250, per_unit=25, extra_qty=6)]}, 400, id="flat-with-extras"),
    pytest.param({"service_lines": [_svc("per_unit", rate=150, qty=3)]}, 450, id="per-unit"),
    pytest.param({"hour_logs": [_log(0.33, 85.55), _log(1.25, 85.55)]}, 135.17, id="odd-cents"),
    pytest.param({"service_lines": [_svc("flat", base=200), _svc("hourly", rate=130)], "hour_logs": [_log(1.5, 130)],
                  "materials_used": [{"name": "Cable", "unit_price": 12.5, "qty": 2}], "travel_fee": "travel_30p"}, 500, id="everything"),
])
def test_attached_ticket_bills_what_the_ticket_shows(client, admin_headers, work, expected):
    t = _ticket(client, admin_headers, **work)
    r = _attach(client, admin_headers, _invoice(client, admin_headers), t)
    assert r.status_code == 200, r.text
    inv = r.json()
    assert inv["total"] == pytest.approx(expected)
    assert _shown_total(client, admin_headers, t) == pytest.approx(expected)
    assert _save_unchanged(client, admin_headers, inv)["total"] == inv["total"]


def test_travel_line_is_removed_with_its_ticket(client, admin_headers):
    t = _ticket(client, admin_headers, travel_fee="travel_15")
    inv = _attach(client, admin_headers, _invoice(client, admin_headers), t).json()
    assert [l["description"] for l in inv["lines"]] == [f"[{t['id']}] Travel (Within 15 km)"]
    after = client.delete(f"/api/invoices/{inv['id']}/tickets/{t['id']}", headers=admin_headers).json()
    assert (after["lines"], after["total"]) == ([], 0)


def test_very_long_labour_description_still_attaches(client, admin_headers):
    t = _ticket(client, admin_headers, hour_logs=[_log(1, 100, "x" * 2000)])
    r = _attach(client, admin_headers, _invoice(client, admin_headers), t)
    assert r.status_code == 200
    assert len(r.json()["lines"][0]["description"]) == 500


# ── a ticket is billed once ───────────────────────────────────────────────────

def test_invoice_made_from_a_ticket_bills_that_ticket(client, admin_headers):
    t = _ticket(client, admin_headers, hour_logs=[_log(1, 100)])
    inv = _invoice(client, admin_headers, amount=100, ticket_id=t["id"])
    assert [x["id"] for x in inv["linked_tickets"]] == [t["id"]]
    assert _get(client, admin_headers, "tickets", t["id"])["billing_status"] == "invoiced"
    offered = client.get("/api/invoices/unbilled-tickets", params={"client_name": t["client_name"]}, headers=admin_headers).json()
    assert offered == []

    again = client.post("/api/invoices", json={"client_name": "x", "ticket_id": t["id"]}, headers=admin_headers)
    assert again.status_code == 409 and inv["id"] in again.json()["detail"]
    assert _attach(client, admin_headers, _invoice(client, admin_headers), t).status_code == 409

    client.post(f"/api/invoices/{inv['id']}/payments", json={"amount": 100}, headers=admin_headers)
    paid = _get(client, admin_headers, "tickets", t["id"])
    assert (paid["billing_status"], paid["status"]) == ("paid", "Closed")


def test_detaching_the_source_ticket_makes_it_billable_again(client, admin_headers):
    t = _ticket(client, admin_headers, hour_logs=[_log(1, 100)])
    inv = _invoice(client, admin_headers, ticket_id=t["id"], lines=[
        {"description": f"[{t['id']}] Labour", "qty": 1, "unit_price": 100}])
    after = client.delete(f"/api/invoices/{inv['id']}/tickets/{t['id']}", headers=admin_headers).json()
    assert (after["ticket_id"], after["linked_tickets"], after["total"]) == (None, [], 0)
    assert _attach(client, admin_headers, _invoice(client, admin_headers), t).json()["total"] == 100


def test_void_invoice_cannot_come_back_once_its_ticket_is_on_another(client, admin_headers):
    t = _ticket(client, admin_headers, hour_logs=[_log(1, 100)])
    first = _attach(client, admin_headers, _invoice(client, admin_headers), t).json()
    body = {"client_name": "x", "lines": first["lines"]}
    assert client.put(f"/api/invoices/{first['id']}", json={**body, "status": "Void"}, headers=admin_headers).status_code == 200
    second = _attach(client, admin_headers, _invoice(client, admin_headers), t).json()
    r = client.put(f"/api/invoices/{first['id']}", json={**body, "status": "Draft"}, headers=admin_headers)
    assert r.status_code == 409 and second["id"] in r.json()["detail"]


def _approved_quote(client, headers, **kw):
    q = client.post("/api/quotes", json={"client_name": f"Quote Co {next(_n)}", "tax_rate": 0,
                                         "lines": [{"description": "Install", "qty": 1, "unit_price": 500}], **kw}, headers=headers).json()
    client.patch(f"/api/quotes/{q['id']}/status", json={"status": "Sent"}, headers=headers)
    return client.patch(f"/api/quotes/{q['id']}/status", json={"status": "Approved"}, headers=headers).json()


def test_converting_a_quote_bills_its_work_order(client, admin_headers):
    q = _approved_quote(client, admin_headers)
    inv = client.post(f"/api/quotes/{q['id']}/convert", headers=admin_headers).json()
    assert _get(client, admin_headers, "tickets", q["ticket_id"])["billing_status"] == "invoiced"
    linked = _get(client, admin_headers, "invoices", inv["invoice_id"])["linked_tickets"]
    assert [t["id"] for t in linked] == [q["ticket_id"]]


def test_quote_cannot_be_converted_once_its_work_order_is_invoiced(client, admin_headers):
    q = _approved_quote(client, admin_headers)
    inv = _attach(client, admin_headers, _invoice(client, admin_headers), {"id": q["ticket_id"]}).json()
    r = client.post(f"/api/quotes/{q['id']}/convert", headers=admin_headers)
    assert r.status_code == 409 and inv["id"] in r.json()["detail"]


def test_quote_for_extra_work_on_an_invoiced_ticket_still_converts(client, admin_headers):
    """The quote was written from an existing ticket, so that ticket's own invoice is for something else."""
    t = _ticket(client, admin_headers, hour_logs=[_log(1, 100)])
    first = _attach(client, admin_headers, _invoice(client, admin_headers), t).json()
    q = _approved_quote(client, admin_headers, ticket_id=t["id"])
    r = client.post(f"/api/quotes/{q['id']}/convert", headers=admin_headers)
    assert r.status_code == 201, r.text
    assert _get(client, admin_headers, "invoices", r.json()["invoice_id"])["linked_tickets"] == []
    assert [x["id"] for x in _get(client, admin_headers, "invoices", first["id"])["linked_tickets"]] == [t["id"]]


# ── paid means paid ───────────────────────────────────────────────────────────

def test_attaching_to_a_paid_invoice_reopens_it(client, admin_headers):
    inv = _invoice(client, admin_headers, amount=50)
    client.post(f"/api/invoices/{inv['id']}/payments", json={"amount": 50}, headers=admin_headers)
    t = _ticket(client, admin_headers, hour_logs=[_log(1, 100)])
    r = _attach(client, admin_headers, inv, t).json()
    assert (r["status"], r["total"], r["balance"]) == ("Sent", 150, 100)
    ticket = _get(client, admin_headers, "tickets", t["id"])
    assert (ticket["status"], ticket["billing_status"]) == ("Resolved", "invoiced")


def test_cannot_attach_to_a_void_invoice(client, admin_headers):
    inv = _invoice(client, admin_headers, status="Void")
    t = _ticket(client, admin_headers)
    assert _attach(client, admin_headers, inv, t).status_code == 400
    assert _get(client, admin_headers, "tickets", t["id"])["billing_status"] == "unbilled"


@pytest.mark.parametrize("path", ["invoices", "quotes"])
def test_tax_rate_is_a_fraction(client, admin_headers, path):
    for bad in (13, -0.13):
        assert client.post(f"/api/{path}", json={"client_name": "x", "tax_rate": bad}, headers=admin_headers).status_code == 422
