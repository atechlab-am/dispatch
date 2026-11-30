"""A recurring schedule that keeps failing is paused (and the admins told) instead of retrying forever."""
from datetime import datetime, timezone

import pytest

from app import database
from app import tasks
from app.models.models import Notification, RecurringInvoice, RecurringTicket
from tests.test_recurring import RECURRING_BASE
from tests.test_recurring_invoices import RECURRING_INVOICE_BASE


def _force_due(model, rid):
    db = database.SessionLocal()
    try:
        db.query(model).filter(model.id == rid).update({"next_run": datetime(2020, 1, 1)})
        db.commit()
    finally:
        db.close()


def _row(model, rid):
    db = database.SessionLocal()
    try:
        r = db.query(model).filter(model.id == rid).first()
        db.expunge(r)
        return r
    finally:
        db.close()


def _paused_notes(name):
    db = database.SessionLocal()
    try:
        return [n.message for n in db.query(Notification).filter(Notification.kind == "recurring_paused").all()
                if name in n.message]
    finally:
        db.close()


KINDS = {
    "invoice": dict(model=RecurringInvoice, url="/api/recurring-invoices", base=RECURRING_INVOICE_BASE,
                    fire="_fire_recurring_invoice", run="_fire_due_recurring_invoices"),
    "ticket": dict(model=RecurringTicket, url="/api/recurring", base=RECURRING_BASE,
                   fire="_fire_recurring_ticket", run="_fire_due_recurring"),
}


@pytest.fixture(params=list(KINDS))
def kind(request, client, admin_headers):
    k = KINDS[request.param]
    name = f"Poison {request.param} {id(request)}"
    rid = client.post(k["url"], headers=admin_headers, json={**k["base"], "name": name}).json()["id"]
    _force_due(k["model"], rid)
    return {**k, "rid": rid, "name": name, "label": request.param}


def _boom(*_a, **_k):
    raise RuntimeError("client record is gone")


def test_failures_are_counted_and_the_error_is_kept(monkeypatch, kind):
    monkeypatch.setattr(tasks, kind["fire"], _boom)
    getattr(tasks, kind["run"])()
    getattr(tasks, kind["run"])()
    r = _row(kind["model"], kind["rid"])
    assert r.consecutive_failures == 2 and r.active is True
    assert "RuntimeError: client record is gone" in r.last_error


def test_the_schedule_is_paused_after_max_failures_and_admins_are_told(monkeypatch, kind):
    monkeypatch.setattr(tasks, kind["fire"], _boom)
    for _ in range(tasks.MAX_RECURRING_FAILURES):
        getattr(tasks, kind["run"])()
    r = _row(kind["model"], kind["rid"])
    assert r.active is False and r.consecutive_failures == tasks.MAX_RECURRING_FAILURES
    notes = _paused_notes(kind["name"])
    assert notes and "paused after 5 failed runs" in notes[0] and "client record is gone" in notes[0]


def test_a_paused_schedule_is_no_longer_run(monkeypatch, kind):
    calls = []
    monkeypatch.setattr(tasks, kind["fire"], lambda *a, **k: (calls.append(1), _boom())[1])
    for _ in range(tasks.MAX_RECURRING_FAILURES + 3):
        getattr(tasks, kind["run"])()
    assert len(calls) == tasks.MAX_RECURRING_FAILURES


def test_a_success_resets_the_counter(monkeypatch, kind):
    real = getattr(tasks, kind["fire"])
    monkeypatch.setattr(tasks, kind["fire"], _boom)
    for _ in range(3):
        getattr(tasks, kind["run"])()
    assert _row(kind["model"], kind["rid"]).consecutive_failures == 3
    monkeypatch.setattr(tasks, kind["fire"], real)
    getattr(tasks, kind["run"])()
    r = _row(kind["model"], kind["rid"])
    assert r.consecutive_failures == 0 and r.last_error is None and r.active is True


def test_editing_a_paused_schedule_resets_it(client, admin_headers, monkeypatch, kind):
    monkeypatch.setattr(tasks, kind["fire"], _boom)
    for _ in range(tasks.MAX_RECURRING_FAILURES):
        getattr(tasks, kind["run"])()
    assert _row(kind["model"], kind["rid"]).active is False
    r = client.put(f"{kind['url']}/{kind['rid']}", headers=admin_headers,
                   json={**kind["base"], "name": kind["name"], "active": True})
    assert r.status_code == 200, r.text
    assert r.json()["consecutive_failures"] == 0 and r.json()["last_error"] is None and r.json()["active"] is True


def test_the_failure_state_is_exposed_by_the_api(client, admin_headers, monkeypatch, kind):
    monkeypatch.setattr(tasks, kind["fire"], _boom)
    getattr(tasks, kind["run"])()
    got = client.get(f"{kind['url']}/{kind['rid']}", headers=admin_headers).json()
    assert got["consecutive_failures"] == 1 and "client record is gone" in got["last_error"]
