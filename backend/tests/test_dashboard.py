"""Tests for the dashboard endpoint."""

from datetime import datetime, timedelta, timezone

import app.database as _db_module
from app.models.models import Ticket


def _make_ticket(**overrides):
    """Insert a ticket directly via the DB session, bypassing the API, so
    sla_resolution_due/sla_paused_at can be set to arbitrary values that the
    normal create/update endpoints wouldn't let a test set directly."""
    db = _db_module.SessionLocal()
    try:
        n = db.query(Ticket).count()
        ticket = Ticket(
            id=f"TKT-TEST-{n:05d}",
            title="Dashboard SLA test ticket",
            **{"status": "Open", **overrides},
        )
        db.add(ticket)
        db.commit()
        db.refresh(ticket)
        return ticket.id
    finally:
        db.close()


def test_dashboard_returns_expected_shape(client, admin_headers):
    r = client.get("/api/dashboard", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert "stats" in data
    assert "my_active" in data
    assert "sla_urgent" in data
    assert "recent_open" in data


def test_dashboard_stats_labels(client, admin_headers):
    r = client.get("/api/dashboard", headers=admin_headers)
    labels = {s["label"] for s in r.json()["stats"]}
    assert "Total Tickets" in labels
    assert "Active" in labels
    assert "Resolved / Closed" in labels
    assert "Urgent" in labels
    assert "SLA Breached" in labels
    assert "SLA Warning (< 2h)" in labels


def test_dashboard_stats_values_are_non_negative(client, admin_headers):
    r = client.get("/api/dashboard", headers=admin_headers)
    for s in r.json()["stats"]:
        assert s["value"] >= 0


def test_dashboard_my_active_only_assigned_to_me(client, admin_headers):
    """my_active = active tickets *assigned to* the logged-in user, not ones they created."""
    me = client.get("/api/auth/me", headers=admin_headers).json()
    assigned_id = _make_ticket(status="Open", assigned_to=me["id"], created_by=None)
    created_only_id = _make_ticket(status="Open", assigned_to=None, created_by=me["id"])

    data = client.get("/api/dashboard", headers=admin_headers).json()
    mine = {t["id"] for t in data["my_active"]}
    assert assigned_id in mine
    assert created_only_id not in mine
    assert all(t["assigned_to"] == me["id"] for t in data["my_active"])
    # and the created-but-unassigned one falls into "recent open" instead
    assert created_only_id in {t["id"] for t in data["recent_open"]}
    assert assigned_id not in {t["id"] for t in data["recent_open"]}


def test_dashboard_requires_auth(client):
    r = client.get("/api/dashboard")
    assert r.status_code in (401, 403)


def test_dashboard_total_tickets_matches_list(client, admin_headers):
    dash = client.get("/api/dashboard", headers=admin_headers).json()
    total_stat = next(s for s in dash["stats"] if s["label"] == "Total Tickets")
    list_total = client.get("/api/tickets", headers=admin_headers).json()["total"]
    assert total_stat["value"] == list_total


def test_dashboard_sla_breach_excludes_paused_tickets(client, admin_headers):
    """A ticket on hold (Awaiting Client, sla_paused_at set) has its SLA clock
    stopped and must not count as breached even if sla_resolution_due is in
    the past — regression test for the dashboard not honoring sla_paused_at."""
    now = datetime.now(timezone.utc)
    past_due = now - timedelta(hours=3)

    breached_id = _make_ticket(
        status="Open",
        sla_resolution_due=past_due,
        sla_paused_at=None,
    )
    paused_id = _make_ticket(
        status="Awaiting Client",
        sla_resolution_due=past_due,
        sla_paused_at=now - timedelta(hours=1),
    )

    dash = client.get("/api/dashboard", headers=admin_headers).json()
    urgent_ids = {t["id"] for t in dash["sla_urgent"]}

    assert breached_id in urgent_ids
    assert paused_id not in urgent_ids


def test_dashboard_includes_lead_stats(client, admin_headers):
    client.post("/api/leads", json={"business_name": "Dashboard Lead Co"}, headers=admin_headers)
    r = client.get("/api/dashboard", headers=admin_headers)
    data = r.json()
    assert "lead_stats" in data
    assert "lead_pipeline" in data
    assert "leads_follow_up" in data

    labels = {s["label"] for s in data["lead_stats"]}
    assert labels == {"Total Leads", "Active Leads", "Won", "Lost"}
    total_stat = next(s for s in data["lead_stats"] if s["label"] == "Total Leads")
    list_total = len(client.get("/api/leads", headers=admin_headers).json())
    assert total_stat["value"] == list_total


def test_dashboard_lead_pipeline_counts_by_stage(client, admin_headers):
    lead = client.post("/api/leads", json={"business_name": "Pipeline Lead Co"}, headers=admin_headers).json()
    client.post(f"/api/leads/{lead['id']}/stage", json={"stage": "qualified"}, headers=admin_headers)

    r = client.get("/api/dashboard", headers=admin_headers)
    pipeline = {p["stage"]: p["count"] for p in r.json()["lead_pipeline"]}
    assert set(pipeline.keys()) == {"new", "contacted", "qualified", "proposal", "won", "lost"}
    assert pipeline["qualified"] >= 1


def test_dashboard_leads_follow_up_only_includes_scheduled(client, admin_headers):
    scheduled = client.post("/api/leads", json={
        "business_name": "Follow-up Needed Co", "follow_up_date": "2026-01-01", "follow_up_scheduled": True,
    }, headers=admin_headers).json()
    client.post("/api/leads", json={"business_name": "No Follow-up Co"}, headers=admin_headers)

    r = client.get("/api/dashboard", headers=admin_headers)
    ids = {l["id"] for l in r.json()["leads_follow_up"]}
    assert scheduled["id"] in ids
    assert all(l["follow_up_scheduled"] for l in r.json()["leads_follow_up"])


def test_dashboard_leads_follow_up_overdue_sorted_first(client, admin_headers):
    client.post("/api/leads", json={
        "business_name": "Future Follow-up Co", "follow_up_date": "2099-01-01", "follow_up_scheduled": True,
    }, headers=admin_headers)
    overdue = client.post("/api/leads", json={
        "business_name": "Overdue Follow-up Co", "follow_up_date": "2020-01-01", "follow_up_scheduled": True,
    }, headers=admin_headers).json()

    r = client.get("/api/dashboard", headers=admin_headers)
    follow_up = r.json()["leads_follow_up"]
    assert follow_up[0]["id"] == overdue["id"]


def test_dashboard_lead_stats_empty_when_feature_disabled(client, admin_headers, monkeypatch):
    from app import config as app_config
    monkeypatch.setattr(app_config, "FEATURE_LEADS", False)
    r = client.get("/api/dashboard", headers=admin_headers)
    data = r.json()
    assert data["lead_stats"] == []
    assert data["lead_pipeline"] == []
    assert data["leads_follow_up"] == []


def test_dashboard_status_counts_cover_all_tickets(client, admin_headers):
    """status_counts is computed over every ticket (incl. Resolved/Closed/On Hold),
    not just the capped active lists the page renders."""
    _make_ticket(status="Closed")
    _make_ticket(status="On Hold")
    data = client.get("/api/dashboard", headers=admin_headers).json()
    counts = data["status_counts"]
    assert set(counts) == {"Open", "In Progress", "Awaiting Client", "On Hold", "Resolved", "Closed"}
    assert counts["Closed"] >= 1 and counts["On Hold"] >= 1
    total_stat = next(s for s in data["stats"] if s["label"] == "Total Tickets")
    assert sum(counts.values()) == total_stat["value"]


def test_dashboard_priority_counts_active_only(client, admin_headers):
    _make_ticket(status="Open", priority="Urgent")
    _make_ticket(status="Closed", priority="Urgent")
    data = client.get("/api/dashboard", headers=admin_headers).json()
    pc = data["priority_counts"]
    assert set(pc) == {"Urgent", "High", "Medium", "Low"}
    urgent_stat = next(s for s in data["stats"] if s["label"] == "Urgent")
    assert pc["Urgent"] == urgent_stat["value"]


def test_dashboard_sla_ids_match_stat_cards_and_skip_paused(client, admin_headers):
    now = datetime.now(timezone.utc)
    breached_id = _make_ticket(status="Open", sla_resolution_due=now - timedelta(hours=3), sla_paused_at=None)
    warning_id = _make_ticket(status="Open", sla_resolution_due=now + timedelta(minutes=30), sla_paused_at=None)
    paused_id = _make_ticket(status="Awaiting Client", sla_resolution_due=now - timedelta(hours=3), sla_paused_at=now)

    data = client.get("/api/dashboard", headers=admin_headers).json()
    assert breached_id in data["sla_breached_ids"]
    assert warning_id in data["sla_warning_ids"]
    assert paused_id not in data["sla_breached_ids"]
    breached_stat = next(s for s in data["stats"] if s["label"] == "SLA Breached")
    warning_stat = next(s for s in data["stats"] if s["label"].startswith("SLA Warning"))
    assert len(data["sla_breached_ids"]) == breached_stat["value"]
    assert len(data["sla_warning_ids"]) == warning_stat["value"]
