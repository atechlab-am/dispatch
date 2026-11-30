"""Failure isolation for the background jobs, and manual-backup / restore robustness."""
import os
import signal
from datetime import datetime, timedelta, timezone

import pytest

import app.database as _db_module
from app import tasks
from app.models.models import BackupRun, RecurringInvoice, RecurringTicket, Ticket

sqlite_only = pytest.mark.skipif(bool(os.environ.get("TEST_POSTGRES_URL")),
                                 reason="asserts SQLite semantics; on PostgreSQL the advisory lock decides what is orphaned")

LONG_AGO = datetime(2020, 1, 1, tzinfo=timezone.utc)


# ─── One bad recurring row must not stop the others ───────────────────────────

def _due_ticket_schedule(client, admin_headers, name):
    rid = client.post("/api/recurring", headers=admin_headers, json={
        "name": name, "interval": "monthly", "ticket_type": "Incident", "client_type": "business",
        "priority": "Low", "title": name, "description": "", "active": True}).json()["id"]
    db = _db_module.SessionLocal()
    try:
        db.query(RecurringTicket).filter(RecurringTicket.id == rid).update({"next_run": LONG_AGO})
        db.commit()
    finally:
        db.close()
    return rid


def test_a_failing_recurring_ticket_does_not_block_the_rest(client, admin_headers, monkeypatch):
    bad = _due_ticket_schedule(client, admin_headers, "isolation bad")
    good = _due_ticket_schedule(client, admin_headers, "isolation good")

    real = tasks._fire_recurring_ticket

    def flaky(db, r, now):
        if r.id == bad:
            raise RuntimeError("corrupt template")
        return real(db, r, now)

    monkeypatch.setattr(tasks, "_fire_recurring_ticket", flaky)
    tasks._fire_due_recurring()

    db = _db_module.SessionLocal()
    try:
        good_row = db.query(RecurringTicket).filter(RecurringTicket.id == good).first()
        bad_row = db.query(RecurringTicket).filter(RecurringTicket.id == bad).first()
        assert good_row.last_ticket_id is not None                        # the good one still fired
        assert db.get(Ticket, good_row.last_ticket_id) is not None
        assert bad_row.last_ticket_id is None                             # the bad one did not
        assert bad_row.next_run.replace(tzinfo=timezone.utc) == LONG_AGO  # …and stays due to retry
    finally:
        db.close()


def test_a_failed_recurring_ticket_leaves_no_half_written_ticket_or_burned_number(client, admin_headers, monkeypatch):
    rid = _due_ticket_schedule(client, admin_headers, "isolation rollback")
    real_audit = __import__("app.audit", fromlist=["write_audit"]).write_audit

    def boom(*a, **k):
        raise RuntimeError("audit write failed")

    monkeypatch.setattr("app.audit.write_audit", boom)
    db = _db_module.SessionLocal()
    before = db.query(Ticket).count()
    db.close()
    tasks._fire_due_recurring()
    monkeypatch.setattr("app.audit.write_audit", real_audit)

    db = _db_module.SessionLocal()
    try:
        assert db.query(Ticket).count() == before                         # the flushed ticket was rolled back
        assert db.query(RecurringTicket).filter(RecurringTicket.id == rid).first().last_ticket_id is None
    finally:
        db.close()


def test_a_failing_recurring_invoice_does_not_block_the_rest(client, admin_headers, monkeypatch):
    def schedule(name):
        rid = client.post("/api/recurring-invoices", headers=admin_headers, json={
            "name": name, "interval": "monthly", "client_name": "Acme", "client_email": "", "client_address": "",
            "tax_rate": 0, "notes": "", "auto_send": False,
            "lines": [{"description": "Retainer {month}", "qty": 1, "unit_price": 10}]}).json()["id"]
        db = _db_module.SessionLocal()
        try:
            db.query(RecurringInvoice).filter(RecurringInvoice.id == rid).update({"next_run": LONG_AGO})
            db.commit()
        finally:
            db.close()
        return rid

    bad, good = schedule("inv isolation bad"), schedule("inv isolation good")
    real = tasks._fire_recurring_invoice

    def flaky(db, r, now):
        if r.id == bad:
            raise RuntimeError("corrupt template")
        return real(db, r, now)

    monkeypatch.setattr(tasks, "_fire_recurring_invoice", flaky)
    tasks._fire_due_recurring_invoices()

    db = _db_module.SessionLocal()
    try:
        assert db.query(RecurringInvoice).filter(RecurringInvoice.id == good).first().last_invoice_id is not None
        assert db.query(RecurringInvoice).filter(RecurringInvoice.id == bad).first().last_invoice_id is None
    finally:
        db.close()


def test_sla_escalation_failure_on_one_ticket_does_not_block_others(client, admin_headers, monkeypatch):
    past = datetime.now(timezone.utc) - timedelta(hours=2)
    db = _db_module.SessionLocal()
    ids = []
    try:
        for n in range(2):
            t = Ticket(id=f"TKT-SLA-ISO-{n}", title=f"sla iso {n}", status="Open", sla_resolution_due=past)
            db.add(t)
            ids.append(t.id)
        db.commit()
    finally:
        db.close()

    import app.notifications as notifications
    real = notifications.create_notification

    def flaky(db, **kw):
        if kw.get("ticket_id") == ids[0]:
            raise RuntimeError("notify failed")
        return real(db, **kw)

    monkeypatch.setattr(notifications, "create_notification", flaky)
    tasks._check_sla_breaches()

    db = _db_module.SessionLocal()
    try:
        assert db.get(Ticket, ids[0]).sla_breach_notified_at is None      # will retry next run
        assert db.get(Ticket, ids[1]).sla_breach_notified_at is not None  # not held up by the failure
    finally:
        db.close()


