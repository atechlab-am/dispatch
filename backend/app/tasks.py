"""Background tasks: recurring tickets/invoices, SLA escalation, scheduled backups.

Every loop wakes on an interval and runs its job via `_run_job`, which (a) moves the blocking
database / SMTP / pg_dump work off the event loop onto a thread, and (b) takes a cluster-wide
advisory lock (see joblock.py) so that with several gunicorn workers only one runs a job at a time.
"""
import asyncio
import calendar
import logging
from datetime import datetime, timezone, timedelta

from . import config
from .joblock import run_locked
from .timeutil import as_utc, office_today, office_zone

logger = logging.getLogger(__name__)

BACKUP_CHECK_SECONDS = 900          # how often the backup loop checks whether a backup is due
BACKUP_RETRY_MINUTES = 30           # after a failed attempt, wait at least this long before retrying
STALE_BACKUP_HOURS = 6              # SQLite only: a "running" backup older than this is presumed dead


async def _run_job(name: str, fn) -> bool:
    """Run `fn` in a worker thread, once per cluster. Returns whether this process ran it."""
    return await asyncio.to_thread(run_locked, name, fn)


def next_run_after(interval: str, from_dt: datetime, anchor_day: int | None = None) -> datetime:
    """The next scheduled run after from_dt. `anchor_day` is the day of the month the schedule was planned
    on: without it a schedule for the 31st would move to the 28th in February and stay there."""
    if interval == "daily":
        return from_dt + timedelta(days=1)
    if interval == "weekly":
        return from_dt + timedelta(weeks=1)
    if interval in ("monthly", "quarterly"):
        months = from_dt.month - 1 + (1 if interval == "monthly" else 3)
        year, month = from_dt.year + months // 12, months % 12 + 1
        last_day = calendar.monthrange(year, month)[1]
        return from_dt.replace(year=year, month=month, day=min(anchor_day or from_dt.day, last_day))
    raise ValueError(f"Unknown interval: {interval}")


def plan_first_run(r, now: datetime) -> None:
    """Start a schedule: the first run is one interval from now, at this time of day in the office."""
    local = now.astimezone(office_zone())
    r.anchor_day = local.day
    r.next_run = next_run_after(getattr(r.interval, "value", r.interval), local).astimezone(timezone.utc)


def plan_next_run(r, now: datetime) -> None:
    """Move on from the planned time, not from the moment the job happened to run, which would push every
    run a little later. Runs missed while the app was down are not made up one by one."""
    local = as_utc(r.next_run).astimezone(office_zone())
    if r.anchor_day is None:   # planned before 1.77.0
        r.anchor_day = local.day
    while local <= now:
        local = next_run_after(getattr(r.interval, "value", r.interval), local, r.anchor_day)
    r.next_run = local.astimezone(timezone.utc)


def replan_after_edit(r, *, old_interval, was_active: bool, now: datetime) -> None:
    """An edit keeps the planned time (it used to start the interval again, so correcting a typo in a monthly
    schedule skipped weeks). A run that failed is tried again; one that passed while paused is not."""
    if getattr(old_interval, "value", old_interval) != getattr(r.interval, "value", r.interval):
        plan_first_run(r, now)
    elif not was_active and not r.consecutive_failures:
        plan_next_run(r, now)


async def recurring_ticket_loop():
    """Run every 5 minutes, create tickets that are due."""
    while True:
        await asyncio.sleep(300)
        try:
            await _run_job("recurring_tickets", _fire_due_recurring)
        except Exception:
            logger.exception("Error in recurring ticket loop")


MAX_RECURRING_FAILURES = 5   # consecutive failed runs before a schedule is paused


def _record_recurring_failure(db, model, rid, label, name, exc) -> None:
    """Count a failed run; after MAX_RECURRING_FAILURES in a row pause the schedule and tell the admins,
    so a poison row stops being retried (and logged) every 5 minutes forever. Never raises."""
    from .models.models import User, UserRole
    from .notifications import create_notification
    try:
        rows = db.query(model).filter(model.id == rid)
        rows.update({model.consecutive_failures: model.consecutive_failures + 1,
                     model.last_error: f"{type(exc).__name__}: {exc}"[:500]}, synchronize_session=False)
        db.flush()
        row = rows.first()
        db.refresh(row)
        if row.active and row.consecutive_failures >= MAX_RECURRING_FAILURES:
            row.active = False
            for (uid,) in db.query(User.id).filter(User.role == UserRole.admin, User.active == True).all():  # noqa: E712
                create_notification(db, user_id=uid, ticket_id=None, kind="recurring_paused",
                                    message=f"Recurring {label} \"{name}\" was paused after {row.consecutive_failures} "
                                            f"failed runs: {row.last_error}"[:500])
            logger.error("Recurring %s %s (%s) paused after %s consecutive failures", label, rid, name, row.consecutive_failures)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not record the failure of recurring %s %s", label, rid)


