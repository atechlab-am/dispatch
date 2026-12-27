import logging
import os
import signal
import threading
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..timeutil import UtcDatetime
from ..database import get_db
from ..joblock import job_lock
from ..models.models import BackupRun, User
from ..ratelimit import limiter
from ..security import require_admin, verify_password
from .. import backup as backup_module
from .. import config

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/backups", tags=["backups"])


def _require_enabled():
    if not config.FEATURE_BACKUPS:
        raise HTTPException(status_code=503, detail="This feature is disabled")


class BackupRunOut(BaseModel):
    id: int
    started_at: UtcDatetime
    finished_at: Optional[UtcDatetime]
    status: str
    filename: Optional[str]
    size_bytes: Optional[int]
    error: str
    triggered_by: str
    model_config = {"from_attributes": True}


class BackupRunsPage(BaseModel):
    items: list[BackupRunOut]
    total: int


class AvailableBackupOut(BaseModel):
    filename: str
    created_at: UtcDatetime
    size_bytes: int


@router.get("", response_model=BackupRunsPage)
def list_backup_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    _require_enabled()
    q = db.query(BackupRun).order_by(BackupRun.started_at.desc())
    total = q.count()
    items = q.offset((page - 1) * page_size).limit(page_size).all()
    return BackupRunsPage(items=items, total=total)


def _run_manual_backup_in_background(run_id: int):
    """Runs the backup and *always* records an outcome: a crash anywhere in here marks the run failed
    rather than leaving it "running" forever. Holds the same cluster-wide "backup" lock as the
    scheduled backup, so the two can't run at once (they'd race on the same archive name)."""
    from ..database import SessionLocal
    with SessionLocal() as db:
        run = db.query(BackupRun).filter(BackupRun.id == run_id).first()
        if not run:
            return
        try:
            with job_lock("backup") as got:
                if got:
                    result = backup_module.run_backup()
                else:
                    result = backup_module.BackupResult(success=False, error="Another backup is already running.")
        except Exception as e:
            logger.exception("Manual backup crashed")
            result = backup_module.BackupResult(success=False, error=f"Backup crashed: {e}")
        run.status = "success" if result.success else "failed"
        run.filename = result.filename
        run.size_bytes = result.size_bytes
        run.error = result.error or ""
        run.finished_at = datetime.now(timezone.utc)
        db.commit()


@router.post("/run", response_model=BackupRunOut, status_code=status.HTTP_202_ACCEPTED)
def trigger_backup(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Starts a backup in the background and returns immediately — a full DB
    dump can take a while. Poll GET /backups for the run's outcome."""
    _require_enabled()
    from ..tasks import fail_orphaned_backup_runs
    fail_orphaned_backup_runs()  # an orphan left by a crash would otherwise block this as "already running"
    if db.query(BackupRun).filter(BackupRun.status == "running").first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A backup is already running.")
    run = BackupRun(status="running", triggered_by="manual")
    db.add(run)
    db.commit()
    db.refresh(run)

    threading.Thread(target=_run_manual_backup_in_background, args=(run.id,), daemon=True).start()
    return run


@router.get("/available", response_model=list[AvailableBackupOut])
def list_available_backups(_: User = Depends(require_admin)):
    """Lists backups actually present on the NAS share (live network call,
    unlike GET /backups which only reads local history)."""
    _require_enabled()
    return backup_module.list_backups()


def _parent_is_gunicorn() -> bool:
    try:
        with open(f"/proc/{os.getppid()}/cmdline", "rb") as f:
            return b"gunicorn" in f.read()
    except OSError:
        return False


def _restart_server() -> None:
    """After a restore, restart the *whole* server. Exiting only this worker left the other workers
    serving from state loaded before the database was replaced. Under gunicorn, SIGTERM to the
    master stops every worker gracefully and the container's restart policy brings it back up
    (re-running migrations against the restored data); anywhere else, just exit this process."""
    if _parent_is_gunicorn():
        os.kill(os.getppid(), signal.SIGTERM)
    else:
        os._exit(0)


class RestoreIn(BaseModel):
    filename: str
    password: str


@router.post("/restore", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("3/minute")
def restore_from_backup(
    request: Request,
    body: RestoreIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Destructive: overwrites the live database and uploads directory with
    the named backup's contents, then exits the process so Docker's
    `restart: unless-stopped` brings the backend back up cleanly against the
    restored data. The app is briefly unavailable while this happens. If the
    restore fails, the database and files are left as they were."""
    _require_enabled()
    if not verify_password(body.password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect password")

    if not backup_module.is_valid_backup_filename(body.filename):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid backup filename")

    # Authenticating this request read the users table, and that session keeps its lock on the table until
    # the request ends. The restore has to drop the table, so it would wait for us forever.
    db.close()

    with job_lock("backup") as got:   # not while a backup (or another restore) is running
        if not got:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A backup or restore is already running. Try again when it finishes.")
        try:
            backup_module.restore_backup(body.filename)
        except backup_module.RestoreError as e:
            logger.exception("Restore of %s failed", body.filename)
            raise HTTPException(status_code=500, detail=f"Restore failed: {e}")
        except Exception:
            logger.exception("Restore of %s failed", body.filename)
            raise HTTPException(status_code=500, detail="Restore failed and nothing was changed. The reason is in the backend log.")

    threading.Timer(1.0, _restart_server).start()
