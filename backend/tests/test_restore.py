"""Restore must replace everything or change nothing.

test_backups.py mocks the database step, which is how three bugs got through: client tools newer than
the server, uploads deleted before failing, and the request blocking its own restore. The first half
here runs the real file handling; the second half runs a real pg_dump and restore on PostgreSQL.
"""
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

from app import backup, config
from app import database as _db

NAME = "dispatch-backup-20260101-000000.tar.gz"
PG_URL = os.environ.get("TEST_POSTGRES_URL", "")
BACKEND = Path(__file__).resolve().parent.parent


def _tree(root: Path) -> dict:
    return {str(p.relative_to(root)): p.read_text() for p in root.rglob("*") if p.is_file()}


@pytest.fixture()
def uploads(tmp_path, monkeypatch):
    d = tmp_path / "uploads"
    (d / "TKT-NEW").mkdir(parents=True)
    (d / "TKT-NEW" / "new.txt").write_text("new")
    (d / "documents").mkdir()
    (d / "documents" / "doc.txt").write_text("current")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(d))
    return d


def _archive(tmp_path, dump=b"dump", files=None):
    src = tmp_path / "src"
    src.mkdir()
    (src / "db.dump").write_bytes(dump)
    path = tmp_path / NAME
    with tarfile.open(path, "w:gz") as tar:
        tar.add(src / "db.dump", arcname="db.dump")
        for rel, text in (files or {}).items():
            f = src / "uploads" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        if files:
            tar.add(src / "uploads", arcname="uploads")
    return path


def _serve(monkeypatch, archive):
    monkeypatch.setattr(backup, "download_backup", lambda name, dest: Path(shutil.copy(archive, dest / name)))


# ── files ─────────────────────────────────────────────────────────────────────

def test_restore_replaces_uploads_without_removing_the_directory(uploads, tmp_path, monkeypatch):
    """In production the uploads directory is a volume's mount point, which can't be removed."""
    _serve(monkeypatch, _archive(tmp_path, files={"TKT-OLD/old.txt": "old", "documents/doc.txt": "from backup"}))
    monkeypatch.setattr(backup, "_restore_database", lambda dump: None)
    inode = uploads.stat().st_ino
    backup.restore_backup(NAME)
    assert uploads.stat().st_ino == inode
    assert _tree(uploads) == {"TKT-OLD/old.txt": "old", "documents/doc.txt": "from backup"}


def test_restore_of_a_backup_without_uploads_empties_them(uploads, tmp_path, monkeypatch):
    _serve(monkeypatch, _archive(tmp_path))
    monkeypatch.setattr(backup, "_restore_database", lambda dump: None)
    backup.restore_backup(NAME)
    assert _tree(uploads) == {}


@pytest.mark.parametrize("broken", ["download", "archive", "database"])
def test_a_failed_restore_changes_no_files(uploads, tmp_path, monkeypatch, broken):
    before = _tree(uploads)
    archive = _archive(tmp_path, files={"TKT-OLD/old.txt": "old"})
    if broken == "archive":
        archive.write_bytes(b"not a tar file")
    _serve(monkeypatch, archive)

    def boom(*a):
        raise RuntimeError("boom")
    if broken == "download":
        monkeypatch.setattr(backup, "download_backup", boom)
    monkeypatch.setattr(backup, "_restore_database", boom if broken == "database" else lambda dump: None)
    with pytest.raises(Exception):
        backup.restore_backup(NAME)
    assert _tree(uploads) == before


def test_failed_swap_puts_the_files_back(uploads, tmp_path, monkeypatch):
    before = _tree(uploads)
    _serve(monkeypatch, _archive(tmp_path, files={"a/1.txt": "1", "b/2.txt": "2"}))
    monkeypatch.setattr(backup, "_restore_database", lambda dump: pytest.fail("database touched after a failed swap"))
    real = Path.rename

    def flaky(self, target):
        if self.name == "b" and Path(target).parent == uploads:
            raise OSError("disk error")
        return real(self, target)
    monkeypatch.setattr(Path, "rename", flaky)
    with pytest.raises(OSError):
        backup.restore_backup(NAME)
    assert _tree(uploads) == before


