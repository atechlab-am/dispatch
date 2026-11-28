"""Background jobs take a cluster-wide advisory lock so several gunicorn workers don't all run them;
the scheduled backup is driven by the BackupRun history instead of a per-process timer."""
import asyncio
import threading
from datetime import datetime, timedelta, timezone

import pytest

import app.database as _db_module
from app import joblock, tasks
from app.models.models import BackupRun


# ─── joblock ─────────────────────────────────────────────────────────────────

class _Result:
    def __init__(self, value):
        self._value = value

    def scalar(self):
        return self._value


class _FakePgConn:
    def __init__(self, lock_free=True):
        self.lock_free, self.sql, self.closed = lock_free, [], False

    def execution_options(self, **_):
        return self

    def execute(self, stmt, params=None):
        text = str(stmt)
        self.sql.append(text)
        return _Result(self.lock_free if "pg_try_advisory_lock" in text else None)

    def close(self):
        self.closed = True


class _FakePgEngine:
    class dialect:
        name = "postgresql"

    def __init__(self, conn):
        self._conn = conn

    def connect(self):
        return self._conn


def _use_fake_pg(monkeypatch, lock_free=True):
    conn = _FakePgConn(lock_free)
    monkeypatch.setattr(_db_module, "engine", _FakePgEngine(conn))
    return conn


def test_sqlite_has_a_single_process_so_jobs_always_run():
    ran = []
    assert joblock.run_locked("anything", lambda: ran.append(1)) is True
    assert ran == [1]


def test_job_runs_and_unlocks_when_the_lock_is_free(monkeypatch):
    conn = _use_fake_pg(monkeypatch, lock_free=True)
    ran = []
    assert joblock.run_locked("recurring_tickets", lambda: ran.append(1)) is True
    assert ran == [1]
    assert "pg_try_advisory_lock" in conn.sql[0] and "pg_advisory_unlock" in conn.sql[-1]
    assert conn.closed


def test_job_is_skipped_when_another_worker_holds_the_lock(monkeypatch):
    conn = _use_fake_pg(monkeypatch, lock_free=False)
    ran = []
    assert joblock.run_locked("recurring_tickets", lambda: ran.append(1)) is False
    assert ran == []
    assert not any("pg_advisory_unlock" in s for s in conn.sql)   # never took it, so never releases it
    assert conn.closed


def test_lock_is_released_even_if_the_job_raises(monkeypatch):
    conn = _use_fake_pg(monkeypatch, lock_free=True)

    def boom():
        raise RuntimeError("job failed")

    with pytest.raises(RuntimeError):
        joblock.run_locked("recurring_tickets", boom)
    assert "pg_advisory_unlock" in conn.sql[-1] and conn.closed


def test_each_job_has_its_own_stable_lock_key():
    keys = {n: joblock._key(n) for n in ("recurring_tickets", "recurring_invoices", "sla_escalation", "scheduled_backup")}
    assert len(set(keys.values())) == 4
    assert all(0 <= k < 2**63 for k in keys.values())
    assert joblock._key("recurring_tickets") == keys["recurring_tickets"]


def test_jobs_run_off_the_event_loop_thread():
    seen = {}

    def job():
        seen["thread"] = threading.current_thread()

    asyncio.run(tasks._run_job("any", job))
    assert seen["thread"] is not threading.main_thread()


# ─── Scheduled backups: "due" comes from BackupRun history ────────────────────

@pytest.fixture()
def db(client):
    session = _db_module.SessionLocal()
    session.query(BackupRun).delete()
    session.commit()
    yield session
    session.query(BackupRun).delete()
    session.commit()
    session.close()


def _run(db, hours_ago, status):
    db.add(BackupRun(status=status, triggered_by="schedule",
                     started_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago)))
    db.commit()


NOW = lambda: datetime.now(timezone.utc)   # noqa: E731


def test_backup_is_due_when_there_has_never_been_one(db):
    assert tasks._backup_due(db, NOW()) is True


def test_not_due_right_after_a_successful_backup(db):
    _run(db, hours_ago=1, status="success")
    assert tasks._backup_due(db, NOW()) is False


def test_due_once_the_interval_has_passed(db, monkeypatch):
    monkeypatch.setattr("app.config.BACKUP_INTERVAL_HOURS", 24)
    _run(db, hours_ago=25, status="success")
    assert tasks._backup_due(db, NOW()) is True


def test_a_manual_backup_counts_toward_the_interval(db):
    db.add(BackupRun(status="success", triggered_by="manual", started_at=NOW() - timedelta(hours=2)))
    db.commit()
    assert tasks._backup_due(db, NOW()) is False


def test_a_recent_failure_is_not_retried_immediately(db, monkeypatch):
    monkeypatch.setattr("app.config.BACKUP_INTERVAL_HOURS", 24)
    _run(db, hours_ago=25, status="success")
    db.add(BackupRun(status="failed", triggered_by="schedule", started_at=NOW() - timedelta(minutes=5)))
    db.commit()
    assert tasks._backup_due(db, NOW()) is False


def test_a_failure_is_retried_after_the_retry_delay(db, monkeypatch):
    monkeypatch.setattr("app.config.BACKUP_INTERVAL_HOURS", 24)
    _run(db, hours_ago=25, status="success")
    db.add(BackupRun(status="failed", triggered_by="schedule", started_at=NOW() - timedelta(minutes=31)))
    db.commit()
    assert tasks._backup_due(db, NOW()) is True


def test_scheduled_backup_does_nothing_when_not_due(db, monkeypatch):
    called = []
    monkeypatch.setattr("app.backup.run_backup", lambda: called.append(1))
    _run(db, hours_ago=1, status="success")
    tasks._run_scheduled_backup()
    assert called == []
    assert db.query(BackupRun).count() == 1


def test_scheduled_backup_records_a_run_when_due(db, monkeypatch):
    from app.backup import BackupResult
    monkeypatch.setattr("app.backup.run_backup",
                        lambda: BackupResult(success=True, filename="dispatch-backup-20260101-000000.tar.gz", size_bytes=10))
    tasks._run_scheduled_backup()
    db.expire_all()
    run = db.query(BackupRun).one()
    assert run.status == "success" and run.triggered_by == "schedule"
