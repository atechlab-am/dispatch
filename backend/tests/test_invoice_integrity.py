"""Invoice correctness: server-computed line amounts, exact cents, Paid only via payments, and
payment changes keeping status and tickets consistent."""
from decimal import Decimal

import pytest

from app.routers.invoices import _compute_totals, _line_amount, _money
from tests.test_invoices import INVOICE_BASE, _make_ticket_with_client


def _line(qty, price, amount=0):
    return {"description": "x", "qty": qty, "unit_price": price, "amount": amount}


def _invoice(client, headers, lines, status="Sent", tax_rate=0, **extra):
    r = client.post("/api/invoices", headers=headers, json={**INVOICE_BASE, "status": status, "tax_rate": tax_rate,
                                                              "lines": lines, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _pay(client, headers, iid, amount):
    return client.post(f"/api/invoices/{iid}/payments", headers=headers, json={
        "amount": float(amount), "method": "Cash", "note": "", "payment_date": "2026-06-10"})


def _put(client, headers, inv, **changes):
    payload = {k: inv[k] for k in ["client_id", "client_name", "client_email", "client_address",
                                    "issue_date", "due_date", "notes", "tax_rate", "status"]}
    payload["lines"] = [{"description": l["description"], "qty": l["qty"], "unit_price": l["unit_price"],
                         "amount": l["amount"]} for l in inv["lines"]]
    payload.update(changes)
    return client.put(f"/api/invoices/{inv['id']}", headers=headers, json=payload)


# ─── Totals are computed on the server, in exact cents ────────────────────────

def test_a_clients_line_amount_is_ignored(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(3, 10, amount=1)])   # claims $1 for 3 x $10
    assert inv["lines"][0]["amount"] == 30
    assert inv["subtotal"] == 30 and inv["total"] == 30


def test_update_also_recomputes_line_amounts(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 10)])
    r = _put(client, admin_headers, inv, lines=[_line(4, 25, amount=0.01)])
    assert r.status_code == 200
    assert r.json()["lines"][0]["amount"] == 100 and r.json()["total"] == 100


def test_cents_are_exact_not_float_artefacts():
    lines = [type("L", (), {"qty": 3, "unit_price": 0.1})(), type("L", (), {"qty": 1, "unit_price": 0.2})()]
    subtotal, tax, total = _compute_totals(lines, 0)
    assert (subtotal, tax, total) == (0.5, 0.0, 0.5)               # 0.30000000000000004 + 0.2 in floats
    qc = [type("L", (), {"qty": 1, "unit_price": 19.99})()]
    assert _compute_totals(qc, 0.14975) == (19.99, 2.99, 22.98)    # 19.99 * 0.14975 = 2.99350…
    assert _money("2.675") == Decimal("2.68")                       # half-up, not banker's / binary rounding
    assert _line_amount(type("L", (), {"qty": 1.5, "unit_price": 19.99})()) == Decimal("29.99")


def test_recurring_invoices_get_a_real_total(client, admin_headers):
    """The recurring job built lines without amounts, and totals were summed from them (so $0)."""
    from datetime import datetime, timezone
    import app.database as _db
    from app.models.models import RecurringInvoice
    from app.tasks import _fire_due_recurring_invoices

    rid = client.post("/api/recurring-invoices", headers=admin_headers, json={
        "name": "Total check", "interval": "monthly", "client_name": "Acme", "client_email": "", "client_address": "",
        "tax_rate": 0, "notes": "", "auto_send": False,
        "lines": [{"description": "Retainer", "qty": 2, "unit_price": 250}]}).json()["id"]
    db = _db.SessionLocal()
    try:
        db.query(RecurringInvoice).filter(RecurringInvoice.id == rid).update({"next_run": datetime(2020, 1, 1, tzinfo=timezone.utc)})
        db.commit()
    finally:
        db.close()
    _fire_due_recurring_invoices()
    db = _db.SessionLocal()
    try:
        last = db.query(RecurringInvoice).filter(RecurringInvoice.id == rid).first().last_invoice_id
    finally:
        db.close()
    inv = client.get(f"/api/invoices/{last}", headers=admin_headers).json()
    assert inv["total"] == 500 and inv["lines"][0]["amount"] == 500