def test_backups_leave_out_restore_leftovers(uploads, tmp_path, monkeypatch):
    (uploads / ".restore-abc" / "replaced").mkdir(parents=True)
    (uploads / ".restore-abc" / "replaced" / "x.txt").write_text("x")
    monkeypatch.setattr(backup, "_dump_database", lambda dest: dest.write_bytes(b"d"))
    work = tmp_path / "work"
    work.mkdir()
    backup._build_archive(work / NAME, work)
    with tarfile.open(work / NAME) as tar:
        names = tar.getnames()
    assert "uploads/TKT-NEW/new.txt" in names
    assert not [n for n in names if ".restore-" in n]


# ── the SQL script and its errors ─────────────────────────────────────────────

def test_script_drops_the_setting_older_servers_reject_but_never_data(tmp_path, monkeypatch):
    raw = ("SET statement_timeout = 0;\nSET transaction_timeout = 0;\nSET client_encoding = 'UTF8';\n"
           "CREATE TABLE public.t (body text);\nCOPY public.t (body) FROM stdin;\nSET transaction_timeout = 0;\n\\.\n")

    def fake_run(cmd, **kw):
        Path(cmd[cmd.index("-f") + 1]).write_text(raw)
    monkeypatch.setattr(backup.subprocess, "run", fake_run)
    out = tmp_path / "db.sql"
    backup._write_restore_script(tmp_path / "db.dump", out)
    assert out.read_text() == raw.replace("SET transaction_timeout = 0;\n", "", 1)


def test_database_error_shows_the_reason_but_not_row_contents(tmp_path, monkeypatch):
    def fake_run(cmd, **kw):
        raise subprocess.CalledProcessError(3, cmd, stderr=(
            'psql:db.sql:9: ERROR:  duplicate key value violates unique constraint "u"\n'
            "DETAIL:  Key (email)=(someone@example.com) already exists.\n"))
    monkeypatch.setattr(backup.subprocess, "run", fake_run)
    with pytest.raises(backup.RestoreError) as e:
        backup._restore_database(tmp_path / "db.dump")
    assert "duplicate key" in str(e.value) and "someone@example.com" not in str(e.value)


# ── the endpoint ──────────────────────────────────────────────────────────────

@pytest.fixture()
def no_restart(monkeypatch):
    started = []
    # Replace the module's own reference: patching threading.Timer itself would break the rate limiter.
    timer = lambda delay, fn: SimpleNamespace(start=lambda: started.append(fn))  # noqa: E731
    monkeypatch.setattr("app.routers.backups.threading", SimpleNamespace(Timer=timer, Thread=threading.Thread))
    return started


def _post(client, headers):
    return client.post("/api/backups/restore", json={"filename": NAME, "password": "adminpass"}, headers=headers)


def test_endpoint_reports_a_failed_restore_and_does_not_restart(client, admin_headers, monkeypatch, no_restart):
    def boom(name):
        raise backup.RestoreError("the database could not be replaced (x). Nothing was changed.")
    monkeypatch.setattr(backup, "restore_backup", boom)
    r = _post(client, admin_headers)
    assert r.status_code == 500 and "Nothing was changed" in r.json()["detail"]
    assert no_restart == []


def test_endpoint_refuses_while_a_backup_is_running(client, admin_headers, monkeypatch, no_restart):
    from contextlib import contextmanager

    @contextmanager
    def busy(name):
        yield False
    monkeypatch.setattr("app.routers.backups.job_lock", busy)
    monkeypatch.setattr(backup, "restore_backup", lambda name: pytest.fail("restored during a backup"))
    assert _post(client, admin_headers).status_code == 409
    assert no_restart == []


@pytest.mark.skipif(not PG_URL, reason="needs TEST_POSTGRES_URL")
def test_request_does_not_block_its_own_restore(client, admin_headers, monkeypatch, no_restart):
    def needs_exclusive_access(name):
        with _db.engine.begin() as c:
            c.execute(sa.text("LOCK TABLE users IN ACCESS EXCLUSIVE MODE NOWAIT"))
    monkeypatch.setattr(backup, "restore_backup", needs_exclusive_access)
    r = _post(client, admin_headers)
    assert r.status_code == 204, r.text
    assert len(no_restart) == 1


# ── a real dump and restore ───────────────────────────────────────────────────

def _tool_major(tool):
    if not shutil.which(tool):
        return 0
    out = subprocess.run([tool, "--version"], capture_output=True, text=True).stdout
    return int(re.search(r"(\d+)", out).group(1))


def _server_major():
    eng = sa.create_engine(PG_URL)
    try:
        with eng.connect() as c:
            return int(c.execute(sa.text("SHOW server_version_num")).scalar()) // 10000
    finally:
        eng.dispose()


