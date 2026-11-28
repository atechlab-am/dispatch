"""Cluster-wide mutual exclusion for background jobs.

gunicorn runs several worker processes and each one starts every loop in main.py's lifespan, so
without coordination a due recurring ticket / invoice, an SLA breach notification or a scheduled
backup could be handled by two workers at once (duplicate tickets, double emails, two backups).

On PostgreSQL a job takes a *session-level advisory lock* (pg_try_advisory_lock) on a dedicated
connection for as long as it runs; a worker that can't get it simply skips that tick — the work is
"due"-based, so the winner has already moved `next_run` on by the time the next tick comes round.
The lock vanishes if the process dies (the connection closes), so a crashed job never wedges the
others. On SQLite (tests, local dev) there is only one process, so every job just runs.
"""
import logging
import zlib
from contextlib import contextmanager

from sqlalchemy import text

from . import database

logger = logging.getLogger(__name__)


def _key(name: str) -> int:
    return zlib.crc32(f"dispatch-job:{name}".encode())  # fits Postgres's bigint advisory-lock key


@contextmanager
def job_lock(name: str):
    """Yield True if this process now holds the lock for job `name`, else False."""
    engine = database.engine
    if engine.dialect.name != "postgresql":
        yield True
        return

    key = _key(name)
    conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    got = False
    try:
        got = bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}).scalar())
        yield got
    finally:
        try:
            if got:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
        finally:
            conn.close()


def run_locked(name: str, fn) -> bool:
    """Run fn() only if no other worker is already running job `name`. Returns whether it ran."""
    with job_lock(name) as got:
        if not got:
            logger.debug("Job %s is running in another worker; skipping this tick", name)
            return False
        fn()
        return True
