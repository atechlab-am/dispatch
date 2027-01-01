from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Optional

from ..database import get_db
from ..models.models import Ticket, TicketStatus, User, Quote, QuoteStatus, ACTIVE_TICKET_STATUSES, Lead, LeadStage, UserRole, HiddenDuplicate
from ..schemas import TicketListItem
from ..routers.leads import LeadOut
from ..security import get_current_user, require_admin
from ..duplicates import find_duplicates
from .. import config

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

ACTIVE_STATUSES = ACTIVE_TICKET_STATUSES


class StatCard(BaseModel):
    label: str
    value: int
    color: str = "blue"


class FunnelStage(BaseModel):
    label: str
    count: int


class PipelineStage(BaseModel):
    label: str
    stage: str
    count: int


class DuplicateRecord(BaseModel):
    type: str  # client | lead | material
    id: int
    name: str
    detail: str = ""  # the contact's company, or the material's category


class DuplicateGroup(BaseModel):
    key: str
    hidden: bool = False  # marked "Not a duplicate"; only admins get these
    matched_on: list[str]  # name | email | phone | website
    records: list[DuplicateRecord]


class DashboardOut(BaseModel):
    stats: list[StatCard]
    funnel: list[FunnelStage]  # Quote -> Ticket -> Invoice workflow stage counts
    my_active: list[TicketListItem]  # active tickets assigned to me
    sla_urgent: list[TicketListItem]  # breached or < 2h left on resolution
    recent_open: list[TicketListItem]  # newest active tickets not assigned to me
    # Counts over ALL tickets (not just the capped lists above) so the charts are accurate.
    priority_counts: dict[str, int] = {}  # active tickets by priority
    status_counts: dict[str, int] = {}  # every ticket by status
    # IDs behind the SLA stat cards, so a click-through shows exactly what the card counted
    # (the server excludes paused SLA clocks; the browser can't tell).
    sla_breached_ids: list[str] = []
    sla_warning_ids: list[str] = []
    lead_stats: list[StatCard] = []
    lead_pipeline: list[PipelineStage] = []  # count per LeadStage, in pipeline order
    leads_follow_up: list[LeadOut] = []  # follow_up_scheduled leads, overdue first then soonest-due
    duplicates: list[DuplicateGroup] = []  # records that look like they were entered twice


