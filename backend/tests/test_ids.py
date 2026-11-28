"""Document IDs come from per-(type, year) counters: unique under concurrency, never reused,
gap-free on rollback, and seeded from rows that already exist."""
import itertools
from datetime import datetime, timezone

import pytest

import app.database as _db_module
from app import ids
from app.models.models import IdCounter, Invoice, Project, Ticket, User


@pytest.fixture()
def db(client):  # `client` makes sure the schema exists
    session = _db_module.SessionLocal()
    yield session
    session.rollback()
    session.close()


def _project(db, id, name):
    """Project.created_by is NOT NULL, so give it the seeded admin as the owner."""
    owner = db.query(User).filter(User.email == "admin@test.com").first().id
    return Project(id=id, name=name, created_by=owner)


def _year():
    return datetime.now(timezone.utc).year


def test_ids_are_sequential_and_zero_padded(db):
    first = ids.next_id(db, Project, "PRJ")
    db.add(_project(db, first, "seq 1")); db.flush()
    second = ids.next_id(db, Project, "PRJ")
    assert first.startswith(f"PRJ-{_year()}-") and len(first.split("-")[-1]) == 5
    assert int(second[-5:]) == int(first[-5:]) + 1
    db.rollback()


def test_counter_is_seeded_from_the_highest_existing_id(db):
    """First use of a type/year after upgrading: continue after whatever is already in the table."""
    db.query(IdCounter).filter(IdCounter.key == f"PRJ-{_year()}").delete()
    db.add(_project(db, f"PRJ-{_year()}-00041", "old data")); db.commit()
    assert ids.next_id(db, Project, "PRJ") == f"PRJ-{_year()}-00042"
    db.rollback()
    db.query(Project).filter(Project.id == f"PRJ-{_year()}-00041").delete(); db.commit()


def test_numbers_are_not_reused_after_the_newest_row_is_deleted(db):
    a = ids.next_id(db, Project, "PRJ")
    db.add(_project(db, a, "to delete")); db.commit()
    db.query(Project).filter(Project.id == a).delete(); db.commit()
    b = ids.next_id(db, Project, "PRJ")
    db.commit()
    assert int(b[-5:]) > int(a[-5:])           # the old max+1 scheme would have handed `a` out again


def test_a_rolled_back_allocation_leaves_no_gap(db):
    ids.next_id(db, Project, "PRJ"); db.commit()    # make sure the counter row exists
    first = ids.next_id(db, Project, "PRJ")
    db.rollback()                                   # the request that claimed it failed
    again = ids.next_id(db, Project, "PRJ")
    assert again == first


def test_ids_already_taken_by_hand_are_skipped(db):
    nxt = ids.next_id(db, Project, "PRJ")
    db.rollback()
    db.add(_project(db, nxt, "taken by an import")); db.commit()
    got = ids.next_id(db, Project, "PRJ")
    assert got != nxt and int(got[-5:]) == int(nxt[-5:]) + 1
    db.rollback()
    db.query(Project).filter(Project.id == nxt).delete(); db.commit()


def test_types_and_years_have_independent_counters(db, monkeypatch):
    class _Fake:
        @staticmethod
        def now(tz=None):
            return datetime(2031, 6, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(ids, "datetime", _Fake)
    t1 = ids.next_id(db, Ticket, "TKT")
    i1 = ids.next_id(db, Invoice, "INV")
    assert t1 == "TKT-2031-00001" and i1 == "INV-2031-00001"
    assert ids.next_id(db, Ticket, "TKT") == "TKT-2031-00002"
    db.rollback()


def test_an_unparseable_existing_id_does_not_break_seeding(db):
    db.query(IdCounter).filter(IdCounter.key == f"PRJ-{_year()}").delete()
    db.add(_project(db, f"PRJ-{_year()}-legacy", "weird")); db.commit()
    got = ids.next_id(db, Project, "PRJ")
    assert got.startswith(f"PRJ-{_year()}-")
    db.rollback()
    db.query(Project).filter(Project.id == f"PRJ-{_year()}-legacy").delete(); db.commit()


def test_creating_tickets_through_the_api_never_repeats_an_id(client, admin_headers):
    base = {"title": "id test", "description": "", "ticketType": "Request", "status": "Open", "priority": "Medium"}
    seen = set()
    for i in range(8):
        r = client.post("/api/tickets", json={**base, "title": f"id test {i}"}, headers=admin_headers)
        assert r.status_code in (200, 201), r.text
        seen.add(r.json()["id"])
    assert len(seen) == 8
