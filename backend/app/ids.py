"""Race-free, never-reused document IDs: TKT-2026-00001, INV-2026-00001, QUO-…, PRJ-….

The old approach (read the highest existing ID, add one) let two concurrent requests — or a request
and a background job — compute the same next ID; one then died on the primary key (and the inbound
email webhook swallowed that error, silently losing the ticket). It also reused a number after the
newest row was deleted.

Now each (type, year) has a row in `id_counters` and the next number is claimed with a single
`UPDATE … SET value = value + 1 … RETURNING value`. The row lock serializes concurrent callers (the
second waits for the first transaction to finish) and the increment commits or rolls back with the
caller's own transaction, so numbers stay gap-free when a request fails. A counter is created, seeded
from the highest ID already in the table, the first time a type/year is used.
"""
from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from .models.models import IdCounter

_MAX_SKIPS = 25  # IDs already taken by hand-imported rows are skipped, up to this many in a row


def _highest_existing(db: Session, model, prefix: str) -> int:
    last = db.query(model.id).filter(model.id.like(f"{prefix}%")).order_by(model.id.desc()).first()
    if not last:
        return 0
    try:
        return int(last[0][len(prefix):])
    except ValueError:
        return 0


def _insert_if_missing(db: Session, key: str, seed: int) -> None:
    dialect = postgresql if db.get_bind().dialect.name == "postgresql" else sqlite
    stmt = dialect.insert(IdCounter).values(key=key, value=seed).on_conflict_do_nothing(index_elements=["key"])
    db.execute(stmt)


def next_id(db: Session, model, code: str) -> str:
    """Claim and return the next ID for `model` (e.g. next_id(db, Ticket, "TKT") -> "TKT-2026-00042")."""
    year = datetime.now(timezone.utc).year
    prefix = f"{code}-{year}-"
    key = f"{code}-{year}"

    if db.get(IdCounter, key) is None:
        _insert_if_missing(db, key, _highest_existing(db, model, prefix))  # no-op if another request won

    for _ in range(_MAX_SKIPS):
        n = db.execute(
            update(IdCounter).where(IdCounter.key == key).values(value=IdCounter.value + 1).returning(IdCounter.value)
        ).scalar_one()
        candidate = f"{prefix}{n:05d}"
        if db.get(model, candidate) is None:
            return candidate
    raise RuntimeError(f"Could not allocate a free {code} id for {year}")