# ─── Paid only through payments ───────────────────────────────────────────────

def test_cannot_set_paid_without_payments_covering_the_total(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 100)])
    r = _put(client, admin_headers, inv, status="Paid")
    assert r.status_code == 400 and "Paid" in r.json()["detail"]
    assert client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()["status"] == "Sent"


def test_cannot_create_a_priced_invoice_as_paid(client, admin_headers):
    r = client.post("/api/invoices", headers=admin_headers, json={**INVOICE_BASE, "status": "Paid", "lines": [_line(1, 100)]})
    assert r.status_code == 400


def test_a_zero_total_invoice_can_be_paid(client, admin_headers):
    inv = _invoice(client, admin_headers, [], status="Paid")
    assert inv["status"] == "Paid"


def test_a_paid_invoice_cannot_be_reopened_by_editing_status(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 100)])
    assert _pay(client, admin_headers, inv["id"], 100).status_code == 201
    inv = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()
    assert inv["status"] == "Paid"
    assert _put(client, admin_headers, inv, status="Sent").status_code == 400
    assert _put(client, admin_headers, inv, status="Draft").status_code == 400


def test_status_moves_that_are_allowed(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 100)], status="Draft")
    for target in ("Sent", "Draft", "Void", "Sent"):                  # incl. reinstating a void invoice
        r = _put(client, admin_headers, client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json(), status=target)
        assert r.status_code == 200 and r.json()["status"] == target
    paid = _invoice(client, admin_headers, [_line(1, 50)])
    _pay(client, admin_headers, paid["id"], 50)
    r = _put(client, admin_headers, client.get(f"/api/invoices/{paid['id']}", headers=admin_headers).json(), status="Void")
    assert r.status_code == 200 and r.json()["status"] == "Void"      # a paid invoice can still be voided


def test_dangling_client_or_ticket_is_a_422_not_a_500(client, admin_headers):
    base = {**INVOICE_BASE, "lines": []}
    assert client.post("/api/invoices", headers=admin_headers, json={**base, "client_id": 999999}).status_code == 422
    assert client.post("/api/invoices", headers=admin_headers, json={**base, "ticket_id": "TKT-9999-99999"}).status_code == 422
    inv = _invoice(client, admin_headers, [])
    assert _put(client, admin_headers, inv, client_id=999999).status_code == 422


# ─── Payments keep the invoice consistent ─────────────────────────────────────

def test_overpayment_is_refused_but_the_exact_balance_is_fine(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 100)])
    assert _pay(client, admin_headers, inv["id"], 100.01).status_code == 400
    assert _pay(client, admin_headers, inv["id"], 60).status_code == 201
    r = _pay(client, admin_headers, inv["id"], 40.01)
    assert r.status_code == 400 and "balance" in r.json()["detail"]
    assert _pay(client, admin_headers, inv["id"], 40).status_code == 201


def test_no_payment_on_a_settled_invoice(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 20)])
    _pay(client, admin_headers, inv["id"], 20)
    r = _pay(client, admin_headers, inv["id"], 1)
    assert r.status_code == 400