@pytest.fixture()
def pg(monkeypatch):
    if not PG_URL:
        pytest.skip("needs TEST_POSTGRES_URL")
    if min(_tool_major("pg_dump"), _tool_major("psql")) < _server_major():
        pytest.skip("needs pg_dump and psql at least as new as the server")
    name = f"restore_{uuid.uuid4().hex[:10]}"
    admin = sa.create_engine(PG_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    url = make_url(PG_URL).set(database=name).render_as_string(hide_password=False)
    monkeypatch.setattr(config, "DATABASE_URL", url)
    eng = sa.create_engine(url)
    yield url, eng
    eng.dispose()
    with admin.connect() as c:
        c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def _alembic(url, *args):
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, capture_output=True, text=True,
                       env={**os.environ, "DATABASE_URL": url, "SECRET_KEY": "x"})
    assert r.returncode == 0, r.stderr[-1500:]


def _add_client(eng, name):
    with eng.begin() as c:
        c.execute(sa.text("INSERT INTO clients (name, email, phone, address, client_type, company, notes, created_at) "
                          "VALUES (:n, '', '', '', 'business', '', 'SET transaction_timeout = 0;', now())"), {"n": name})


def _clients(eng):
    with eng.connect() as c:
        return [r[0] for r in c.execute(sa.text("SELECT name FROM clients ORDER BY id"))]


def _real_backup(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    backup._build_archive(work / NAME, work)
    return work / NAME


def test_real_backup_and_restore(pg, uploads, tmp_path, monkeypatch):
    url, eng = pg
    _alembic(url, "upgrade", "head")
    _add_client(eng, "in the backup")
    _serve(monkeypatch, _real_backup(tmp_path))
    files = _tree(uploads)

    _add_client(eng, "added later")
    (uploads / "TKT-NEW" / "new.txt").write_text("changed later")
    backup.restore_backup(NAME)
    assert _clients(eng) == ["in the backup"]
    assert _tree(uploads) == files
    _add_client(eng, "after the restore")   # sequences were restored too
    assert _clients(eng) == ["in the backup", "after the restore"]


def test_backup_from_an_older_version_restores_and_upgrades(pg, uploads, tmp_path, monkeypatch):
    """Tables added since the backup reference the ones it replaces."""
    url, eng = pg
    _alembic(url, "upgrade", "head")
    _add_client(eng, "old version")
    _serve(monkeypatch, _real_backup(tmp_path))
    with eng.begin() as c:
        c.execute(sa.text("CREATE TABLE newer_feature (id serial PRIMARY KEY, client_id int REFERENCES clients(id))"))
        c.execute(sa.text("INSERT INTO newer_feature (client_id) SELECT id FROM clients"))
    backup.restore_backup(NAME)
    assert _clients(eng) == ["old version"]
    assert not sa.inspect(eng).has_table("newer_feature")
    _alembic(url, "upgrade", "head")


def test_failed_database_restore_rolls_everything_back(pg, uploads, tmp_path, monkeypatch):
    url, eng = pg
    _alembic(url, "upgrade", "head")
    _add_client(eng, "in the backup")
    _serve(monkeypatch, _real_backup(tmp_path))
    _add_client(eng, "added later")
    files = _tree(uploads)
    real = backup._write_restore_script

    def broken(dump, script):
        real(dump, script)
        with open(script, "a") as f:
            f.write("\nSELECT no_such_function();\n")
    monkeypatch.setattr(backup, "_write_restore_script", broken)
    with pytest.raises(backup.RestoreError, match="no_such_function"):
        backup.restore_backup(NAME)
    assert _clients(eng) == ["in the backup", "added later"]
    assert _tree(uploads) == files


def test_restore_gives_up_cleanly_when_a_table_stays_busy(pg, uploads, tmp_path, monkeypatch):
    url, eng = pg
    _alembic(url, "upgrade", "head")
    _add_client(eng, "in the backup")
    _serve(monkeypatch, _real_backup(tmp_path))
    monkeypatch.setattr(backup, "_EMPTY_SCHEMA_SQL", backup._EMPTY_SCHEMA_SQL.replace("30s", "1s"))
    with eng.connect() as reader:
        reader.execute(sa.text("SELECT count(*) FROM clients"))   # an open transaction holding a read lock
        with pytest.raises(backup.RestoreError, match="lock timeout"):
            backup.restore_backup(NAME)
    assert _clients(eng) == ["in the backup"]