def _record_recurring_success(db, r) -> None:
    if r.consecutive_failures or r.last_error:
        r.consecutive_failures = 0
        r.last_error = None
        db.commit()


def _fire_due_recurring():
    from .database import SessionLocal
    from .models.models import RecurringTicket

    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        due = db.query(RecurringTicket).filter(
            RecurringTicket.active == True,
            RecurringTicket.next_run <= now,
        ).all()

        for r in due:
            rid, rname = r.id, r.name
            try:
                _fire_recurring_ticket(db, r, now)
                _record_recurring_success(db, r)
            except Exception as exc:
                # One bad row (deleted client, bad data…) must not stop the others from firing.
                db.rollback()
                logger.exception("Recurring ticket %s (%s) failed; skipping it this run", rid, rname)
                _record_recurring_failure(db, RecurringTicket, rid, "ticket", rname, exc)


def _fire_recurring_ticket(db, r, now):
    """Create one ticket from recurring template `r` and move its next_run on (one commit)."""
    from .models.models import Ticket
    from .routers.tickets import _make_ticket_id, _sla_deadlines, _client_sla_tier
    from .audit import write_audit
    from .notifications import create_notification

    ticket_id = _make_ticket_id(db)
    tier = _client_sla_tier(db, r.client_id)
    sla_r, sla_res = _sla_deadlines(r.priority.value if hasattr(r.priority, "value") else r.priority, now, tier)
    ticket = Ticket(
        id=ticket_id,
        client_id=r.client_id,
        assigned_to=r.assigned_to,
        ticket_type=r.ticket_type,
        status="Open",
        priority=r.priority,
        client_type=r.client_type,
        client_name=r.client_name,
        client_email=r.client_email,
        client_phone=r.client_phone,
        client_address=r.client_address,
        title=r.title,
        description=r.description,
        internal_notes=r.internal_notes,
        travel_fee=r.travel_fee,
        created_by=r.created_by,
        sla_response_due=sla_r,
        sla_resolution_due=sla_res,
    )
    db.add(ticket)
    db.flush()
    write_audit(db, ticket_id=ticket_id, actor_id=None, actor_label="System (recurring)", action="created")
    if r.assigned_to:
        create_notification(db, user_id=r.assigned_to, ticket_id=ticket_id, kind="assigned",
                            message=f"You were assigned ticket {ticket_id}: {r.title}")

    r.last_ticket_id = ticket_id
    plan_next_run(r, now)
    db.commit()
    logger.info("Recurring ticket fired: %s → %s", r.name, ticket_id)


async def recurring_invoice_loop():
    """Run every 5 minutes, generate invoices that are due."""
    while True:
        await asyncio.sleep(300)
        try:
            await _run_job("recurring_invoices", _fire_due_recurring_invoices)
        except Exception:
            logger.exception("Error in recurring invoice loop")


def _fire_due_recurring_invoices():
    from .database import SessionLocal
    from .models.models import RecurringInvoice

    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        due = db.query(RecurringInvoice).filter(
            RecurringInvoice.active == True,
            RecurringInvoice.next_run <= now,
        ).all()

        for r in due:
            rid, rname = r.id, r.name
            try:
                _fire_recurring_invoice(db, r, now)
                _record_recurring_success(db, r)
            except Exception as exc:
                db.rollback()
                logger.exception("Recurring invoice %s (%s) failed; skipping it this run", rid, rname)
                _record_recurring_failure(db, RecurringInvoice, rid, "invoice", rname, exc)


