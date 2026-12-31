"""Backup Dispatch's database + uploads to a NAS over SMB, and restore from one.

A backup is a single .tar.gz archive containing:
  - db.dump      — `pg_dump -Fc` output (custom format, restorable via pg_restore)
  - uploads/     — a full copy of config.UPLOAD_DIR (attachments + document library)
  - manifest.json — created_at, app_version, db_bytes, uploads_bytes

Archives are named dispatch-backup-{YYYYMMDD-HHMMSS}.tar.gz and pushed to the
BACKUP_NAS_HOST/BACKUP_NAS_SHARE/BACKUP_NAS_PATH share over SMB2/3 via the
`smbclient` module — no CIFS mount, no elevated container privileges.

Every NAS-touching function is a thin wrapper so tests can mock subprocess
(pg_dump/pg_restore) and smbclient (the network) independently of each other.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

import smbclient

from . import config

logger = logging.getLogger(__name__)

FILENAME_PREFIX = "dispatch-backup-"
FILENAME_SUFFIX = ".tar.gz"
_FILENAME_RE = re.compile(r"dispatch-backup-\d{8}-\d{6}\.tar\.gz")
_WORK_PREFIX = ".restore-"   # working folders inside the uploads volume; never part of a backup
_BACKUP_WORK_PREFIX = _WORK_PREFIX + "backup-"
LEFTOVER_AGE = timedelta(hours=6)
PARTIAL_SUFFIX = ".partial"  # an upload in progress; list, restore and retention don't see it


class RestoreError(Exception):
    """A restore did not complete. The message is safe to show to an admin."""


def is_valid_backup_filename(filename: str) -> bool:
    """Only names this module generates. Rejects path separators/traversal before the
    name is joined into an SMB path or a local temp path."""
    return bool(_FILENAME_RE.fullmatch(filename or ""))


@dataclass
class BackupResult:
    success: bool
    filename: Optional[str] = None
    size_bytes: Optional[int] = None
    error: str = ""


@dataclass
class BackupInfo:
    filename: str
    created_at: datetime
    size_bytes: int


def _nas_configured() -> bool:
    return bool(config.BACKUP_NAS_HOST and config.BACKUP_NAS_SHARE)


def _nas_username() -> str:
    if config.BACKUP_NAS_DOMAIN:
        return f"{config.BACKUP_NAS_DOMAIN}\\{config.BACKUP_NAS_USERNAME}"
    return config.BACKUP_NAS_USERNAME


def _register_session():
    smbclient.register_session(
        config.BACKUP_NAS_HOST,
        username=_nas_username() or None,
        password=config.BACKUP_NAS_PASSWORD or None,
    )


def _nas_dir() -> str:
    return f"\\\\{config.BACKUP_NAS_HOST}\\{config.BACKUP_NAS_SHARE}\\{config.BACKUP_NAS_PATH}"


def _nas_path(filename: str) -> str:
    return f"{_nas_dir()}\\{filename}"


def _db_connection_parts() -> dict:
    """Parse DATABASE_URL (postgresql://user:pass@host:port/dbname) into the
    pieces pg_dump/pg_restore need. Never logged — contains the password."""
    parsed = urlparse(config.DATABASE_URL)
    return {
        # Percent-decoded, as SQLAlchemy does for the app's own connection.
        "user": unquote(parsed.username or ""),
        "password": unquote(parsed.password or ""),
        "host": parsed.hostname or "",
        "port": str(parsed.port or 5432),
        "dbname": (parsed.path or "/").lstrip("/"),
    }


def _pg_env(parts: dict) -> dict:
    env = os.environ.copy()
    env["PGPASSWORD"] = parts["password"]
    return env


def _dump_database(dest_path: Path) -> None:
    parts = _db_connection_parts()
    subprocess.run(
        [
            "pg_dump", "-Fc",
            "-h", parts["host"], "-p", parts["port"], "-U", parts["user"],
            "-f", str(dest_path), parts["dbname"],
        ],
        env=_pg_env(parts), check=True, capture_output=True, text=True,
    )


# Empties the schema before the restore. Dropping everything that is there now (rather than only what
# the backup contains, as pg_restore --clean does) is what lets a backup from an older version be
# restored: tables added since then would otherwise block the drops through their foreign keys.
# Waiting for a table is capped, so a busy app makes the restore fail cleanly instead of hanging.
_EMPTY_SCHEMA_SQL = """\
SET lock_timeout = '30s';
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT format('public.%I', relname) AS name, relkind FROM pg_class
           WHERE relnamespace = 'public'::regnamespace AND relkind IN ('v', 'm', 'r', 'p', 'S') LOOP
    EXECUTE format('DROP %s IF EXISTS %s CASCADE', CASE r.relkind
      WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' WHEN 'S' THEN 'SEQUENCE' ELSE 'TABLE' END, r.name);
  END LOOP;
  FOR r IN SELECT format('public.%I', typname) AS name FROM pg_type
           WHERE typnamespace = 'public'::regnamespace AND typtype = 'e' LOOP
    EXECUTE format('DROP TYPE IF EXISTS %s CASCADE', r.name);
  END LOOP;
END $$;
"""


def _pg_error(e: subprocess.CalledProcessError) -> str:
    """The error line only: the DETAIL/CONTEXT lines around it can quote row contents."""
    lines = [l.strip() for l in (e.stderr or "").splitlines() if "error:" in l.lower()]
    return (lines[0] if lines else f"{e.cmd[0]} exited with status {e.returncode}")[:300]


def _write_restore_script(dump_path: Path, script_path: Path) -> None:
    """Turn the dump into SQL the server accepts. The image's client tools can be newer than the server,
    and pg_restore 17+ opens with a SET that PostgreSQL 16 and older reject, which used to fail every restore."""
    raw = script_path.with_suffix(".raw")
    subprocess.run(
        ["pg_restore", "--no-owner", "--no-privileges", "-f", str(raw), str(dump_path)],
        check=True, capture_output=True, text=True,
    )
    with open(raw, "rb") as src, open(script_path, "wb") as dst:
        for line in src:
            if line.startswith(b"CREATE "):   # end of the opening SETs: copy the rest (rows included) untouched
                dst.write(line)
                break
            if not line.startswith(b"SET transaction_timeout"):
                dst.write(line)
        shutil.copyfileobj(src, dst)
    raw.unlink()


def _restore_database(dump_path: Path) -> None:
    """Replace the whole database with the dump, in one transaction: it either all happens or none of it does."""
    parts = _db_connection_parts()
    script, empty = dump_path.with_suffix(".sql"), dump_path.with_name("empty-schema.sql")
    try:
        _write_restore_script(dump_path, script)
        empty.write_text(_EMPTY_SCHEMA_SQL)
        subprocess.run(
            [
                "psql", "-X", "-q", "--single-transaction", "-v", "ON_ERROR_STOP=1",
                "-h", parts["host"], "-p", parts["port"], "-U", parts["user"], "-d", parts["dbname"],
                "-o", os.devnull, "-f", str(empty), "-f", str(script),
            ],
            env=_pg_env(parts), check=True, capture_output=True, text=True,
        )
    except subprocess.CalledProcessError as e:
        raise RestoreError(f"the database could not be replaced ({_pg_error(e)}). Nothing was changed.") from e


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _build_archive(archive_path: Path, work_dir: Path) -> dict:
    """Builds the backup archive at archive_path. Returns manifest data."""
    dump_path = work_dir / "db.dump"
    _dump_database(dump_path)

    uploads_dir = Path(config.UPLOAD_DIR)
    uploads_bytes = sum(_dir_size_bytes(p) if p.is_dir() else p.stat().st_size
                        for p in uploads_dir.iterdir() if not p.name.startswith(_WORK_PREFIX)) if uploads_dir.exists() else 0
    db_bytes = dump_path.stat().st_size if dump_path.exists() else 0

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "app_version": _read_app_version(),
        "db_bytes": db_bytes,
        "uploads_bytes": uploads_bytes,
    }
    manifest_path = work_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))

    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(dump_path, arcname="db.dump")
        tar.add(manifest_path, arcname="manifest.json")
        if uploads_dir.exists():
            tar.add(uploads_dir, arcname="uploads",
                    filter=lambda m: None if m.name.startswith(f"uploads/{_WORK_PREFIX}") else m)

    return manifest


def _read_app_version() -> str:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "VERSION"
        if candidate.exists():
            return candidate.read_text().strip()
    return "unknown"


def _upload_to_nas(local_path: Path, filename: str) -> None:
    _register_session()
    try:
        smbclient.makedirs(_nas_dir(), exist_ok=True)
    except OSError:
        pass  # already exists
    # Under another name until it is complete: half a file must never look like a backup.
    partial = _nas_path(filename + PARTIAL_SUFFIX)
    try:
        with open(local_path, "rb") as src, smbclient.open_file(partial, mode="wb") as dst:
            shutil.copyfileobj(src, dst)
        smbclient.rename(partial, _nas_path(filename))
    except Exception:
        try:
            smbclient.remove(partial)
        except Exception as e:   # the connection is probably gone; the next backup removes it
            logger.warning("Could not remove the unfinished upload %s: %s", partial, e)
        raise


def _remove_partial_uploads() -> None:
    """What interrupted uploads left behind. Recent ones may still be in use by another backup."""
    before = FILENAME_PREFIX + (datetime.now(timezone.utc) - LEFTOVER_AGE).strftime("%Y%m%d-%H%M%S")
    try:
        for name in smbclient.listdir(_nas_dir()):
            if (name.startswith(FILENAME_PREFIX) and name.endswith(FILENAME_SUFFIX + PARTIAL_SUFFIX)
                    and name < before):
                smbclient.remove(_nas_path(name))
    except Exception as e:   # the backup itself is done: tidying up must not make it a failed one
        logger.warning("Could not clean up unfinished uploads: %s", e)


def _backup_work_dir() -> tempfile.TemporaryDirectory:
    """In the uploads volume, not in /tmp: that is memory in the container, and the dump and archive would have
    to fit in it. Old folders left by a backup that was killed are removed first."""
    uploads_dir = Path(config.UPLOAD_DIR)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    for stale in uploads_dir.glob(_BACKUP_WORK_PREFIX + "*"):
        if stale.stat().st_mtime < time.time() - LEFTOVER_AGE.total_seconds():
            shutil.rmtree(stale, ignore_errors=True)
    return tempfile.TemporaryDirectory(prefix=_BACKUP_WORK_PREFIX, dir=uploads_dir)


def _apply_retention() -> None:
    if config.BACKUP_RETENTION_COUNT <= 0:
        return
    try:
        names = [n for n in smbclient.listdir(_nas_dir()) if n.startswith(FILENAME_PREFIX) and n.endswith(FILENAME_SUFFIX)]
    except OSError:
        return
    names.sort(reverse=True)  # filenames are timestamp-sortable
    for stale in names[config.BACKUP_RETENTION_COUNT:]:
        try:
            smbclient.remove(_nas_path(stale))
        except OSError as e:
            logger.warning("Failed to prune old backup %s: %s", stale, e)


def run_backup() -> BackupResult:
    """Dump the DB + uploads, archive them, push to the NAS, and prune old
    backups beyond the retention count. Never raises — always returns a result."""
    if not _nas_configured():
        return BackupResult(success=False, error="Backup NAS is not configured (BACKUP_NAS_HOST/BACKUP_NAS_SHARE unset)")

    filename = f"{FILENAME_PREFIX}{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}{FILENAME_SUFFIX}"
    try:
        with _backup_work_dir() as tmp:
            work_dir = Path(tmp)
            archive_path = work_dir / filename
            _build_archive(archive_path, work_dir)
            size_bytes = archive_path.stat().st_size
            _upload_to_nas(archive_path, filename)
        _apply_retention()
        _remove_partial_uploads()
        return BackupResult(success=True, filename=filename, size_bytes=size_bytes)
    except Exception as e:
        logger.exception("Backup failed")
        return BackupResult(success=False, error=str(e))


def list_backups() -> list[BackupInfo]:
    """Newest-first list of backups currently on the NAS share."""
    if not _nas_configured():
        return []
    _register_session()
    try:
        names = [n for n in smbclient.listdir(_nas_dir()) if n.startswith(FILENAME_PREFIX) and n.endswith(FILENAME_SUFFIX)]
    except OSError:
        return []

    infos = []
    for name in names:
        ts_str = name[len(FILENAME_PREFIX):-len(FILENAME_SUFFIX)]
        try:
            created_at = datetime.strptime(ts_str, "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            created_at = datetime.now(timezone.utc)
        try:
            size = smbclient.stat(_nas_path(name)).st_size
        except OSError:
            size = 0
        infos.append(BackupInfo(filename=name, created_at=created_at, size_bytes=size))

    infos.sort(key=lambda b: b.created_at, reverse=True)
    return infos


def download_backup(filename: str, dest_dir: Path) -> Path:
    """Pulls one archive down from the NAS into dest_dir, returns its local path."""
    if not is_valid_backup_filename(filename):
        raise ValueError(f"Invalid backup filename: {filename!r}")
    _register_session()
    local_path = dest_dir / filename
    with smbclient.open_file(_nas_path(filename), mode="rb") as src, open(local_path, "wb") as dst:
        shutil.copyfileobj(src, dst)
    return local_path


def _move_contents(src: Path, dst: Path) -> None:
    """Move everything in src into dst (same volume, so these are renames). Puts it all back if one fails."""
    moved = []
    try:
        for entry in sorted(src.iterdir()):
            if entry.name.startswith(_WORK_PREFIX):
                continue
            entry.rename(dst / entry.name)
            moved.append(entry.name)
    except OSError:
        for name in moved:
            (dst / name).rename(src / name)
        raise


def restore_backup(filename: str) -> None:
    """Destructive: replaces the database and every uploaded file with the named backup's. If any step
    fails, both are left as they were and an exception is raised.

    The uploads directory is a volume's mount point: it can be emptied but never removed (rmtree deletes
    every file in it and then fails on the directory). So the work happens in a folder inside it, which also
    keeps the swap down to renames and a big backup out of the container's in-memory /tmp."""
    uploads_dir = Path(config.UPLOAD_DIR)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix=_WORK_PREFIX, dir=uploads_dir))
    try:
        archive_path = download_backup(filename, work_dir)
        extract_dir, replaced = work_dir / "extracted", work_dir / "replaced"
        extract_dir.mkdir()
        replaced.mkdir()
        with tarfile.open(archive_path, "r:gz") as tar:
            tar.extractall(extract_dir, filter="data")
        archive_path.unlink()
        new_uploads = extract_dir / "uploads"
        new_uploads.mkdir(exist_ok=True)   # a backup taken before anything was uploaded has none

        # Files first: that step can be undone, a committed database can't.
        _move_contents(uploads_dir, replaced)
        try:
            _move_contents(new_uploads, uploads_dir)
            try:
                _restore_database(extract_dir / "db.dump")
            except BaseException:
                _move_contents(uploads_dir, new_uploads)
                raise
        except BaseException:
            _move_contents(replaced, uploads_dir)
            raise
    except Exception:
        if any((work_dir / "replaced").glob("*")):
            # Undoing the swap failed too. Never delete the only copy of the files.
            logger.critical("Restore failed and the previous uploads are still in %s", work_dir / "replaced")
            raise RestoreError(f"the uploaded files could not be put back; they are safe in {work_dir / 'replaced'}")
        shutil.rmtree(work_dir, ignore_errors=True)
        raise
    shutil.rmtree(work_dir, ignore_errors=True)
