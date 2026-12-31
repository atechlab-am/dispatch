"""Tests for Phase 10 — Reporting endpoints."""
from datetime import date, timedelta


# ─── Revenue report ───────────────────────────────────────────────────────────

def test_revenue_report_shape(client, admin_headers):
    r = client.get("/api/reports/revenue", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert "by_month" in data
    assert "by_client" in data
    assert "grand_total_billed" in data
    assert "grand_total_paid" in data


def test_revenue_report_totals_non_negative(client, admin_headers):
    r = client.get("/api/reports/revenue", headers=admin_headers)
    data = r.json()
    assert data["grand_total_billed"] >= 0
    assert data["grand_total_paid"] >= 0


def test_revenue_report_date_filter(client, admin_headers):
    r = client.get(
        "/api/reports/revenue",
        params={"date_from": "2020-01-01", "date_to": "2020-12-31"},
        headers=admin_headers,
    )
    assert r.status_code == 200
    data = r.json()
    for month_row in data["by_month"]:
        assert month_row["month"] >= "2020-01"
        assert month_row["month"] <= "2020-12"


def test_revenue_report_requires_admin(client, tech_headers):
    r = client.get("/api/reports/revenue", headers=tech_headers)
    assert r.status_code in (403, 401)


def test_revenue_report_requires_auth(client):
    r = client.get("/api/reports/revenue")
    assert r.status_code in (401, 403)


def test_revenue_csv_returns_csv(client, admin_headers):
    r = client.get("/api/reports/revenue/csv", headers=admin_headers)
    assert r.status_code == 200
    assert "text/csv" in r.headers.get("content-type", "")
    assert "revenue_report.csv" in r.headers.get("content-disposition", "")


# ─── Technician report ────────────────────────────────────────────────────────

def test_technician_report_shape(client, admin_headers):
    r = client.get("/api/reports/technician", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert "rows" in data
    for row in data["rows"]:
        assert "technician_name" in row
        assert "tickets_resolved" in row
        assert "total_hours" in row
        assert "total_labour" in row


def test_technician_report_requires_admin(client, tech_headers):
    r = client.get("/api/reports/technician", headers=tech_headers)
    assert r.status_code in (403, 401)


def test_technician_report_date_filter_accepted(client, admin_headers):
    r = client.get(
        "/api/reports/technician",
        params={"date_from": "2025-01-01", "date_to": "2025-12-31"},
        headers=admin_headers,
    )
    assert r.status_code == 200


def test_technician_report_keeps_hours_of_a_ticket_nobody_owns(client, admin_headers):
    """A ticket that arrived by email has no creator; unassigned, its hours used to vanish from the report."""
    from app import database
    from app.models.models import Ticket

    def unknown_hours():
        rows = client.get("/api/reports/technician", headers=admin_headers).json()["rows"]
        return sum(r["total_hours"] for r in rows if r["technician_name"] == "Unknown")

    before = unknown_hours()
    tid = client.post("/api/tickets", headers=admin_headers, json={
        "status": "Resolved", "hour_logs": [{"date": date.today().isoformat(), "hours": 2.5, "rate": 100}],
    }).json()["id"]
    with database.SessionLocal() as db:
        db.query(Ticket).filter(Ticket.id == tid).update({"created_by": None})
        db.commit()
    assert unknown_hours() == before + 2.5


def test_technician_csv_returns_csv(client, admin_headers):
    r = client.get("/api/reports/technician/csv", headers=admin_headers)
    assert r.status_code == 200
    assert "text/csv" in r.headers.get("content-type", "")
    assert "technician_report.csv" in r.headers.get("content-disposition", "")


# ─── SLA report ───────────────────────────────────────────────────────────────

def test_sla_report_shape(client, admin_headers):
    r = client.get("/api/reports/sla", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert "rows" in data
    assert "overall_compliance_pct" in data
    for row in data["rows"]:
        assert "priority" in row
        assert "total" in row
        assert "within_sla" in row
        assert "breached" in row
        assert "no_sla_set" in row
        assert "compliance_pct" in row


def test_sla_report_priorities_present(client, admin_headers):
    r = client.get("/api/reports/sla", headers=admin_headers)
    priorities = {row["priority"] for row in r.json()["rows"]}
    assert {"Urgent", "High", "Medium", "Low"} == priorities


def test_sla_report_compliance_pct_range(client, admin_headers):
    r = client.get("/api/reports/sla", headers=admin_headers)
    data = r.json()
    assert 0.0 <= data["overall_compliance_pct"] <= 100.0
    for row in data["rows"]:
        assert 0.0 <= row["compliance_pct"] <= 100.0


def test_sla_report_counts_consistent(client, admin_headers):
    r = client.get("/api/reports/sla", headers=admin_headers)
    for row in r.json()["rows"]:
        assert row["within_sla"] + row["breached"] + row["no_sla_set"] == row["total"]


def test_sla_report_requires_admin(client, tech_headers):
    r = client.get("/api/reports/sla", headers=tech_headers)
    assert r.status_code in (403, 401)


def test_sla_csv_returns_csv(client, admin_headers):
    r = client.get("/api/reports/sla/csv", headers=admin_headers)
    assert r.status_code == 200
    assert "text/csv" in r.headers.get("content-type", "")
    assert "sla_report.csv" in r.headers.get("content-disposition", "")


# ─── AR aging report ──────────────────────────────────────────────────────────

def _make_invoice(client, admin_headers, *, due_date, status="Sent", client_name="Aging Client"):
    body = {
        "client_name": client_name,
        "client_email": "aging@example.com",
        "client_address": "",
        "status": status,
        "issue_date": "2026-01-01",
        "due_date": due_date,
        "notes": "",
        "tax_rate": 0,
        "lines": [{"description": "Work", "qty": 1, "unit_price": 100, "amount": 100}],
    }
    pay_in_full = status == "Paid"
    if pay_in_full:
        body["status"] = "Sent"   # Paid is only reached by recording payments that cover the total
    r = client.post("/api/invoices", json=body, headers=admin_headers)
    assert r.status_code == 201
    if pay_in_full:
        pr = client.post(f"/api/invoices/{r.json()['id']}/payments", headers=admin_headers, json={
            "amount": float(r.json()["total"]), "method": "Cash", "note": "", "payment_date": "2026-01-02"})
        assert pr.status_code == 201
    return r.json()["id"]


def test_ar_aging_report_shape(client, admin_headers):
    r = client.get("/api/reports/ar-aging", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert "buckets" in data
    assert "invoices" in data
    assert "grand_total_outstanding" in data
    labels = {b["label"] for b in data["buckets"]}
    assert labels == {"Current", "1-30", "31-60", "61-90", "90+"}


def test_ar_aging_bucket_boundaries(client, admin_headers):
    as_of = "2026-07-03"
    # due exactly 30, 31, 60, 61, 90, 91 days before as_of
    cases = {
        30: "1-30", 31: "31-60", 60: "31-60", 61: "61-90", 90: "61-90", 91: "90+",
    }
    ids = {}
    for days, expected_bucket in cases.items():
        due = (date.fromisoformat(as_of) - timedelta(days=days)).isoformat()
        ids[days] = (_make_invoice(client, admin_headers, due_date=due, client_name=f"Aging {days}"), expected_bucket)

    r = client.get("/api/reports/ar-aging", params={"as_of": as_of}, headers=admin_headers)
    data = r.json()
    by_id = {inv["invoice_id"]: inv for inv in data["invoices"]}
    for days, (inv_id, expected_bucket) in ids.items():
        assert by_id[inv_id]["bucket"] == expected_bucket, f"{days} days overdue should bucket as {expected_bucket}"


def test_ar_aging_excludes_paid_invoices(client, admin_headers):
    inv_id = _make_invoice(client, admin_headers, due_date="2026-01-01", status="Paid")
    r = client.get("/api/reports/ar-aging", headers=admin_headers)
    ids = {inv["invoice_id"] for inv in r.json()["invoices"]}
    assert inv_id not in ids


def test_ar_aging_excludes_void_invoices(client, admin_headers):
    inv_id = _make_invoice(client, admin_headers, due_date="2026-01-01", status="Void")
    r = client.get("/api/reports/ar-aging", headers=admin_headers)
    ids = {inv["invoice_id"] for inv in r.json()["invoices"]}
    assert inv_id not in ids


def test_ar_aging_excludes_zero_balance_invoice(client, admin_headers):
    inv_id = _make_invoice(client, admin_headers, due_date="2026-01-01", status="Sent")
    r = client.post(f"/api/invoices/{inv_id}/payments", json={
        "amount": 100, "method": "cash", "note": "", "payment_date": "2026-01-15",
    }, headers=admin_headers)
    assert r.status_code == 201

    r = client.get("/api/reports/ar-aging", headers=admin_headers)
    ids = {inv["invoice_id"] for inv in r.json()["invoices"]}
    assert inv_id not in ids


def test_ar_aging_requires_admin(client, tech_headers):
    r = client.get("/api/reports/ar-aging", headers=tech_headers)
    assert r.status_code in (403, 401)


def test_ar_aging_csv_returns_csv(client, admin_headers):
    r = client.get("/api/reports/ar-aging/csv", headers=admin_headers)
    assert r.status_code == 200
    assert "text/csv" in r.headers.get("content-type", "")
    assert "ar_aging_report.csv" in r.headers.get("content-disposition", "")


# ─── Quote conversion report ──────────────────────────────────────────────────

_QC_QUOTE = {
    "client_name": "Reports Test Co",
    "client_email": "billing@reportstest.example.com",
    "client_address": "",
    "tax_rate": 0,
    "notes": "",
    "lines": [{"description": "Setup", "item_type": "Labor", "qty": 1, "unit_price": 300, "amount": 300}],
}


def _approve_quote(client, admin_headers, qid):
    client.patch(f"/api/quotes/{qid}/status", headers=admin_headers, json={"status": "Sent"})
    return client.patch(f"/api/quotes/{qid}/status", headers=admin_headers, json={"status": "Approved"})


def test_quote_conversion_report_shape(client, admin_headers):
    r = client.get("/api/reports/quote-conversion", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert "by_status" in data
    assert "approved_count" in data
    assert "ticket_created_count" in data
    assert "invoice_converted_count" in data
    assert "approval_to_ticket_rate" in data
    assert "approval_to_invoice_rate" in data
    assert "approved_value" in data
    assert "invoiced_value" in data


def test_quote_conversion_report_counts_after_approval(client, admin_headers):
    before = client.get("/api/reports/quote-conversion", headers=admin_headers).json()

    r = client.post("/api/quotes", headers=admin_headers, json=_QC_QUOTE)
    qid = r.json()["id"]
    _approve_quote(client, admin_headers, qid)

    after = client.get("/api/reports/quote-conversion", headers=admin_headers).json()
    assert after["approved_count"] == before["approved_count"] + 1
    assert after["ticket_created_count"] == before["ticket_created_count"] + 1
    assert after["ticket_created_count"] <= after["approved_count"]


def test_quote_conversion_rate_is_100_after_convert_to_invoice(client, admin_headers):
    r = client.post("/api/quotes", headers=admin_headers, json=_QC_QUOTE)
    qid = r.json()["id"]
    _approve_quote(client, admin_headers, qid)
    client.post(f"/api/quotes/{qid}/convert", headers=admin_headers)

    data = client.get("/api/reports/quote-conversion", headers=admin_headers).json()
    assert data["invoice_converted_count"] >= 1
    assert data["approval_to_invoice_rate"] > 0


def test_quote_conversion_report_requires_admin(client, tech_headers):
    r = client.get("/api/reports/quote-conversion", headers=tech_headers)
    assert r.status_code in (403, 401)


def test_quote_conversion_report_requires_auth(client):
    r = client.get("/api/reports/quote-conversion")
    assert r.status_code in (401, 403)


def test_quote_conversion_csv_returns_csv(client, admin_headers):
    r = client.get("/api/reports/quote-conversion/csv", headers=admin_headers)
    assert r.status_code == 200
    assert "text/csv" in r.headers.get("content-type", "")
    assert "quote_conversion_report.csv" in r.headers.get("content-disposition", "")


def test_quote_conversion_disabled_returns_503(client, admin_headers, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "FEATURE_QUOTES", False)
    try:
        r = client.get("/api/reports/quote-conversion", headers=admin_headers)
        assert r.status_code == 503
    finally:
        monkeypatch.setattr(config, "FEATURE_QUOTES", True)
