"""SLA deadlines and the clock behind them.

The clock stops while a ticket waits for the client, is on hold, or is finished. When it starts again
both deadlines move out by the time it stood still. Every status change must go through
`change_status`, so the clock is never forgotten.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from . import config
from .timeutil import as_utc, office_zone

# Response hours, Resolution hours
SLA_HOURS = {
    "Urgent": (1,   4),
    "High":   (4,   8),
    "Medium": (8,  24),
    "Low":    (24, 72),
}

# Per-client SLA tier multipliers applied to SLA_HOURS above. Gold is tighter
# (faster deadlines), bronze is looser — silver is a passthrough alias for the
# global table so "no tier" and "silver tier" behave identically. Only takes
# effect when FEATURE_SLA_TIERS is enabled; ignored (falls back to the global
# table) otherwise.
SLA_TIER_MULTIPLIERS = {
    "gold":   0.5,
    "silver": 1.0,
    "bronze": 1.5,
}

PAUSED = {"Awaiting Client", "On Hold"}
FINISHED = {"Resolved", "Closed"}


def _value(v):
    return getattr(v, "value", v)


def add_business_hours(dt: datetime, hours: float) -> datetime:
    """Advance dt by `hours`, skipping Saturday and Sunday as they fall in the office."""
    remaining = timedelta(hours=hours)
    current = as_utc(dt).astimezone(office_zone())
    while remaining > timedelta(0):
        midnight = current.replace(hour=0, minute=0, second=0, microsecond=0)
        if current.weekday() >= 5:
            current = midnight + timedelta(days=7 - current.weekday())   # Monday 00:00
            continue
        weekend = midnight + timedelta(days=5 - current.weekday())       # Saturday 00:00
        # Clocks change on a Sunday, never inside a working week, so wall-clock arithmetic is exact here.
        step = min(remaining, weekend - current)
        current += step
        remaining -= step
    return current.astimezone(timezone.utc)


def deadlines(priority: str, from_dt: datetime, tier: Optional[str] = None) -> tuple[datetime, datetime]:
    response_h, resolution_h = SLA_HOURS.get(priority, (8, 24))
    if tier and config.FEATURE_SLA_TIERS:
        mult = SLA_TIER_MULTIPLIERS.get(tier, 1.0)
        response_h *= mult
        resolution_h *= mult
    if priority == "Urgent":
        start = as_utc(from_dt)
        return start + timedelta(hours=response_h), start + timedelta(hours=resolution_h)
    return add_business_hours(from_dt, response_h), add_business_hours(from_dt, resolution_h)


def client_tier(db: Session, client_id: Optional[int]) -> Optional[str]:
    if not client_id or not config.FEATURE_SLA_TIERS:
        return None
    from .models.models import Client
    row = db.query(Client.sla_tier).filter(Client.id == client_id).first()
    return _value(row[0]) or None if row else None


def recompute(db: Session, ticket, *, now: Optional[datetime] = None) -> None:
    """Deadlines after a change of priority or client: from the creation time, plus all the time the
    clock has stood still so far. A pause that is still running is added when it ends."""
    tier = client_tier(db, ticket.client_id)
    response, resolution = deadlines(_value(ticket.priority), ticket.created_at, tier)
    stopped = timedelta(seconds=ticket.sla_paused_seconds or 0)
    ticket.sla_response_due = response + stopped
    ticket.sla_resolution_due = resolution + stopped
    ticket.sla_response_notified_at = None
    ticket.sla_breach_notified_at = None


def _restart_clock(ticket, stopped_at: Optional[datetime], now: datetime) -> None:
    if stopped_at is None:
        return
    elapsed = max(now - as_utc(stopped_at), timedelta(0))
    if ticket.sla_response_due:
        ticket.sla_response_due = as_utc(ticket.sla_response_due) + elapsed
    if ticket.sla_resolution_due:
        ticket.sla_resolution_due = as_utc(ticket.sla_resolution_due) + elapsed
    ticket.sla_paused_seconds = (ticket.sla_paused_seconds or 0) + int(elapsed.total_seconds())


def change_status(ticket, new_status, now: Optional[datetime] = None) -> None:
    """Set a ticket's status and keep its SLA clock right."""
    now = now or datetime.now(timezone.utc)
    old, new = _value(ticket.status), _value(new_status)
    if old in PAUSED and new not in PAUSED:
        _restart_clock(ticket, ticket.sla_paused_at, now)
        ticket.sla_paused_at = None
    elif old in FINISHED and new not in FINISHED:
        _restart_clock(ticket, ticket.resolved_at, now)
        ticket.sla_paused_at = None
    if new in PAUSED and old not in PAUSED:
        ticket.sla_paused_at = now
    if old in PAUSED | FINISHED and new not in PAUSED | FINISHED:
        # The deadlines moved, so an earlier warning no longer counts: warn again if they pass again.
        ticket.sla_response_notified_at = None
        ticket.sla_breach_notified_at = None
    ticket.status = new_status


def mark_answered(ticket, now: Optional[datetime] = None) -> None:
    """Remember the first answer; it settles the response deadline."""
    if ticket.first_response_at is None:
        ticket.first_response_at = now or datetime.now(timezone.utc)
