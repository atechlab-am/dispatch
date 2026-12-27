import csv
import io
import shutil
from pathlib import Path
from datetime import datetime, date, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from .. import config
from ..billing import ticket_subtotals, ticket_total
from ..database import get_db
from .. import csvutil
from ..ids import next_id
from ..models.models import User, Ticket, ServiceLine, HourLog, TicketMaterial, TicketStatus, ACTIVE_TICKET_STATUSES
from ..schemas import TicketIn, TicketUpdate, TicketOut, TicketsPage, TicketListItem
from ..security import get_current_user, require_admin
from .. import email as mailer
from ..audit import write_audit, actor_of
from ..ticket_revision import ticket_revision
from ..notifications import create_notification
from ..refs import check_refs, known_material_ids
from ..sla import (
    PAUSED, add_business_hours as _add_business_hours, change_status, client_tier as _client_sla_tier,
    deadlines as _sla_deadlines, mark_answered, recompute as recompute_sla,
)

from ..sqlutil import contains

router = APIRouter(prefix="/tickets", tags=["tickets"])

def _make_ticket_id(db: Session) -> str:
    return next_id(db, Ticket, "TKT")


def _apply_service_lines(ticket: Ticket, lines: list, db: Session):
    for sl in lines:
        db.add(ServiceLine(
            ticket_id=ticket.id,
            service_id=sl.service_id,
            name=sl.name,
            type=sl.type,
            rate=sl.rate,
            base=sl.base,
            per_unit=sl.per_unit,
            per_unit_label=sl.per_unit_label,
            unit_label=sl.unit_label,
            qty=sl.qty,
            extra_qty=sl.extra_qty,
        ))


def _apply_hour_logs(ticket: Ticket, logs: list, db: Session):
    for hl in logs:
        db.add(HourLog(
            ticket_id=ticket.id,
            date=hl.date,
            hours=hl.hours,
            rate=hl.rate,
            description=hl.description,
        ))


def _apply_materials_used(ticket: Ticket, items: list, db: Session):
    # A material deleted from the catalogue meanwhile: the line keeps its own name and price.
    known = known_material_ids(db, [m.material_id for m in items])
    for m in items:
        db.add(TicketMaterial(
            ticket_id=ticket.id,
            material_id=m.material_id if m.material_id in known else None,
            name=m.name,
            unit_price=m.unit_price,
            qty=m.qty,
        ))


def _ticket_total(ticket: Ticket) -> float:
    return float(ticket_total(ticket))


