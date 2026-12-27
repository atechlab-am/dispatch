"""Fixes of the 2026-12-27 review, second part."""
import itertools
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import backup as backup_module, config
from app import database as _db_module
from app.models.models import (
    Client, ClientPortalUser, Invoice, Notification, RecurringInvoice, RecurringTicket, Ticket,
)
from app.timeutil import office_today
from .conftest import activate_portal

_n = itertools.count(1)
NOW = lambda: datetime.now(timezone.utc)  # noqa: E731


def db():
    return _db_module.SessionLocal()


def make_client(client, headers, **over):
    k = next(_n)
    r = client.post("/api/clients", json={"name": f"R2 {k}", "email": f"r2-{k}@example.com", "client_type": "business",
                                          "company": f"R2 Co {k}", **over}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def make_ticket(client, headers, **over):
    body = {"title": "Round two", "client_name": "R2", "priority": "High", "travel_fee": "travel_15", **over}
    r = client.post("/api/tickets", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def put_ticket(client, headers, ticket, **over):
    r = client.put(f"/api/tickets/{ticket['id']}", json={**ticket, **over}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def make_invoice(client, headers, **over):
    body = {"client_name": "R2", "status": "Sent", "lines": [{"description": "Work", "qty": 1, "unit_price": 100}], **over}
    r = client.post("/api/invoices", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def ticket_row(tid, **changes):
    with db() as s:
        if changes:
            s.query(Ticket).filter(Ticket.id == tid).update(changes)
            s.commit()
        t = s.get(Ticket, tid)
        s.expunge(t)
        return t


def ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def close_to(a, b, seconds=30):
    return abs((a - b).total_seconds()) < seconds


# ── invoices and tickets ──────────────────────────────────────────────────────

def test_ticket_is_free_again_when_only_a_void_invoice_still_links_it(client, admin_headers):
    t = make_ticket(client, admin_headers)
    a = make_invoice(client, admin_headers, lines=[])
    client.post(f"/api/invoices/{a['id']}/tickets", json={"ticket_ids": [t["id"]]}, headers=admin_headers)
    full = client.get(f"/api/invoices/{a['id']}", headers=admin_headers).json()
    assert client.put(f"/api/invoices/{a['id']}", json={**full, "status": "Void"}, headers=admin_headers).status_code == 200
    b = make_invoice(client, admin_headers, lines=[])
    r = client.post(f"/api/invoices/{b['id']}/tickets", json={"ticket_ids": [t["id"]]}, headers=admin_headers)
    assert r.status_code == 200, r.text
    assert client.delete(f"/api/invoices/{b['id']}", headers=admin_headers).status_code == 204
    assert ticket_row(t["id"]).billing_status == "unbilled"


def test_deleting_a_void_invoice_leaves_a_paid_ticket_paid(client, admin_headers):
    t = make_ticket(client, admin_headers)
    a = make_invoice(client, admin_headers, lines=[])
    client.post(f"/api/invoices/{a['id']}/tickets", json={"ticket_ids": [t["id"]]}, headers=admin_headers)
    full = client.get(f"/api/invoices/{a['id']}", headers=admin_headers).json()
    client.put(f"/api/invoices/{a['id']}", json={**full, "status": "Void"}, headers=admin_headers)
    client.post("/api/invoices/tickets/mark-paid", json={"ticket_ids": [t["id"]]}, headers=admin_headers)
    client.delete(f"/api/invoices/{a['id']}", headers=admin_headers)
    assert ticket_row(t["id"]).billing_status == "paid"


def test_ticket_an_invoice_was_made_from_cannot_be_released_while_its_lines_stay(client, admin_headers):
    t = make_ticket(client, admin_headers)
    inv = make_invoice(client, admin_headers, ticket_id=t["id"])
    r = client.delete(f"/api/invoices/{inv['id']}/tickets/{t['id']}", headers=admin_headers)
    assert r.status_code == 409 and "lines" in r.json()["detail"]
    assert ticket_row(t["id"]).billing_status == "invoiced"
    full = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()
    client.put(f"/api/invoices/{inv['id']}", json={**full, "lines": []}, headers=admin_headers)
    assert client.delete(f"/api/invoices/{inv['id']}/tickets/{t['id']}", headers=admin_headers).status_code == 200
    assert ticket_row(t["id"]).billing_status == "unbilled"


def test_saving_a_paid_invoice_does_not_close_a_reopened_ticket(client, admin_headers):
    t = make_ticket(client, admin_headers)
    inv = make_invoice(client, admin_headers, ticket_id=t["id"])
    client.post(f"/api/invoices/{inv['id']}/payments", json={"amount": 100, "method": "cash"}, headers=admin_headers)
    t = client.get(f"/api/tickets/{t['id']}", headers=admin_headers).json()
    assert t["status"] == "Closed"
    put_ticket(client, admin_headers, t, status="Open")
    full = client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()
    assert client.put(f"/api/invoices/{inv['id']}", json={**full, "notes": "thanks"}, headers=admin_headers).status_code == 200
    assert client.get(f"/api/tickets/{t['id']}", headers=admin_headers).json()["status"] == "Open"


def test_amounts_are_rounded_before_they_are_multiplied(client, admin_headers):
    inv = make_invoice(client, admin_headers, lines=[{"description": "x", "qty": 0.333, "unit_price": 100}])
    assert inv["lines"][0]["qty"] == 0.33 and inv["total"] == 33.0
    again = client.put(f"/api/invoices/{inv['id']}", json=inv, headers=admin_headers).json()
    assert again["total"] == 33.0


@pytest.mark.parametrize("line", [{"qty": 1e12}, {"unit_price": float("1e300")}, {"qty": 9e7, "unit_price": 9e7}])
def test_absurd_amounts_are_refused(client, admin_headers, line):
    r = client.post("/api/invoices", json={"lines": [{"description": "x", **line}]}, headers=admin_headers)
    assert r.status_code == 422


def test_drafts_are_not_money_owed(client, admin_headers):
    c = make_client(client, admin_headers)
    make_invoice(client, admin_headers, client_id=c["id"], client_name=c["name"], status="Draft")
    sent = make_invoice(client, admin_headers, client_id=c["id"], client_name=c["name"], issue_date="2026-01-05")
    paid_draft = make_invoice(client, admin_headers, client_id=c["id"], client_name=c["name"], status="Draft")
    client.post(f"/api/invoices/{paid_draft['id']}/payments", json={"amount": 40, "method": "cash"}, headers=admin_headers)

    st = client.get(f"/api/clients/{c['id']}/statement", headers=admin_headers).json()
    assert (st["total_billed"], st["total_paid"]) == (200, 40)   # money was received on the second draft, so it counts
    company = client.get("/api/clients/company-summary", params={"company": c["company"]}, headers=admin_headers).json()
    assert company["total_billed"] == 200
    rev = client.get("/api/reports/revenue", headers=admin_headers).json()
    assert next(x for x in rev["by_client"] if x["client_name"] == c["name"])["total_billed"] == 200
    aging = client.get("/api/reports/ar-aging?as_of=2026-04-20", headers=admin_headers).json()
    mine = {i["invoice_id"]: i for i in aging["invoices"] if i["client_name"] == c["name"]}
    assert set(mine) == {sent["id"], paid_draft["id"]}
    assert mine[sent["id"]]["bucket"] == "90+"   # no due date: counted from the issue date


def test_unknown_ids_are_refused_not_a_crash(client, admin_headers):
    base = {"title": "x", "client_name": "x"}
    assert client.post("/api/tickets", json={**base, "client_id": 999999}, headers=admin_headers).status_code == 422
    assert client.post("/api/tickets", json={**base, "assigned_to": 999999}, headers=admin_headers).status_code == 422
    assert client.post("/api/quotes", json={"client_id": 999999}, headers=admin_headers).status_code == 422
    rec = {"name": "x", "interval": "daily", "client_id": 999999}
    assert client.post("/api/recurring", json=rec, headers=admin_headers).status_code == 422
    assert client.post("/api/recurring-invoices", json=rec, headers=admin_headers).status_code == 422
    t = make_ticket(client, admin_headers, materials_used=[{"material_id": 999999, "name": "Gone", "unit_price": 5, "qty": 2}])
    assert t["materials_used"][0]["material_id"] is None and t["materials_used"][0]["name"] == "Gone"
    r = client.post("/api/appointments", json={"ticket_id": t["id"], "technician_id": 999999,
                    "start_at": "2026-12-28T14:00:00Z", "end_at": "2026-12-28T15:00:00Z"}, headers=admin_headers)
    assert r.status_code == 422


# ── SLA clock ─────────────────────────────────────────────────────────────────

def test_pause_then_resolve_then_reopen_runs_again(client, admin_headers):
    t = make_ticket(client, admin_headers, priority="Urgent")
    due = ts(t["sla_resolution_due"])
    t = put_ticket(client, admin_headers, t, status="Awaiting Client")
    ticket_row(t["id"], sla_paused_at=NOW() - timedelta(hours=3))
    t = put_ticket(client, admin_headers, t, status="Resolved")
    assert t["sla_paused_at"] is None and close_to(ts(t["sla_resolution_due"]), due + timedelta(hours=3))
    ticket_row(t["id"], resolved_at=NOW() - timedelta(hours=10))
    t = put_ticket(client, admin_headers, t, status="Open")
    assert t["sla_paused_at"] is None and close_to(ts(t["sla_resolution_due"]), due + timedelta(hours=13))


def test_new_priority_keeps_the_time_spent_waiting(client, admin_headers):
    t = make_ticket(client, admin_headers, priority="Urgent")
    t = put_ticket(client, admin_headers, t, status="On Hold")
    ticket_row(t["id"], sla_paused_at=NOW() - timedelta(days=3))
    t = put_ticket(client, admin_headers, t, status="In Progress")
    low = put_ticket(client, admin_headers, t, priority="Low")
    back = put_ticket(client, admin_headers, low, priority="Urgent")
    assert close_to(ts(back["sla_resolution_due"]), ts(t["created_at"]) + timedelta(days=3, hours=4))


def test_changing_priority_while_waiting_stays_paused(client, admin_headers):
    t = make_ticket(client, admin_headers, status="Awaiting Client")
    assert t["sla_paused_at"] is not None   # created as waiting: the clock never started
    t = put_ticket(client, admin_headers, t, priority="Urgent")
    assert t["sla_paused_at"] is not None


def test_changing_to_a_client_with_the_same_level_keeps_the_deadlines(client, admin_headers):
    a, b = make_client(client, admin_headers), make_client(client, admin_headers, sla_tier="gold")
    t = make_ticket(client, admin_headers, priority="Urgent")
    ticket_row(t["id"], sla_breach_notified_at=NOW())
    same = put_ticket(client, admin_headers, t, client_id=a["id"])
    assert same["sla_resolution_due"] == t["sla_resolution_due"] and ticket_row(t["id"]).sla_breach_notified_at
    gold = put_ticket(client, admin_headers, same, client_id=b["id"])
    assert close_to(ts(gold["sla_resolution_due"]), ts(t["created_at"]) + timedelta(hours=2))


def _warnings(tid):
    with db() as s:
        return [n.message for n in s.query(Notification).filter(Notification.ticket_id == tid, Notification.kind == "sla_breach")]


def test_late_answer_and_late_solution_each_warn_once(client, admin_headers, tech_headers):
    from app.tasks import _check_sla_breaches
    me = client.get("/api/auth/me", headers=tech_headers).json()["id"]
    t = make_ticket(client, admin_headers, priority="Urgent", assigned_to=me)
    ticket_row(t["id"], sla_response_due=NOW() - timedelta(minutes=5))
    _check_sla_breaches(), _check_sla_breaches()
    assert len(_warnings(t["id"])) == 1 and "no first answer" in _warnings(t["id"])[0]
    ticket_row(t["id"], sla_resolution_due=NOW() - timedelta(minutes=1))
    _check_sla_breaches(), _check_sla_breaches()
    assert len(_warnings(t["id"])) == 2


def test_an_answered_ticket_is_not_late_with_its_answer(client, admin_headers, tech_headers):
    from app.tasks import _check_sla_breaches
    me = client.get("/api/auth/me", headers=tech_headers).json()["id"]
    answered = make_ticket(client, admin_headers, priority="Urgent", assigned_to=me)
    client.post(f"/api/tickets/{answered['id']}/comments", json={"body": "note", "is_internal": True}, headers=admin_headers)
    assert ticket_row(answered["id"]).first_response_at is None   # the client did not see that
    client.post(f"/api/tickets/{answered['id']}/comments", json={"body": "On it"}, headers=admin_headers)
    picked_up = put_ticket(client, admin_headers, make_ticket(client, admin_headers, assigned_to=me), status="In Progress")
    for tid in (answered["id"], picked_up["id"]):
        assert ticket_row(tid).first_response_at
        ticket_row(tid, sla_response_due=NOW() - timedelta(minutes=5))
    _check_sla_breaches()
    assert not _warnings(answered["id"]) and not _warnings(picked_up["id"])


# ── schedules ─────────────────────────────────────────────────────────────────

def test_the_31st_stays_the_31st():
    from app.tasks import plan_next_run
    r = RecurringTicket(interval="monthly", next_run=datetime(2027, 1, 31, 15), anchor_day=31)
    seen = []
    for _ in range(4):
        plan_next_run(r, r.next_run.replace(tzinfo=timezone.utc) + timedelta(minutes=4))
        seen.append((r.next_run.month, r.next_run.day))
        assert r.next_run.minute == 0   # counted from the plan, not from when the job ran
        r.next_run = r.next_run.replace(tzinfo=None)
    assert seen == [(2, 28), (3, 31), (4, 30), (5, 31)]


def test_a_schedule_keeps_its_office_time_when_the_clocks_change():
    from app.tasks import plan_next_run
    r = RecurringTicket(interval="weekly", next_run=datetime(2027, 3, 8, 14))   # 09:00 EST
    plan_next_run(r, datetime(2027, 3, 8, 14, 3, tzinfo=timezone.utc))
    assert r.next_run == datetime(2027, 3, 15, 13, tzinfo=timezone.utc)         # 09:00 EDT


def test_missed_runs_are_not_made_up_one_by_one():
    from app.tasks import plan_next_run
    r = RecurringTicket(interval="daily", next_run=datetime(2027, 1, 1, 15))
    plan_next_run(r, datetime(2027, 1, 10, 16, tzinfo=timezone.utc))
    assert r.next_run == datetime(2027, 1, 11, 15, tzinfo=timezone.utc)


def test_editing_a_schedule_keeps_its_date(client, admin_headers):
    body = {"name": "Monthly", "interval": "monthly", "title": "Check"}
    r = client.post("/api/recurring", json=body, headers=admin_headers).json()
    with db() as s:
        s.query(RecurringTicket).filter(RecurringTicket.id == r["id"]).update({"next_run": datetime(2027, 1, 5, 15)})
        s.commit()
    url = f"/api/recurring/{r['id']}"
    assert client.put(url, json={**body, "title": "Check!"}, headers=admin_headers).json()["next_run"].startswith("2027-01-05")
    weekly = client.put(url, json={**body, "interval": "weekly"}, headers=admin_headers).json()["next_run"]
    assert close_to(ts(weekly), NOW() + timedelta(days=7), 3700)


def test_switching_a_paused_schedule_on_does_not_fire_an_old_run(client, admin_headers):
    body = {"name": "Paused", "interval": "daily", "title": "x", "active": False}
    r = client.post("/api/recurring", json=body, headers=admin_headers).json()
    with db() as s:
        s.query(RecurringTicket).filter(RecurringTicket.id == r["id"]).update({"next_run": datetime(2026, 1, 1, 15)})
        s.commit()
    on = client.put(f"/api/recurring/{r['id']}", json={**body, "active": True}, headers=admin_headers).json()
    assert ts(on["next_run"]) > NOW()


def test_scheduled_invoice_has_a_due_date_and_lines_that_add_up(client, admin_headers, monkeypatch):
    from app.tasks import _fire_due_recurring_invoices
    monkeypatch.setattr(config, "INVOICE_DUE_DAYS", 15)
    r = client.post("/api/recurring-invoices", json={"name": "Retainer", "interval": "monthly", "client_name": "R2",
                    "lines": [{"description": "Part", "qty": 0.25, "unit_price": 50.18}]}, headers=admin_headers).json()
    with db() as s:
        s.query(RecurringInvoice).filter(RecurringInvoice.id == r["id"]).update({"next_run": datetime(2026, 1, 1)})
        s.commit()
    _fire_due_recurring_invoices()
    iid = client.get(f"/api/recurring-invoices/{r['id']}", headers=admin_headers).json()["last_invoice_id"]
    inv = client.get(f"/api/invoices/{iid}", headers=admin_headers).json()
    assert inv["due_date"] == (office_today() + timedelta(days=15)).isoformat()
    assert inv["lines"][0]["amount"] == inv["subtotal"] == 12.55


def test_quote_conversion_sets_due_date_and_work_order_has_an_sla(client, admin_headers):
    q = client.post("/api/quotes", json={"client_name": "R2", "lines": [{"description": "x", "unit_price": 10}]}, headers=admin_headers).json()
    for s_ in ("Sent", "Approved"):
        q = client.patch(f"/api/quotes/{q['id']}/status", json={"status": s_}, headers=admin_headers).json()
    assert ticket_row(q["ticket_id"]).sla_resolution_due
    iid = client.post(f"/api/quotes/{q['id']}/convert", headers=admin_headers).json()["invoice_id"]
    inv = client.get(f"/api/invoices/{iid}", headers=admin_headers).json()
    assert inv["due_date"] == (office_today() + timedelta(days=30)).isoformat()


# ── inbound email ─────────────────────────────────────────────────────────────

@pytest.fixture()
def mail(client, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")

    def send(subject, sender, message_id=None, text="Hello"):
        return client.post("/api/inbound-email/s3cret", json={
            "FromFull": {"Email": sender, "Name": "Jane"}, "Subject": subject, "TextBody": text,
            "MessageID": message_id or f"r2-{next(_n)}"})
    return send


def _by_title(title):
    with db() as s:
        rows = s.query(Ticket).filter(Ticket.title == title).all()
        s.expunge_all()
        return rows


def test_email_ticket_belongs_to_the_client_and_uses_its_level(client, admin_headers, mail, monkeypatch):
    monkeypatch.setattr(config, "APP_TIMEZONE", "UTC")
    c = make_client(client, admin_headers, sla_tier="gold", client_type="residential")
    title = f"Printer {next(_n)}"
    assert mail(title, c["email"].upper(), "same-id").status_code == 200
    assert mail(title, c["email"], "same-id").status_code == 200   # delivered twice
    t, = _by_title(title)
    assert t.client_id == c["id"] and t.client_type.value == "residential"
    from app.sla import deadlines
    assert t.sla_resolution_due == deadlines("Medium", t.created_at, "gold")[1].replace(tzinfo=None)
    with db() as s:
        assert s.query(Notification).filter(Notification.ticket_id == t.id, Notification.kind == "email_ticket_created").count()


def test_email_shared_by_unrelated_clients_is_not_guessed(client, admin_headers, mail):
    for _ in range(2):
        make_client(client, admin_headers, email="shared@example.com")
    title = f"Whose {next(_n)}"
    mail(title, "shared@example.com")
    assert _by_title(title)[0].client_id is None


@pytest.mark.parametrize("before,sender,after", [
    ("Resolved", "owner@example.com", "Open"), ("Resolved", "stranger@example.com", "Resolved"),
    ("Closed", "owner@example.com", "Closed"),
])
def test_reply_reopens_a_resolved_ticket_and_admins_hear_of_it(client, admin_headers, mail, before, sender, after):
    t = make_ticket(client, admin_headers, client_email="owner@example.com")
    t = put_ticket(client, admin_headers, t, status=before)
    mail(f"Re: [{t['id']}] still broken", sender)
    assert ticket_row(t["id"]).status.value == after
    with db() as s:
        assert s.query(Notification).filter(Notification.ticket_id == t["id"], Notification.kind == "comment_added").count()


def test_email_is_asked_for_again_when_the_database_is_away(client, mail, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from app.routers import inbound_email

    def down(*a):
        raise OperationalError("x", {}, Exception("server closed the connection"))
    monkeypatch.setattr(inbound_email, "_handle_inbound_email", down)
    assert mail("x", "a@example.com").status_code == 503


# ── portal ────────────────────────────────────────────────────────────────────

def _portal_account(client, admin_headers, **over):
    c = make_client(client, admin_headers, **over)
    email = f"portal-{c['id']}@example.com"
    r = client.post("/api/portal/accounts", json={"client_id": c["id"], "email": email, "name": "P", "password": "first-pass-1"},
                    headers=admin_headers)
    assert r.status_code == 201
    return email


def _portal_login(client, email, password="first-pass-1"):
    from app.ratelimit import limiter
    limiter.reset()
    return client.post("/api/portal/auth/login", json={"email": email, "password": password})


def test_portal_is_closed_until_the_given_password_is_replaced(client, admin_headers):
    email = _portal_account(client, admin_headers, sla_tier="gold")
    tokens = _portal_login(client, email).json()
    h = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert client.get("/api/portal/tickets", headers=h).status_code == 403
    assert client.get("/api/portal/auth/me", headers=h).json()["must_change_password"] is True
    r = client.post("/api/portal/auth/change-password", json={"current_password": "first-pass-1", "new_password": "second-pass-2"}, headers=h)
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {_portal_login(client, email, 'second-pass-2').json()['access_token']}"}
    t = client.post("/api/portal/tickets", json={"title": "Down", "priority": "Urgent"}, headers=h).json()
    assert close_to(ts(t["sla_resolution_due"]), NOW() + timedelta(hours=2))   # gold: half of 4 hours


def test_portal_account_locks_after_repeated_wrong_passwords(client, admin_headers):
    email = _portal_account(client, admin_headers)
    for _ in range(10):
        assert _portal_login(client, email, "wrong").status_code == 401
    assert _portal_login(client, email).status_code == 401
    with db() as s:
        s.query(ClientPortalUser).filter(ClientPortalUser.email == email).update({"login_locked_until": NOW() - timedelta(minutes=1)})
        s.commit()
    assert _portal_login(client, email).status_code == 200


def test_signing_out_leaves_other_devices_alone(client, admin_headers):
    email = _portal_account(client, admin_headers)
    one, two = _portal_login(client, email).json(), _portal_login(client, email).json()
    h = {"Authorization": f"Bearer {one['access_token']}"}
    client.post("/api/portal/auth/logout", json={"refresh_token": one["refresh_token"]}, headers=h)
    assert client.post("/api/portal/auth/refresh", json={"refresh_token": one["refresh_token"]}).status_code == 401
    assert client.post("/api/portal/auth/refresh", json={"refresh_token": two["refresh_token"]}).status_code == 200


# ── staff accounts ────────────────────────────────────────────────────────────

def test_staff_sign_in_ignores_case_and_signs_out_one_device(client, admin_headers):
    r = client.post("/api/users", json={"email": "Mixed.Case@example.com", "name": "Mixed", "password": "long-enough-1"}, headers=admin_headers)
    uid = r.json()["id"]
    assert client.post("/api/users", json={"email": "mixed.case@example.com", "name": "Twin", "password": "long-enough-1"},
                       headers=admin_headers).status_code == 409

    def login():
        r = client.post("/api/auth/login", json={"email": "mixed.CASE@example.com", "password": "long-enough-1"})
        assert r.status_code == 200, r.text
        return r.json()
    one, two = login(), login()
    client.post("/api/auth/logout", json={"refresh_token": one["refresh_token"]}, headers={"Authorization": f"Bearer {one['access_token']}"})
    assert client.post("/api/auth/refresh", json={"refresh_token": one["refresh_token"]}).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": two["refresh_token"]}).status_code == 200
    short = {"email": "mixed.case@example.com", "name": "Mixed", "role": "technician", "active": True, "password": "x"}
    assert client.put(f"/api/users/{uid}", json=short, headers=admin_headers).status_code == 422
    assert client.put(f"/api/users/{uid}", json={**short, "password": ""}, headers=admin_headers).status_code == 200


def test_technicians_can_read_names_only(client, tech_headers):
    assert client.get("/api/users", headers=tech_headers).status_code == 403
    rows = client.get("/api/users/names", headers=tech_headers).json()
    assert rows and set(rows[0]) == {"id", "name", "active"}


# ── the rest ──────────────────────────────────────────────────────────────────

def test_long_title_does_not_break_notifications(client, admin_headers, tech_headers):
    me = client.get("/api/auth/me", headers=tech_headers).json()["id"]
    t = make_ticket(client, admin_headers, title="x" * 500, assigned_to=me)
    note = next(n for n in client.get("/api/notifications", headers=tech_headers).json() if n["ticket_id"] == t["id"])
    assert len(note["message"]) == 500


def test_technician_hears_about_a_moved_and_a_cancelled_visit(client, admin_headers, tech_headers):
    me = client.get("/api/auth/me", headers=tech_headers).json()["id"]
    t = make_ticket(client, admin_headers)
    body = {"ticket_id": t["id"], "technician_id": me, "start_at": "2027-01-04T14:00:00Z", "end_at": "2027-01-04T15:00:00Z"}
    a = client.post("/api/appointments", json=body, headers=admin_headers).json()

    def notes():
        return [n["message"] for n in client.get("/api/notifications", headers=tech_headers).json() if n["ticket_id"] == t["id"]]
    client.put(f"/api/appointments/{a['id']}", json={**body, "notes": "bring cable"}, headers=admin_headers)
    assert len(notes()) == 1
    client.put(f"/api/appointments/{a['id']}", json={**body, "start_at": "2027-01-04T16:00:00Z", "end_at": "2027-01-04T17:00:00Z"}, headers=admin_headers)
    assert any("moved from Jan 04, 09:00 to Jan 04, 11:00" in m for m in notes())
    client.delete(f"/api/appointments/{a['id']}", headers=admin_headers)
    assert any("cancelled" in m for m in notes())


def test_one_bad_row_does_not_sink_a_lead_import(client, admin_headers):
    k = next(_n)
    text = f"business_name,phone,value_estimate\nGood {k},1,5\nLong {k},{'9' * 60},5\nHuge {k},1,nan\n"
    r = client.post("/api/leads/import", files={"file": ("l.csv", text, "text/csv")}, headers=admin_headers)
    assert r.status_code in (200, 201), r.text
    assert r.json()["created"] == 1 and [e["row"] for e in r.json()["errors"]] == [3, 4]


def test_search_returns_a_readable_status(client, admin_headers):
    t = make_ticket(client, admin_headers, title=f"Findme {next(_n)}")
    hit = next(x for x in client.get("/api/search", params={"q": t["title"]}, headers=admin_headers).json()["tickets"] if x["id"] == t["id"])
    assert hit["status"] == "Open"


class _Nas:
    """Just enough of smbclient, on a local folder."""
    def __init__(self, root, fail=False):
        self.root, self.fail = root, fail

    def _p(self, path):
        return self.root / path.rsplit("\\", 1)[1]

    def install(self, mp):
        for name in ("open_file", "rename", "remove", "listdir", "makedirs", "register_session"):
            mp.setattr(backup_module.smbclient, name, getattr(self, name), raising=False)

    def open_file(self, path, mode):
        if self.fail:
            f = open(self._p(path), mode)
            f.write(b"half")
            f.close()
            raise OSError("connection lost")
        return open(self._p(path), mode)

    def rename(self, a, b): self._p(a).rename(self._p(b))
    def remove(self, path): self._p(path).unlink()
    def listdir(self, path): return [p.name for p in self.root.iterdir()]
    def makedirs(self, *a, **k): pass
    def register_session(self, *a, **k): pass


@pytest.mark.parametrize("fail", [False, True])
def test_backup_upload_is_all_or_nothing(monkeypatch, tmp_path, fail):
    nas, uploads = tmp_path / "nas", tmp_path / "uploads"
    nas.mkdir(), uploads.mkdir()
    (uploads / "a.txt").write_text("hello")
    old_partial = nas / "dispatch-backup-20200101-000000.tar.gz.partial"
    old_partial.write_text("x")
    monkeypatch.setattr(config, "BACKUP_NAS_HOST", "nas")
    monkeypatch.setattr(config, "BACKUP_NAS_SHARE", "b")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(uploads))
    _Nas(nas, fail).install(monkeypatch)
    seen = {}

    def dump(path):
        seen["dir"] = Path(path).parent
        Path(path).write_bytes(b"dump")
    monkeypatch.setattr(backup_module, "_dump_database", dump)
    result = backup_module.run_backup()
    assert seen["dir"].parent == uploads and [p.name for p in uploads.iterdir()] == ["a.txt"]   # not in /tmp, and tidied up
    names = {p.name for p in nas.iterdir()} - {old_partial.name}
    if fail:
        assert not result.success and names == set()
    else:
        assert result.success and names == {result.filename} and not old_partial.exists()
        import tarfile
        with tarfile.open(nas / result.filename) as tar:
            assert sorted(tar.getnames()) == ["db.dump", "manifest.json", "uploads", "uploads/a.txt"]


def test_renaming_a_company_moves_all_its_contacts(client, admin_headers):
    def add(name, company):
        return client.post("/api/clients", json={"name": name, "company": company}, headers=admin_headers).json()

    def companies():
        return {c["name"]: c["company"] for c in client.get("/api/clients", headers=admin_headers).json()}

    first, jane, other = add("Rename Co", "Rename Co"), add("Jane R", "Rename Co"), add("Other Co", "Other Co")
    base = {"name": "Renamed Inc", "company": "Renamed Inc", "rename_company": True}

    # Not onto an existing company: its portal users would see this company's data
    r = client.put(f"/api/clients/{first['id']}", json={**base, "company": "Other Co"}, headers=admin_headers)
    assert r.status_code == 409 and companies()["Jane R"] == "Rename Co"

    assert client.put(f"/api/clients/{first['id']}", json=base, headers=admin_headers).status_code == 200
    now = companies()
    assert now["Renamed Inc"] == now["Jane R"] == "Renamed Inc" and now["Other Co"] == "Other Co"

    # Without the flag only this person changes company
    client.put(f"/api/clients/{jane['id']}", json={"name": "Jane R", "company": "Other Co"}, headers=admin_headers)
    now = companies()
    assert now["Jane R"] == "Other Co" and now["Renamed Inc"] == "Renamed Inc"