def _fire_recurring_invoice(db, r, now):
    """Create one invoice from recurring template `r`, move its next_run on, and email it if
    auto_send is set. The invoice is committed *before* the email goes out, so a mail failure can't
    cause the same invoice to be created again next run."""
    from .models.models import Invoice, InvoiceLine
    from .routers.invoices import _make_invoice_id, _compute_totals, _line_amount, _send_invoice_email, InvoiceLineIn
    from .audit import write_audit
    from .email import EmailError
    from .notifications import create_notification

    invoice_id = _make_invoice_id(db)
    today = office_today()
    month_label = today.strftime("%B %Y")
    lines = [
        InvoiceLineIn(
            description=l.description.replace("{month}", month_label),
            qty=float(l.qty),
            unit_price=float(l.unit_price),
        )
        for l in r.lines
    ]
    subtotal, tax_amount, total = _compute_totals(lines, float(r.tax_rate))
    invoice = Invoice(
        id=invoice_id,
        client_id=r.client_id,
        client_name=r.client_name,
        client_email=r.client_email,
        client_address=r.client_address,
        tax_rate=r.tax_rate,
        subtotal=subtotal,
        tax_amount=tax_amount,
        total=total,
        issue_date=today,
        due_date=today + timedelta(days=config.INVOICE_DUE_DAYS),
        notes=r.notes,
        created_by=r.created_by,
    )
    db.add(invoice)
    db.flush()
    for l in lines:
        db.add(InvoiceLine(
            invoice_id=invoice_id,
            description=l.description,
            qty=l.qty,
            unit_price=l.unit_price,
            amount=_line_amount(l),
        ))
    write_audit(db, invoice_id=invoice_id, actor_id=None, actor_label="System (recurring)", action="created")

    r.last_invoice_id = invoice_id
    plan_next_run(r, now)
    db.commit()

    if r.auto_send and r.client_email:
        db.refresh(invoice)
        try:
            _send_invoice_email(invoice, r.client_email, "", db)
        except EmailError as e:
            # The invoice exists, so this is not a failed run (retrying would bill the client twice).
            # It stays a Draft; tell whoever owns the schedule to send it.
            create_notification(db, user_id=r.created_by, ticket_id=None, kind="invoice_not_sent",
                                message=f"Recurring invoice {invoice_id} was created but not emailed: {e}"[:500])
        db.commit()
    logger.info("Recurring invoice fired: %s → %s (auto_send=%s)", r.name, invoice_id, r.auto_send)


async def sla_escalation_loop():
    """Run every 5 minutes, notify on tickets that have breached their SLA."""
    while True:
        await asyncio.sleep(300)
        try:
            await _run_job("sla_escalation", _check_sla_breaches)
        except Exception:
            logger.exception("Error in SLA escalation loop")


async def backup_loop():
    """Wake every BACKUP_CHECK_SECONDS and back up if one is *due*: no successful backup (scheduled
    or manual) within config.BACKUP_INTERVAL_HOURS, and no attempt in the last BACKUP_RETRY_MINUTES.

    "Due" is read from the BackupRun history rather than from an in-process timer, so a worker
    restart no longer pushes the next backup out by a full interval, and several workers can't each
    take their own backup. Skips the run entirely when the NAS isn't configured, rather than
    failing loudly every cycle."""

    while True:
        await asyncio.sleep(BACKUP_CHECK_SECONDS)
        if not (config.BACKUP_NAS_HOST and config.BACKUP_NAS_SHARE):
            continue
        try:
            await _run_job("backup", _run_scheduled_backup)
        except Exception:
            logger.exception("Error in backup loop")


def _fail_orphans_while_locked() -> int:
    """Mark "running" BackupRun rows as failed; returns how many. Only call while holding the
    "backup" lock (a running backup holds it for its whole duration, so with the lock in hand every
    "running" row is an orphan left by a process that crashed or restarted mid-backup — it would
    otherwise show "running" forever). SQLite has no cross-process lock, so there only rows older
    than STALE_BACKUP_HOURS count."""
    from . import database
    from .models.models import BackupRun

    now = datetime.now(timezone.utc)
    with database.SessionLocal() as db:
        q = db.query(BackupRun).filter(BackupRun.status == "running")
        if database.engine.dialect.name != "postgresql":
            q = q.filter(BackupRun.started_at < now - timedelta(hours=STALE_BACKUP_HOURS))
        n = q.update(
            {BackupRun.status: "failed", BackupRun.finished_at: now,
             BackupRun.error: "Interrupted: the server restarted or crashed while this backup was running."},
            synchronize_session=False,
        )
        db.commit()
    if n:
        logger.warning("Marked %d orphaned backup run(s) as failed", n)
    return n