@router.get("/export")
def export_tickets(
    status_filter: Optional[str] = Query(None, alias="status"),
    priority: Optional[str] = Query(None),
    client_name: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    fmt: str = Query("csv"),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = db.query(Ticket)
    if status_filter and status_filter != "All":
        if status_filter == "Active":
            q = q.filter(Ticket.status.in_(ACTIVE_TICKET_STATUSES))
        else:
            q = q.filter(Ticket.status == status_filter)
    if priority and priority != "All":
        q = q.filter(Ticket.priority == priority)
    if client_name:
        q = q.filter(contains(Ticket.client_name, client_name))
    if date_from:
        q = q.filter(Ticket.created_at >= datetime(date_from.year, date_from.month, date_from.day, tzinfo=timezone.utc))
    if date_to:
        # Include the whole of date_to by using the start of the next day as an
        # exclusive upper bound. Add via timedelta so month/year roll over correctly
        # (date_to.day + 1 would crash on the last day of a month).
        next_day = date_to + timedelta(days=1)
        q = q.filter(Ticket.created_at < datetime(next_day.year, next_day.month, next_day.day, tzinfo=timezone.utc))

    tickets = q.order_by(Ticket.created_at.desc()).all()

    output = io.StringIO()
    writer = csvutil.writer(output)
    writer.writerow([
        "Ticket ID", "Type", "Status", "Priority", "Client Type",
        "Client Name", "Client Email", "Client Phone",
        "Title", "Travel Fee", "Services Total", "Labour Total", "Materials Total", "Grand Total",
        "SLA Response Due", "SLA Resolution Due",
        "Created At", "Updated At",
    ])
    for t in tickets:
        sums = ticket_subtotals(t)
        writer.writerow([
            t.id,
            t.ticket_type.value if hasattr(t.ticket_type, "value") else t.ticket_type,
            t.status.value if hasattr(t.status, "value") else t.status,
            t.priority.value if hasattr(t.priority, "value") else t.priority,
            t.client_type.value if hasattr(t.client_type, "value") else t.client_type,
            t.client_name,
            t.client_email,
            t.client_phone,
            t.title,
            sums["travel"],
            sums["service"],
            sums["labour"],
            sums["material"],
            sums["total"],
            t.sla_response_due.isoformat() if t.sla_response_due else "",
            t.sla_resolution_due.isoformat() if t.sla_resolution_due else "",
            t.created_at.isoformat() if t.created_at else "",
            t.updated_at.isoformat() if t.updated_at else "",
        ])

    output.seek(0)
    filename = f"tickets_export_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("", response_model=TicketsPage)
def list_tickets(
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    assigned_to: Optional[int] = Query(None),
    has_appointment: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Ticket)

    if status_filter and status_filter != "All":
        if status_filter == "Active":
            q = q.filter(Ticket.status.in_(ACTIVE_TICKET_STATUSES))
        else:
            q = q.filter(Ticket.status == status_filter)

    if assigned_to:
        q = q.filter(Ticket.assigned_to == assigned_to)

    if search:
        q = q.filter(or_(
            contains(Ticket.client_name, search),
            contains(Ticket.title, search),
            contains(Ticket.id, search),
        ))

    # Ignored (not a hard error) when scheduling is disabled, since ticket listing
    # itself must keep working regardless of this unrelated optional param.
    if has_appointment is not None and config.FEATURE_SCHEDULING:
        from ..models.models import Appointment
        appt_ticket_ids = db.query(Appointment.ticket_id).filter(Appointment.ticket_id.isnot(None)).distinct()
        if has_appointment:
            q = q.filter(Ticket.id.in_(appt_ticket_ids))
        else:
            # "Needs scheduling" too — a ticket flagged as not needing a visit
            # (e.g. remote work with no call required) shouldn't linger in the
            # Schedule tab's Unscheduled Tickets sidebar forever.
            q = q.filter(Ticket.id.notin_(appt_ticket_ids), Ticket.needs_scheduling.is_(True))

    total = q.count()
    items = (
        q.options(
            selectinload(Ticket.service_lines),
            selectinload(Ticket.hour_logs),
            selectinload(Ticket.materials_used),
        )
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())  # id: stable pages for equal times
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # TicketListItem doesn't carry the raw service_lines/hour_logs/materials_used
    # arrays (too heavy for a paginated list), so the dollar total the ticket
    # list/board view displays has to be precomputed here instead — otherwise
    # the frontend's own total-from-arrays math silently sees empty arrays and
    # renders $0 regardless of what's actually logged on the ticket.
    out_items = []
    for t in items:
        item = TicketListItem.model_validate(t)
        item.grand_total = _ticket_total(t)
        out_items.append(item)

    return TicketsPage(items=out_items, total=total, page=page, page_size=page_size)


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED)
def create_ticket(
    body: TicketIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    check_refs(db, client_id=body.client_id, user_id=body.assigned_to)
    ticket_id = _make_ticket_id(db)
    now = datetime.now(timezone.utc)
    tier = _client_sla_tier(db, body.client_id)
    sla_response, sla_resolution = _sla_deadlines(body.priority.value, now, tier)
    ticket = Ticket(
        id=ticket_id,
        client_id=body.client_id,
        assigned_to=body.assigned_to,
        ticket_type=body.ticket_type,
        status=body.status,
        priority=body.priority,
        client_type=body.client_type,
        client_name=body.client_name,
        client_email=body.client_email,
        client_phone=body.client_phone,
        client_address=body.client_address,
        title=body.title,
        description=body.description,
        internal_notes=body.internal_notes,
        travel_fee=body.travel_fee,
        work_location=body.work_location,
        needs_scheduling=body.needs_scheduling,
        created_by=current_user.id,
        sla_response_due=sla_response,
        sla_resolution_due=sla_resolution,
        sla_paused_at=now if body.status.value in PAUSED else None,
        first_response_at=now if body.status.value != "Open" else None,
    )
    db.add(ticket)
    db.flush()

    _apply_service_lines(ticket, body.service_lines, db)
    _apply_hour_logs(ticket, body.hour_logs, db)
    _apply_materials_used(ticket, body.materials_used, db)

    actor_id, actor_label = actor_of(current_user)
    write_audit(db, ticket_id=ticket.id, actor_id=actor_id, actor_label=actor_label, action="created")
    if body.assigned_to:
        create_notification(
            db, user_id=body.assigned_to, ticket_id=ticket.id, kind="assigned",
            message=f"You were assigned ticket {ticket.id}: {body.title}",
        )

    db.commit()
    db.refresh(ticket)

    assignee_email = ""
    if body.assigned_to:
        assignee = db.query(User).filter(User.id == body.assigned_to).first()
        assignee_email = assignee.email if assignee else ""
    mailer.notify_ticket_created(
        db,
        ticket_id=ticket_id,
        title=body.title,
        priority=body.priority.value,
        client_email=body.client_email,
        client_name=body.client_name,
        assignee_email=assignee_email,
    )

    return ticket


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(
    ticket_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket


@router.put("/{ticket_id}", response_model=TicketOut)
def update_ticket(
    ticket_id: str,
    body: TicketUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Locked until commit, so two saves at the same moment can't both pass the revision check.
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).with_for_update(key_share=True).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    # A body equal to what is stored is a repeat of a save whose answer got lost, not a conflict.
    if body.expected_revision and ticket.revision not in (body.expected_revision, ticket_revision(body)):
        raise HTTPException(status_code=409, detail="This ticket was changed after you opened it")

    # Only new values are checked, so a ticket with an old reference can still be saved.
    check_refs(
        db, client_id=body.client_id if body.client_id != ticket.client_id else None,
        user_id=body.assigned_to if body.assigned_to != ticket.assigned_to else None,
    )
    prev_status = ticket.status.value if hasattr(ticket.status, "value") else ticket.status
    new_status = body.status.value if hasattr(body.status, "value") else body.status
    priority_changed = ticket.priority != body.priority
    now = datetime.now(timezone.utc)

    # Snapshot auditable fields before they're overwritten below.
    audit_old = {
        "status": prev_status,
        "priority": ticket.priority.value if hasattr(ticket.priority, "value") else ticket.priority,
        "assigned_to": ticket.assigned_to,
        "client_id": ticket.client_id,
        "title": ticket.title,
        "description": ticket.description,
        "internal_notes": ticket.internal_notes,
        "travel_fee": ticket.travel_fee.value if hasattr(ticket.travel_fee, "value") else ticket.travel_fee,
    }
    audit_old_total = _ticket_total(ticket)

    change_status(ticket, body.status, now)
    if prev_status == "Open" and new_status != "Open":
        mark_answered(ticket, now)   # someone picked it up

    ticket.client_id = body.client_id
    ticket.assigned_to = body.assigned_to
    ticket.ticket_type = body.ticket_type
    ticket.priority = body.priority
    ticket.client_type = body.client_type
    ticket.client_name = body.client_name
    ticket.client_email = body.client_email
    ticket.client_phone = body.client_phone
    ticket.client_address = body.client_address
    ticket.title = body.title
    ticket.description = body.description
    ticket.internal_notes = body.internal_notes
    ticket.travel_fee = body.travel_fee
    ticket.work_location = body.work_location
    ticket.needs_scheduling = body.needs_scheduling
    ticket.updated_at = now
    if priority_changed or ticket.sla_response_due is None or (
        audit_old["client_id"] != body.client_id
        and _client_sla_tier(db, audit_old["client_id"]) != _client_sla_tier(db, body.client_id)
    ):
        recompute_sla(db, ticket)

    # Replace child rows. Hour logs are only deleted/recreated for manual entries
    # (started_at is null) — timer-originated rows are owned by the timer endpoints
    # and must survive a ticket save, otherwise a running/completed timer would be
    # silently wiped out by the next autosave.
    db.query(ServiceLine).filter(ServiceLine.ticket_id == ticket_id).delete()
    db.query(HourLog).filter(
        HourLog.ticket_id == ticket_id,
        HourLog.started_at.is_(None),
    ).delete()
    db.query(TicketMaterial).filter(TicketMaterial.ticket_id == ticket_id).delete()
    db.flush()

    _apply_service_lines(ticket, body.service_lines, db)
    _apply_hour_logs(ticket, body.hour_logs, db)
    _apply_materials_used(ticket, body.materials_used, db)
    db.flush()
    db.expire(ticket, ["service_lines", "hour_logs", "materials_used"])

    actor_id, actor_label = actor_of(current_user)
    audit_new = {
        "status": ticket.status.value if hasattr(ticket.status, "value") else ticket.status,
        "priority": ticket.priority.value if hasattr(ticket.priority, "value") else ticket.priority,
        "assigned_to": ticket.assigned_to,
        "client_id": ticket.client_id,
        "title": ticket.title,
        "description": ticket.description,
        "internal_notes": ticket.internal_notes,
        "travel_fee": ticket.travel_fee.value if hasattr(ticket.travel_fee, "value") else ticket.travel_fee,
    }
    dedicated_actions = {"status": "status_changed", "assigned_to": "assignee_changed"}
    for field_name, old_value in audit_old.items():
        new_value = audit_new[field_name]
        if old_value != new_value:
            write_audit(
                db, ticket_id=ticket.id, actor_id=actor_id, actor_label=actor_label,
                action=dedicated_actions.get(field_name, "field_changed"),
                field=field_name, old_value=str(old_value), new_value=str(new_value),
            )
    audit_new_total = _ticket_total(ticket)
    if audit_new_total != audit_old_total:
        write_audit(
            db, ticket_id=ticket.id, actor_id=actor_id, actor_label=actor_label,
            action="price_changed", field="price",
            old_value=str(audit_old_total), new_value=str(audit_new_total),
        )

    # In-app notifications — independent of the email path above, which only fires
    # on status change. Reassignment notifies regardless of whether status also
    # changed, closing a gap the email flow has always had.
    if audit_old["assigned_to"] != ticket.assigned_to and ticket.assigned_to:
        create_notification(
            db, user_id=ticket.assigned_to, ticket_id=ticket.id, kind="reassigned",
            message=f"Ticket {ticket.id} was reassigned to you: {ticket.title}",
        )
    if audit_old["status"] != audit_new["status"] and ticket.assigned_to:
        create_notification(
            db, user_id=ticket.assigned_to, ticket_id=ticket.id, kind="status_changed",
            message=f"Ticket {ticket.id} status changed to {audit_new['status']}: {ticket.title}",
        )

    db.commit()
    db.refresh(ticket)

    assignee_email = ""
    if body.assigned_to:
        assignee = db.query(User).filter(User.id == body.assigned_to).first()
        assignee_email = assignee.email if assignee else ""
    new_status = body.status.value if hasattr(body.status, "value") else body.status
    mailer.notify_ticket_updated(
        db,
        ticket_id=ticket_id,
        title=body.title,
        status=new_status,
        priority=body.priority.value if hasattr(body.priority, "value") else body.priority,
        client_email=body.client_email,
        assignee_email=assignee_email,
        prev_status=prev_status,
    )

    return ticket


@router.delete("/{ticket_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ticket(
    ticket_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    db.delete(ticket)
    db.commit()
    # The attachment rows are gone (cascade); remove the files too so deleted tickets don't leave
    # uploads on disk forever. The ID came from a row we just matched, so it is a plain TKT-… string.
    shutil.rmtree(Path(config.UPLOAD_DIR) / ticket_id, ignore_errors=True)
