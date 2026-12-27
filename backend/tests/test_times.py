"""Timestamps leave the API marked as UTC, and server-written text uses the office time zone."""
from datetime import datetime, timedelta, timezone

import pytest

from app import config
from app.database import SessionLocal
from app.models.models import Ticket
from app.timeutil import office_time, office_today

BODY = {"ticket_type": "Incident", "status": "Open", "priority": "High", "client_type": "business",
        "client_name": "Time Co", "title": "Clock", "service_lines": [], "hour_logs": [], "materials_used": []}


@pytest.fixture
def ticket(client, admin_headers):
    r = client.post("/api/tickets", json=BODY, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()


def _save(client, headers, ticket_id, **changes):
    r = client.put(f"/api/tickets/{ticket_id}", json={**BODY, **changes}, headers=headers)
    assert r.status_code == 200, r.text


def _row(ticket_id):
    with SessionLocal() as db:
        return db.get(Ticket, ticket_id)


def _set(ticket_id, **values):
    with SessionLocal() as db:
        db.query(Ticket).filter(Ticket.id == ticket_id).update(values)
        db.commit()


def test_ticket_times_end_in_z(client, admin_headers, ticket):
    t = client.get(f"/api/tickets/{ticket['id']}", headers=admin_headers).json()
    for field in ("created_at", "updated_at", "sla_response_due", "sla_resolution_due"):
        assert t[field].endswith("Z"), (field, t[field])
    assert abs(datetime.fromisoformat(t["created_at"]) - datetime.now(timezone.utc)) < timedelta(minutes=1)


def test_every_response_time_is_marked_as_utc(client, admin_headers):
    """A new output model with a plain `datetime` would bring the 5-hour shift back."""
    from pathlib import Path
    import re
    app = Path(config.__file__).parent
    bad = []
    for path in [app / "schemas.py", *sorted((app / "routers").glob("*.py"))]:
        cls = ""
        for line in path.read_text().splitlines():
            if m := re.match(r"class (\w+)\(", line):
                cls = m.group(1)
            elif line and not line[0].isspace():
                cls = ""
            if cls and not cls.endswith("In") and re.match(r"    \w+: (Optional\[)?datetime\b", line):
                bad.append(f"{path.name} {cls}: {line.strip()}")
    assert bad == []


def test_office_time(monkeypatch):
    monkeypatch.setattr(config, "APP_TIMEZONE", "America/Toronto")
    assert office_time(datetime(2026, 12, 28, 14, 0)) == "Dec 28, 09:00"
    assert office_time(datetime(2026, 7, 1, 13, 0, tzinfo=timezone.utc)) == "Jul 01, 09:00"
    monkeypatch.setattr(config, "APP_TIMEZONE", "Not/AZone")
    assert office_time(datetime(2026, 12, 28, 14, 0)) == "Dec 28, 14:00 UTC"


def test_resolved_at_follows_the_status(client, admin_headers, ticket):
    tid = ticket["id"]
    assert _row(tid).resolved_at is None
    _save(client, admin_headers, tid, status="Resolved")
    first = _row(tid).resolved_at
    assert first is not None
    _save(client, admin_headers, tid, status="Closed")
    assert _row(tid).resolved_at == first
    _save(client, admin_headers, tid, status="In Progress")
    assert _row(tid).resolved_at is None


def test_sla_report_ignores_later_changes(client, admin_headers, ticket):
    """Solved in time in 2031, invoiced or paid a month later: still in time, still in the first month."""
    tid, done = ticket["id"], datetime(2031, 3, 10, 12, 0)
    _save(client, admin_headers, tid, status="Resolved")
    _set(tid, resolved_at=done, sla_resolution_due=done + timedelta(hours=1), updated_at=done + timedelta(days=30))

    def high(date_from, date_to):
        rows = client.get(f"/api/reports/sla?date_from={date_from}&date_to={date_to}", headers=admin_headers).json()["rows"]
        return next(r for r in rows if r["priority"] == "High")

    march = high("2031-03-01", "2031-03-31")
    assert (march["total"], march["within_sla"], march["breached"]) == (1, 1, 0)
    assert high("2031-04-01", "2031-04-30")["total"] == 0


def test_reports_use_the_office_day(client, admin_headers, ticket, monkeypatch):
    """Solved March 31 at 9 pm in Quebec: that is April 1 in UTC, but it belongs to March."""
    monkeypatch.setattr(config, "APP_TIMEZONE", "America/Toronto")
    tid = ticket["id"]
    _save(client, admin_headers, tid, status="Resolved")
    _set(tid, resolved_at=datetime(2032, 4, 1, 1, 0), updated_at=datetime(2032, 5, 1))

    def total(report, date_from, date_to):
        r = client.get(f"/api/reports/{report}?date_from={date_from}&date_to={date_to}", headers=admin_headers)
        return sum(row.get("total", row.get("tickets_resolved")) for row in r.json()["rows"])

    for report in ("sla", "technician"):
        assert total(report, "2032-03-31", "2032-03-31") == 1, report
        assert total(report, "2032-04-01", "2032-05-31") == 0, report


def test_office_today(monkeypatch):
    seen = {datetime.now(timezone(timedelta(hours=h))).date() for h in (14, -11)}
    days = set()
    for zone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):  # 25 hours apart: never the same day
        monkeypatch.setattr(config, "APP_TIMEZONE", zone)
        days.add(office_today())
    assert days == seen and len(days) == 2