def test_deleting_a_payment_reopens_a_paid_invoice_and_its_tickets(client, admin_headers):
    cid, tid = _make_ticket_with_client(client, admin_headers, name="Reopen Co", company="Reopen Co")
    inv = client.post("/api/invoices", headers=admin_headers, json={**INVOICE_BASE, "client_id": cid, "tax_rate": 0, "lines": []}).json()
    client.post(f"/api/invoices/{inv['id']}/tickets", headers=admin_headers, json={"ticket_ids": [tid]})
    total = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()["total"]
    pid = _pay(client, admin_headers, inv["id"], total).json()["id"]
    assert client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()["status"] == "Paid"
    assert client.get(f"/api/tickets/{tid}", headers=admin_headers).json()["billing_status"] == "paid"

    assert client.delete(f"/api/invoices/payments/{pid}", headers=admin_headers).status_code == 204

    after = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()
    assert after["status"] == "Sent" and after["balance"] == total
    assert client.get(f"/api/tickets/{tid}", headers=admin_headers).json()["billing_status"] == "invoiced"
    import app.database as _db
    from app.models.models import AuditLog
    db = _db.SessionLocal()                    # invoice audit rows have no read endpoint, so check the table
    try:
        rows = db.query(AuditLog).filter(AuditLog.invoice_id == inv["id"]).all()
        actions = {(r.action, r.new_value) for r in rows}
        assert any(r.action == "payment_deleted" and r.actor_label == "Test Admin" for r in rows)
        assert ("status_changed", "Sent") in actions
        ticket_rows = db.query(AuditLog).filter(AuditLog.ticket_id == tid, AuditLog.action == "billing_changed").all()
        assert [(r.old_value, r.new_value) for r in ticket_rows] == [("paid", "invoiced")]
    finally:
        db.close()


def test_deleting_one_of_two_payments_on_an_unsettled_invoice_changes_nothing_else(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 100)])
    p1 = _pay(client, admin_headers, inv["id"], 30).json()["id"]
    _pay(client, admin_headers, inv["id"], 20)
    client.delete(f"/api/invoices/payments/{p1}", headers=admin_headers)
    after = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()
    assert after["status"] == "Sent" and after["amount_paid"] == 20


def test_raising_the_total_of_a_paid_invoice_makes_it_owe_again(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 100)])
    _pay(client, admin_headers, inv["id"], 100)
    inv = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()
    r = _put(client, admin_headers, inv, lines=[_line(1, 150)])
    assert r.status_code == 200
    assert r.json()["status"] == "Sent" and r.json()["balance"] == 50


def test_lowering_the_total_to_what_was_already_paid_settles_it(client, admin_headers):
    inv = _invoice(client, admin_headers, [_line(1, 100)])
    _pay(client, admin_headers, inv["id"], 60)
    inv = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()
    r = _put(client, admin_headers, inv, lines=[_line(1, 60)])
    assert r.status_code == 200 and r.json()["status"] == "Paid"


# ─── Voiding and bulk mark-paid ───────────────────────────────────────────────

def test_voiding_an_invoice_releases_tickets_that_it_alone_was_billing(client, admin_headers):
    cid, tid = _make_ticket_with_client(client, admin_headers, name="Void Co", company="Void Co")
    inv = client.post("/api/invoices", headers=admin_headers, json={**INVOICE_BASE, "client_id": cid, "tax_rate": 0, "lines": []}).json()
    client.post(f"/api/invoices/{inv['id']}/tickets", headers=admin_headers, json={"ticket_ids": [tid]})
    assert client.get(f"/api/tickets/{tid}", headers=admin_headers).json()["billing_status"] == "invoiced"

    full = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()
    assert _put(client, admin_headers, full, status="Void").status_code == 200
    assert client.get(f"/api/tickets/{tid}", headers=admin_headers).json()["billing_status"] == "unbilled"


def test_mark_paid_writes_an_audit_entry_and_is_idempotent(client, admin_headers):
    _cid, tid = _make_ticket_with_client(client, admin_headers, name="Bulk Co", company="Bulk Co")
    assert client.post("/api/invoices/tickets/mark-paid", headers=admin_headers, json={"ticket_ids": [tid]}).status_code == 204
    t = client.get(f"/api/tickets/{tid}", headers=admin_headers).json()
    assert t["billing_status"] == "paid" and t["status"] == "Closed"
    audit = client.get(f"/api/tickets/{tid}/audit", headers=admin_headers).json()
    mine = [e for e in audit if e["actor_label"] == "Test Admin" and e["new_value"] in ("paid", "Closed")]
    assert len(mine) == 2

    client.post("/api/invoices/tickets/mark-paid", headers=admin_headers, json={"ticket_ids": [tid, "TKT-NOPE-1"]})
    audit2 = client.get(f"/api/tickets/{tid}/audit", headers=admin_headers).json()
    assert len(audit2) == len(audit)       # nothing changed the second time, unknown ids ignored