# ─── Manual backups always record an outcome ──────────────────────────────────

@pytest.fixture()
def db(client):
    session = _db_module.SessionLocal()
    session.query(BackupRun).delete()
    session.commit()
    yield session
    session.query(BackupRun).delete()
    session.commit()
    session.close()


def _running_run(db, age=timedelta(0), triggered_by="manual"):
    run = BackupRun(status="running", triggered_by=triggered_by, started_at=datetime.now(timezone.utc) - age)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run.id


def test_a_crashing_manual_backup_is_marked_failed_not_left_running(db, monkeypatch):
    from app.routers import backups

    def explode():
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(backups.backup_module, "run_backup", explode)
    run_id = _running_run(db)
    backups._run_manual_backup_in_background(run_id)
    db.expire_all()
    run = db.get(BackupRun, run_id)
    assert run.status == "failed" and "disk on fire" in run.error and run.finished_at is not None


def test_manual_backup_refuses_to_run_while_another_backup_holds_the_lock(db, monkeypatch):
    from contextlib import contextmanager
    from app.routers import backups

    @contextmanager
    def held_elsewhere(name):
        assert name == "backup"      # same lock the scheduled backup uses
        yield False

    called = []
    monkeypatch.setattr(backups, "job_lock", held_elsewhere)
    monkeypatch.setattr(backups.backup_module, "run_backup", lambda: called.append(1))
    run_id = _running_run(db)
    backups._run_manual_backup_in_background(run_id)
    db.expire_all()
    assert called == []
    assert db.get(BackupRun, run_id).status == "failed"
    assert "already running" in db.get(BackupRun, run_id).error


@sqlite_only
def test_triggering_a_backup_while_one_is_running_is_a_409(client, admin_headers, db, monkeypatch):
    started = []
    monkeypatch.setattr("app.routers.backups.threading.Thread", lambda **kw: started.append(kw) or type("T", (), {"start": lambda self: None})())
    _running_run(db)
    r = client.post("/api/backups/run", headers=admin_headers)
    assert r.status_code == 409
    assert started == []


def test_triggering_a_backup_clears_a_stale_orphan_first(client, admin_headers, db, monkeypatch):
    monkeypatch.setattr("app.routers.backups.threading.Thread", lambda **kw: type("T", (), {"start": lambda self: None})())
    orphan = _running_run(db, age=timedelta(hours=tasks.STALE_BACKUP_HOURS + 1))
    r = client.post("/api/backups/run", headers=admin_headers)
    assert r.status_code == 202
    db.expire_all()
    assert db.get(BackupRun, orphan).status == "failed"


# ─── Orphan sweep ─────────────────────────────────────────────────────────────

@sqlite_only
def test_sqlite_sweep_only_fails_old_running_rows(db):
    fresh = _running_run(db, age=timedelta(minutes=5))
    old = _running_run(db, age=timedelta(hours=tasks.STALE_BACKUP_HOURS + 1))
    assert tasks.fail_orphaned_backup_runs() == 1
    db.expire_all()
    assert db.get(BackupRun, fresh).status == "running"      # could be a live backup in this process
    assert db.get(BackupRun, old).status == "failed"
    assert "Interrupted" in db.get(BackupRun, old).error


def _fake_pg(monkeypatch, lock_free):
    from tests.test_job_lock import _FakePgConn, _FakePgEngine
    monkeypatch.setattr(_db_module, "engine", _FakePgEngine(_FakePgConn(lock_free)))


def test_postgres_sweep_fails_every_running_row_when_nobody_holds_the_lock(db, monkeypatch):
    _fake_pg(monkeypatch, lock_free=True)
    fresh = _running_run(db, age=timedelta(minutes=1))
    assert tasks.fail_orphaned_backup_runs() == 1            # lock free => no live backup => orphan
    db.expire_all()
    assert db.get(BackupRun, fresh).status == "failed"


def test_postgres_sweep_leaves_rows_alone_while_a_backup_holds_the_lock(db, monkeypatch):
    _fake_pg(monkeypatch, lock_free=False)
    live = _running_run(db, age=timedelta(minutes=1))
    assert tasks.fail_orphaned_backup_runs() == 0
    db.expire_all()
    assert db.get(BackupRun, live).status == "running"


# ─── Restore restarts the whole server ────────────────────────────────────────

def test_restore_terminates_the_gunicorn_master_so_every_worker_restarts(monkeypatch):
    from app.routers import backups
    killed, exited = [], []
    monkeypatch.setattr(backups, "_parent_is_gunicorn", lambda: True)
    monkeypatch.setattr(backups.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    monkeypatch.setattr(backups.os, "_exit", lambda code: exited.append(code))
    backups._restart_server()
    assert killed == [(os.getppid(), signal.SIGTERM)]
    assert exited == []


def test_restore_exits_just_this_process_when_not_under_gunicorn(monkeypatch):
    from app.routers import backups
    killed, exited = [], []
    monkeypatch.setattr(backups, "_parent_is_gunicorn", lambda: False)
    monkeypatch.setattr(backups.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    monkeypatch.setattr(backups.os, "_exit", lambda code: exited.append(code))
    backups._restart_server()
    assert killed == [] and exited == [0]
