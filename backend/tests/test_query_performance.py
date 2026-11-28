"""Index coverage, SQL-side dashboard counts, and literal LIKE search."""
from sqlalchemy import inspect

BASE = {
    "status": "Open", "priority": "Medium", "client_type": "business", "client_name": "Perf Co",
    "client_email": "p@x.com", "client_phone": "", "client_address": "", "title": "t", "description": "",
    "internal_notes": "", "travel_fee": "travel_none", "service_lines": [], "hour_logs": [],
}


def _mk(client, admin_headers, **kw):
    r = client.post("/api/tickets", json={**BASE, **kw}, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_foreign_keys_and_filter_columns_are_indexed():
    from app import database
    insp = inspect(database.engine)
    indexed = lambda t: {c for i in insp.get_indexes(t) for c in i["column_names"][:1]}
    assert {"client_id", "assigned_to", "status", "created_at"} <= indexed("tickets")
    assert {"client_id", "status", "ticket_id"} <= indexed("invoices")
    for table, col in [("invoice_lines", "invoice_id"), ("invoice_payments", "invoice_id"),
                       ("ticket_comments", "ticket_id"), ("hour_logs", "ticket_id"),
                       ("quote_lines", "quote_id"), ("refresh_tokens", "user_id")]:
        assert col in indexed(table), (table, col)


def test_dashboard_counts_match_tickets(client, admin_headers):
    before = client.get("/api/dashboard", headers=admin_headers).json()
    _mk(client, admin_headers, title="perf-open")
    _mk(client, admin_headers, title="perf-closed", status="Closed")
    after = client.get("/api/dashboard", headers=admin_headers).json()
    card = lambda d, label: next(s["value"] for s in d["stats"] if s["label"] == label)
    assert card(after, "Total Tickets") == card(before, "Total Tickets") + 2
    assert card(after, "Active") == card(before, "Active") + 1
    assert card(after, "Resolved / Closed") == card(before, "Resolved / Closed") + 1
    assert after["status_counts"]["Closed"] == before["status_counts"]["Closed"] + 1


def test_search_treats_like_wildcards_literally(client, admin_headers):
    tag = "pct-zq"
    a = _mk(client, admin_headers, title=f"{tag} 100% done")
    b = _mk(client, admin_headers, title=f"{tag} 1000 done")
    ids = {t["id"] for t in client.get("/api/tickets", params={"search": "100%"}, headers=admin_headers).json()["items"]}
    assert a in ids and b not in ids
    ids = {t["id"] for t in client.get("/api/tickets", params={"search": "%"}, headers=admin_headers).json()["items"]}
    assert a in ids and b not in ids   # only titles that literally contain "%"
    r = client.get("/api/search", params={"q": "_"}, headers=admin_headers)
    assert r.status_code in (200, 404)