def fail_orphaned_backup_runs() -> int:
    """Sweep orphaned "running" backups if no backup is actually in progress (we can take the lock).
    Called at startup and before a manual backup; returns how many were marked failed."""
    from .joblock import job_lock

    with job_lock("backup") as free:
        return _fail_orphans_while_locked() if free else 0


def _backup_due(db, now: datetime) -> bool:
    from sqlalchemy import func
    from .models.models import BackupRun

    def _aware(dt):
        return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)

    last_success = _aware(db.query(func.max(BackupRun.started_at)).filter(BackupRun.status == "success").scalar())
    last_attempt = _aware(db.query(func.max(BackupRun.started_at)).scalar())
    interval = timedelta(hours=config.BACKUP_INTERVAL_HOURS)
    if last_success is not None and now - last_success < interval:
        return False
    if last_attempt is not None and now - last_attempt < min(interval, timedelta(minutes=BACKUP_RETRY_MINUTES)):
        return False  # tried recently (still running, or just failed) — don't hammer the NAS
    return True


def _run_scheduled_backup():
    from .database import SessionLocal
    from .backup import run_backup
    from .models.models import BackupRun

    # We hold the "backup" lock here, so no other backup is running: anything still "running" is an orphan.
    _fail_orphans_while_locked()

    with SessionLocal() as db:
        if not _backup_due(db, datetime.now(timezone.utc)):
            return
        run = BackupRun(status="running", triggered_by="schedule")
        db.add(run)
        db.commit()
        db.refresh(run)

        result = run_backup()

        run.status = "success" if result.success else "failed"
        run.filename = result.filename
        run.size_bytes = result.size_bytes
        run.error = result.error
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        if result.success:
            logger.info("Scheduled backup succeeded: %s (%d bytes)", result.filename, result.size_bytes or 0)
        else:
            logger.error("Scheduled backup failed: %s", result.error)


def _check_sla_breaches():
    """Notify the assignee (or all admins, if unassigned) once for a late first answer
    and once for a late solution.

    A ticket is a candidate if it isn't paused (Awaiting Client/On Hold) and
    isn't already Resolved/Closed. `sla_response_notified_at` and
    `sla_breach_notified_at` guard against repeating a warning every 5 minutes;
    sla.py clears them when the deadlines move, so a reopened ticket can warn again.
    """
    from .database import SessionLocal
    from .models.models import Ticket, TicketStatus, User, UserRole
    from .notifications import create_notification

    now = datetime.now(timezone.utc)
    TERMINAL = (TicketStatus.resolved, TicketStatus.closed)

    with SessionLocal() as db:
        candidates = db.query(Ticket).filter(
            Ticket.sla_paused_at.is_(None),
            Ticket.status.notin_(TERMINAL),
        ).all()

        late = []
        for t in candidates:
            solution = t.sla_breach_notified_at is None and t.sla_resolution_due and as_utc(t.sla_resolution_due) < now
            answer = (t.sla_response_notified_at is None and t.first_response_at is None
                      and t.sla_response_due and as_utc(t.sla_response_due) < now)
            if solution or answer:
                late.append((t, solution))
        if not late:
            return

        admin_ids = [u.id for u in db.query(User.id).filter(User.role == UserRole.admin, User.active == True).all()]

        notified = 0
        for t, solution in late:
            tid = t.id
            try:
                message = (f"SLA breached on ticket {t.id}: {t.title}" if solution
                           else f"SLA: ticket {t.id} still has no first answer: {t.title}")
                recipients = [t.assigned_to] if t.assigned_to else admin_ids
                for uid in recipients:
                    create_notification(db, user_id=uid, ticket_id=t.id, kind="sla_breach", message=message)
                t.sla_response_notified_at = t.sla_response_notified_at or now
                if solution:
                    t.sla_breach_notified_at = now
                db.commit()   # per ticket: one failure can't undo (or block) the others' notifications
                notified += 1
            except Exception:
                db.rollback()
                logger.exception("SLA escalation failed for ticket %s; will retry next run", tid)
        logger.info("SLA escalation: notified on %d of %d breached ticket(s)", notified, len(late))
