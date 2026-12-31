"""Behaviour that only exists on PostgreSQL: migrations, locks, concurrency, partial indexes.

Skipped unless TEST_POSTGRES_URL points at a server (the whole suite then runs against it too).
Migration tests use throwaway databases on that server, never the suite's own.
"""
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

PG_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not PG_URL, reason="needs TEST_POSTGRES_URL")

BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture()
def scratch_db():
    """An empty database on the test server; yields its URL and drops it afterwards."""
    name = f"scratch_{uuid.uuid4().hex[:10]}"
    admin = sa.create_engine(PG_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    url = make_url(PG_URL).set(database=name).render_as_string(hide_password=False)
    yield url
    with admin.connect() as c:
        c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def _alembic(url, *args):
    env = {**os.environ, "DATABASE_URL": url, "SECRET_KEY": "x"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env,
                          capture_output=True, text=True)


# ── migrations ────────────────────────────────────────────────────────────────

def test_migrations_upgrade_downgrade_upgrade(scratch_db):
    for args in (("upgrade", "head"), ("downgrade", "base"), ("upgrade", "head")):
        r = _alembic(scratch_db, *args)
        assert r.returncode == 0, f"alembic {' '.join(args)} failed:\n{r.stderr[-1500:]}"


def test_resolved_at_is_filled_from_the_ticket_history(scratch_db):
    """0057: first Resolved/Closed after the last reopening; later invoicing or payment doesn't count."""
    assert _alembic(scratch_db, "upgrade", "0056").returncode == 0
    engine = sa.create_engine(scratch_db)
    history = {
        "TKT-1": ("Closed", [("Resolved", "2026-03-02"), ("Closed", "2026-04-01")]),
        "TKT-2": ("Closed", [("Resolved", "2026-03-02"), ("Open", "2026-03-05"), ("Closed", "2026-03-09")]),
        "TKT-3": ("Resolved", []),                       # no history: updated_at
        "TKT-4": ("Open", [("Resolved", "2026-03-02"), ("Open", "2026-03-05")]),
    }
    with engine.begin() as c:
        c.execute(sa.text("SET session_replication_role = replica"))
        meta = sa.MetaData()
        meta.reflect(c, only=["tickets", "audit_logs"])
        fill = {"ticket_type": "Incident", "priority": "High", "client_type": "business",
                "travel_fee": "travel_none", "work_location": "on_site"}
        for tid, (status, events) in history.items():
            row = {"id": tid, "status": status, "created_at": "2026-03-01", "updated_at": "2026-06-01", **fill}
            for col in meta.tables["tickets"].columns:
                if col.name not in row and not col.nullable and col.server_default is None:
                    row[col.name] = True if isinstance(col.type, sa.Boolean) else ""
            c.execute(meta.tables["tickets"].insert().values(**row))
            for new, day in events:
                c.execute(meta.tables["audit_logs"].insert().values(
                    ticket_id=tid, action="status_changed", field="status", new_value=new, actor_label="x", created_at=day))
    assert _alembic(scratch_db, "upgrade", "0057").returncode == 0
    with engine.connect() as c:
        got = {i: str(r)[:10] for i, r in c.execute(sa.text("SELECT id, resolved_at FROM tickets"))}
    engine.dispose()
    assert got == {"TKT-1": "2026-03-02", "TKT-2": "2026-03-09", "TKT-3": "2026-06-01", "TKT-4": "None"}


def test_each_migration_downgrades_one_step(scratch_db):
    """Walk down from head one revision at a time, so a broken downgrade names its revision."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    revisions = [s.revision for s in ScriptDirectory.from_config(cfg).walk_revisions()]  # head first
    assert _alembic(scratch_db, "upgrade", "head").returncode == 0
    for rev in revisions:
        r = _alembic(scratch_db, "downgrade", "-1")
        assert r.returncode == 0, f"downgrading {rev} failed:\n{r.stderr[-1500:]}"


def test_models_and_migrations_agree_on_structure(scratch_db):
    """No table or column exists in only one of the models and the migrated schema. (Index and enum
    type cosmetics are ignored: those differences predate this check.)"""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.database import Base
    import app.models.models  # noqa: F401
    assert _alembic(scratch_db, "upgrade", "head").returncode == 0
    engine = sa.create_engine(scratch_db)
    with engine.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    engine.dispose()
    flat = [d for item in diff for d in (item if isinstance(item, list) else [item])]
    structural = [d for d in flat if d[0] in ("add_table", "remove_table", "add_column", "remove_column")]
    assert not structural, structural


def test_concurrent_migration_runs_do_not_collide(scratch_db):
    procs = [subprocess.Popen([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND,
                              env={**os.environ, "DATABASE_URL": scratch_db, "SECRET_KEY": "x"},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(3)]
    results = [(p.wait(), p.stderr.read()) for p in procs]
    assert all(code == 0 for code, _ in results), [err[-800:] for code, err in results if code]
    out = _alembic(scratch_db, "current")
    assert "(head)" in out.stdout + out.stderr


def test_0056_repairs_the_rounded_quebec_rate_and_keeps_amounts(scratch_db):
    assert _alembic(scratch_db, "upgrade", "0055").returncode == 0
    engine = sa.create_engine(scratch_db)
    with engine.begin() as c:
        c.execute(sa.text("INSERT INTO users (id, email, name, password_hash, role, active, created_at)"
                          " VALUES (1, 'a@test.com', 'A', 'x', 'admin', true, now())"))
        for id_, rate in (("QC", "0.14975"), ("ON", "0.13")):
            c.execute(sa.text(
                "INSERT INTO invoices (id, client_name, client_email, client_address, status, issue_date, due_date, notes,"
                " subtotal, tax_rate, tax_amount, total, created_at, updated_at, created_by)"
                " VALUES (:i, 'c', 'c@c.com', '', 'Sent', '2026-01-01', '2026-01-31', '', 1000, :r, 149.75, 1149.75, now(), now(), 1)"),
                {"i": id_, "r": rate})
        assert str(c.scalar(sa.text("SELECT tax_rate FROM invoices WHERE id = 'QC'"))) == "0.1498"   # the bug
    r = _alembic(scratch_db, "upgrade", "head")
    assert r.returncode == 0, r.stderr[-1500:]
    with engine.connect() as c:
        rows = {i: (float(rate), float(tax)) for i, rate, tax in
                c.execute(sa.text("SELECT id, tax_rate, tax_amount FROM invoices"))}
    engine.dispose()
    assert rows == {"QC": (0.14975, 149.75), "ON": (0.13, 149.75)}


# ── locks and concurrency ─────────────────────────────────────────────────────

def test_job_lock_excludes_a_second_holder_and_releases(monkeypatch):
    import app.database as database
    from app.joblock import job_lock
    engine = sa.create_engine(PG_URL)
    monkeypatch.setattr(database, "engine", engine)
    with job_lock("pg-test-job") as first:
        assert first is True
        with job_lock("pg-test-job") as second:
            assert second is False
        with job_lock("a-different-job") as other:
            assert other is True
    with job_lock("pg-test-job") as again:
        assert again is True
    engine.dispose()


def test_concurrent_id_allocation_is_unique_and_gap_free():
    from app.ids import next_id
    from app.models.models import Ticket
    from sqlalchemy.orm import sessionmaker
    engine = sa.create_engine(PG_URL, pool_size=20)
    Session = sessionmaker(bind=engine)
    got, errors = [], []

    def worker():
        db = Session()
        try:
            got.append(next_id(db, Ticket, "PGX"))
            db.commit()
        except Exception as e:   # noqa: BLE001
            errors.append(e)
            db.rollback()
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    engine.dispose()
    assert not errors, errors
    assert len(set(got)) == 20
    nums = sorted(int(x.rsplit("-", 1)[1]) for x in got)
    assert nums == list(range(nums[0], nums[0] + 20))


def test_concurrent_setup_complete_creates_exactly_one_admin(scratch_db):
    """The check-then-insert in /setup/complete is serialised by an advisory lock."""
    from fastapi import HTTPException
    from sqlalchemy.orm import sessionmaker
    from app.models.models import User, UserRole
    from app.routers.setup import SetupIn, setup_complete
    assert _alembic(scratch_db, "upgrade", "head").returncode == 0
    engine = sa.create_engine(scratch_db, pool_size=10)
    Session = sessionmaker(bind=engine)
    outcomes = []
    barrier = threading.Barrier(8)
    endpoint = getattr(setup_complete, "__wrapped__", setup_complete)   # skip the rate limiter

    def worker(i):
        db = Session()
        try:
            barrier.wait()
            endpoint(None, SetupIn(name=f"A{i}", email=f"a{i}@test.com", password="goodpassword"), db)
            outcomes.append(201)
        except HTTPException as e:
            outcomes.append(e.status_code)
        except Exception as e:   # noqa: BLE001
            outcomes.append(repr(e))
        finally:
            db.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    with Session() as db:
        admins = db.query(User).filter(User.role == UserRole.admin).count()
    engine.dispose()
    assert outcomes.count(201) == 1 and outcomes.count(409) == 7, outcomes
    assert admins == 1


def test_only_one_running_timer_per_ticket_is_enforced_by_the_database(scratch_db):
    """Migration 0048's partial unique index (not part of the SQLAlchemy models)."""
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import sessionmaker
    from app.models.models import HourLog, Ticket, TicketStatus, ClientType
    assert _alembic(scratch_db, "upgrade", "head").returncode == 0
    engine = sa.create_engine(scratch_db)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        db.add(Ticket(id="T-1", client_type=ClientType.business, client_name="c", client_email="c@c.com",
                      title="t", description="", status=TicketStatus.open, priority="Medium"))
        db.commit()
        db.add_all([HourLog(ticket_id="T-1", is_running=True), HourLog(ticket_id="T-1", is_running=False),
                    HourLog(ticket_id="T-1", is_running=False)])   # any number of stopped timers is fine
        db.commit()
        db.add(HourLog(ticket_id="T-1", is_running=True))
        with pytest.raises(IntegrityError):
            db.commit()
    engine.dispose()


def test_simultaneous_ticket_saves_let_exactly_one_through(client, admin_headers):
    """The row lock makes the revision check and the save one step."""
    base = {"title": "Race", "client_name": "c"}
    t = client.post("/api/tickets", json=base, headers=admin_headers).json()
    barrier, codes = threading.Barrier(6), []

    def worker(i):
        barrier.wait()
        codes.append(client.put(f"/api/tickets/{t['id']}", headers=admin_headers, json={
            **base, "title": f"Race {i}", "expected_revision": t["revision"]}).status_code)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    [x.start() for x in threads]
    [x.join() for x in threads]
    assert sorted(codes) == [200] + [409] * 5


def test_0058_keeps_pauses_and_first_answers(scratch_db):
    assert _alembic(scratch_db, "upgrade", "0057").returncode == 0
    engine = sa.create_engine(scratch_db)
    fill = {"ticket_type": "Incident", "priority": "High", "client_type": "business",
            "travel_fee": "travel_none", "work_location": "on_site"}
    tickets = {
        "TKT-1": {"status": "Open", "sla_paused_at": "2026-03-02", "sla_breach_notified_at": "2026-03-03", "sla_resolution_due": "2026-03-04"},
        "TKT-2": {"status": "On Hold", "sla_paused_at": None, "sla_breach_notified_at": "2026-03-05", "sla_resolution_due": "2026-03-04"},
    }
    events = [("TKT-1", "Open", "Awaiting Client", "2026-03-02 00:00"), ("TKT-1", "Awaiting Client", "Open", "2026-03-02 02:00")]
    with engine.begin() as c:
        c.execute(sa.text("SET session_replication_role = replica"))
        meta = sa.MetaData()
        meta.reflect(c, only=["tickets", "audit_logs"])
        for tid, values in tickets.items():
            row = {"id": tid, "created_at": "2026-03-01", "updated_at": "2026-06-01", **fill, **values}
            for col in meta.tables["tickets"].columns:
                if col.name not in row and not col.nullable and col.server_default is None:
                    row[col.name] = True if isinstance(col.type, sa.Boolean) else ""
            c.execute(meta.tables["tickets"].insert().values(**row))
        for tid, old, new, at in events:
            c.execute(meta.tables["audit_logs"].insert().values(
                ticket_id=tid, action="status_changed", field="status", old_value=old, new_value=new, actor_label="x", created_at=at))
    r = _alembic(scratch_db, "upgrade", "head")
    assert r.returncode == 0, r.stderr[-1500:]
    with engine.connect() as c:
        got = {row.id: row for row in c.execute(sa.text("SELECT * FROM tickets"))}
    engine.dispose()
    one, two = got["TKT-1"], got["TKT-2"]
    assert one.sla_paused_seconds == 7200 and one.sla_paused_at is None and str(one.first_response_at)[:10] == "2026-03-02"
    assert one.sla_response_notified_at and one.sla_breach_notified_at is None   # that warning came before the solution was late
    assert str(two.sla_paused_at)[:10] == "2026-03-01" and two.sla_breach_notified_at


def test_times_are_stored_as_utc_when_the_server_runs_on_local_time(scratch_db):
    from datetime import datetime, timezone
    from app.database import engine_options
    setup = sa.create_engine(scratch_db, isolation_level="AUTOCOMMIT")
    with setup.connect() as c:
        c.execute(sa.text(f'ALTER DATABASE "{make_url(scratch_db).database}" SET timezone = \'America/Toronto\''))
    setup.dispose()
    engine = sa.create_engine(scratch_db, **engine_options(scratch_db))
    noon = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
    with engine.connect() as c:   # the cast is what writing into a DateTime column does
        stored = c.scalar(sa.text("SELECT CAST(CAST(:t AS timestamptz) AS timestamp)"), {"t": noon})
    engine.dispose()
    assert stored == datetime(2026, 1, 15, 12, 0)


def test_two_people_convert_one_quote_into_one_invoice(client, admin_headers):
    q = client.post("/api/quotes", json={"client_name": "Race", "lines": [{"description": "x", "unit_price": 10}]}, headers=admin_headers).json()
    for status in ("Sent", "Approved"):
        client.patch(f"/api/quotes/{q['id']}/status", json={"status": status}, headers=admin_headers)
    codes = _at_once(4, lambda: client.post(f"/api/quotes/{q['id']}/convert", headers=admin_headers).status_code)
    assert sorted(codes) == [201, 400, 400, 400]


def test_simultaneous_part_payments_settle_the_invoice(client, admin_headers):
    inv = client.post("/api/invoices", json={"client_name": "Race", "status": "Sent",
                      "lines": [{"description": "x", "unit_price": 100}]}, headers=admin_headers).json()
    codes = _at_once(4, lambda: client.post(f"/api/invoices/{inv['id']}/payments", json={"amount": 25, "method": "cash"},
                                            headers=admin_headers).status_code)
    assert codes == [201] * 4
    assert client.get(f"/api/invoices/{inv['id']}", headers=admin_headers).json()["status"] == "Paid"


def test_two_people_convert_one_lead_into_one_client(client, admin_headers):
    lead = client.post("/api/leads", json={"business_name": "Race Lead"}, headers=admin_headers).json()
    client.post(f"/api/leads/{lead['id']}/stage", json={"stage": "won"}, headers=admin_headers)
    codes = _at_once(6, lambda: client.post(f"/api/leads/{lead['id']}/convert", headers=admin_headers).status_code)
    assert sorted(codes) == [201] + [400] * 5


def _at_once(n, fn):
    gate, out = threading.Barrier(n), []

    def run():
        gate.wait()
        out.append(fn())
    threads = [threading.Thread(target=run) for _ in range(n)]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    return out