@router.get("", response_model=DashboardOut)
def get_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    now = datetime.now(timezone.utc)
    sla_warn_threshold = now + timedelta(hours=2)

    # Counts come from SQL; only the active tickets (the ones the cards list) are loaded.
    status_counts = {s.value: 0 for s in TicketStatus}
    for status_value, n in db.query(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status).all():
        key = getattr(status_value, "value", status_value)
        if key in status_counts:
            status_counts[key] = n
    total_tickets = sum(status_counts.values())
    closed_count = status_counts["Resolved"] + status_counts["Closed"]

    active = db.query(Ticket).filter(Ticket.status.in_(list(ACTIVE_STATUSES))).all()
    urgent = [t for t in active if t.priority == "Urgent"]
    breached = [
        t for t in active
        if t.sla_resolution_due and t.sla_paused_at is None
        and t.sla_resolution_due.replace(tzinfo=timezone.utc) < now
    ]
    sla_warning = [
        t for t in active
        if t.sla_resolution_due and t.sla_paused_at is None
        and now <= t.sla_resolution_due.replace(tzinfo=timezone.utc) <= sla_warn_threshold
    ]

    stats = [
        StatCard(label="Total Tickets", value=total_tickets, color="blue"),
        StatCard(label="Active", value=len(active), color="blue"),
        StatCard(label="Resolved / Closed", value=closed_count, color="green"),
        StatCard(label="Urgent", value=len(urgent), color="red"),
        StatCard(label="SLA Breached", value=len(breached), color="red"),
        StatCard(label="SLA Warning (< 2h)", value=len(sla_warning), color="amber"),
    ]

    my_active = sorted(
        [t for t in active if t.assigned_to == current_user.id],
        key=lambda t: (
            {"Urgent": 0, "High": 1, "Medium": 2, "Low": 3}.get(t.priority, 9),
            t.created_at,
        ),
    )

    sla_urgent_set = {t.id for t in breached} | {t.id for t in sla_warning}
    sla_urgent_tickets = sorted(
        [t for t in active if t.id in sla_urgent_set],
        key=lambda t: t.sla_resolution_due or now,
    )

    recent_open = sorted(
        [t for t in active if t.assigned_to != current_user.id],
        key=lambda t: t.created_at,
        reverse=True,
    )[:10]

    priority_counts = {p: 0 for p in ("Urgent", "High", "Medium", "Low")}
    for t in active:
        if t.priority in priority_counts:
            priority_counts[t.priority] += 1

    funnel: list[FunnelStage] = []
    if config.FEATURE_QUOTES:
        funnel = [
            FunnelStage(label="Quotes Approved", count=db.query(Quote).filter(Quote.status == QuoteStatus.approved).count()),
            FunnelStage(label="Tickets Created", count=db.query(Quote).filter(Quote.ticket_id.isnot(None)).count()),
            FunnelStage(label="Invoices Converted", count=db.query(Quote).filter(Quote.converted_invoice_id.isnot(None)).count()),
        ]

    lead_stats: list[StatCard] = []
    lead_pipeline: list[PipelineStage] = []
    leads_follow_up: list[Lead] = []
    if config.FEATURE_LEADS:
        counts = {s: 0 for s in LeadStage}
        for stage, n in db.query(Lead.stage, func.count(Lead.id)).group_by(Lead.stage).all():
            counts[stage if isinstance(stage, LeadStage) else LeadStage(stage)] = n
        total_leads = sum(counts.values())
        won_n, lost_n = counts[LeadStage.won], counts[LeadStage.lost]

        lead_stats = [
            StatCard(label="Total Leads", value=total_leads, color="blue"),
            StatCard(label="Active Leads", value=total_leads - won_n - lost_n, color="blue"),
            StatCard(label="Won", value=won_n, color="green"),
            StatCard(label="Lost", value=lost_n, color="red"),
        ]

        pipeline_order = [LeadStage.new, LeadStage.contacted, LeadStage.qualified, LeadStage.proposal, LeadStage.won, LeadStage.lost]
        pipeline_labels = {
            LeadStage.new: "New", LeadStage.contacted: "Contacted", LeadStage.qualified: "Qualified",
            LeadStage.proposal: "Proposal", LeadStage.won: "Won", LeadStage.lost: "Lost",
        }
        lead_pipeline = [PipelineStage(label=pipeline_labels[s], stage=s.value, count=counts[s]) for s in pipeline_order]

        # Overdue follow-ups first (oldest due date first), then upcoming ones soonest-first.
        today = now.date()
        due_leads = db.query(Lead).filter(Lead.follow_up_scheduled.is_(True), Lead.follow_up_date.isnot(None)).all()
        leads_follow_up = sorted(due_leads, key=lambda l: (l.follow_up_date >= today, l.follow_up_date))[:10]

    # Only admins can change the materials list, and hide or bring back a warning
    is_admin = current_user.role == UserRole.admin
    hidden_keys = {key for (key,) in db.query(HiddenDuplicate.key)}
    duplicates = [{**g, "hidden": g["key"] in hidden_keys} for g in find_duplicates(db, include_materials=is_admin)]

    return DashboardOut(
        stats=stats,
        funnel=funnel,
        my_active=my_active,
        sla_urgent=sla_urgent_tickets,
        recent_open=recent_open,
        priority_counts=priority_counts,
        status_counts=status_counts,
        sla_breached_ids=[t.id for t in breached],
        sla_warning_ids=[t.id for t in sla_warning],
        lead_stats=lead_stats,
        lead_pipeline=lead_pipeline,
        leads_follow_up=leads_follow_up,
        duplicates=[g for g in duplicates if is_admin or not g["hidden"]],
    )


@router.put("/duplicates/hidden/{key}", status_code=204)
def hide_duplicate(key: str, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Mark a duplicate warning as "Not a duplicate", for everyone."""
    if all(g["key"] != key for g in find_duplicates(db, include_materials=True)):
        raise HTTPException(status_code=404, detail="This warning has changed. Refresh the dashboard.")
    try:
        db.merge(HiddenDuplicate(key=key))
        db.commit()
    except IntegrityError:   # hidden by someone else at the same moment
        db.rollback()


@router.delete("/duplicates/hidden/{key}", status_code=204)
def show_duplicate_again(key: str, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    db.query(HiddenDuplicate).filter(HiddenDuplicate.key == key).delete()
    db.commit()
