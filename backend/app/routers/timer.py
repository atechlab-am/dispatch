from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..timeutil import UtcDatetime, office_today
from .. import config
from ..database import get_db
from ..models.models import Ticket, HourLog, User, ClientType
from ..schemas import Amount
from ..security import get_current_user

router = APIRouter(prefix="/tickets/{ticket_id}/timer", tags=["timer"])

DEFAULT_RATES = {ClientType.residential: 85, ClientType.business: 110}


class TimerStartIn(BaseModel):
    rate: Optional[Amount] = None
    description: str = ""


class TimerOut(BaseModel):
    id: int
    ticket_id: str
    started_at: UtcDatetime
    ended_at: Optional[UtcDatetime] = None
    is_running: bool
    hours: float
    rate: float
    description: str

    model_config = {"from_attributes": True}


def _get_ticket_or_404(ticket_id: str, db: Session) -> Ticket:
    t = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return t


@router.post("", response_model=TimerOut, status_code=status.HTTP_201_CREATED)
def start_timer(
    ticket_id: str,
    body: TimerStartIn,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if not config.FEATURE_TIMER:
        raise HTTPException(status_code=503, detail="This feature is disabled")
    ticket = _get_ticket_or_404(ticket_id, db)
    existing = db.query(HourLog).filter(HourLog.ticket_id == ticket_id, HourLog.is_running == True).first()
    if existing:
        raise HTTPException(status_code=409, detail="A timer is already running on this ticket")

    rate = body.rate if body.rate is not None else DEFAULT_RATES.get(ticket.client_type, 110)
    now = datetime.now(timezone.utc)
    log = HourLog(
        ticket_id=ticket_id,
        date=office_today(),
        hours=0,
        rate=rate,
        description=body.description,
        started_at=now,
        is_running=True,
    )
    db.add(log)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A timer is already running on this ticket")
    db.refresh(log)
    return log


@router.post("/stop", response_model=TimerOut)
def stop_timer(
    ticket_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if not config.FEATURE_TIMER:
        raise HTTPException(status_code=503, detail="This feature is disabled")
    _get_ticket_or_404(ticket_id, db)
    logs = db.query(HourLog).filter(HourLog.ticket_id == ticket_id, HourLog.is_running == True).all()
    if not logs:
        raise HTTPException(status_code=404, detail="No running timer on this ticket")

    now = datetime.now(timezone.utc)
    for log in logs:
        started_at = log.started_at.replace(tzinfo=timezone.utc) if log.started_at.tzinfo is None else log.started_at
        elapsed_seconds = (now - started_at).total_seconds()
        elapsed_hours = elapsed_seconds / 3600
        log.ended_at = now
        # hours is Numeric(6,2), so anything under ~36s rounds to 0.00 — bill any
        # nonzero timer run at least the smallest representable unit instead of
        # silently logging a free $0.00 line item.
        log.hours = max(round(elapsed_hours, 2), 0.01) if elapsed_seconds > 0 else 0
        log.is_running = False
    db.commit()
    db.refresh(logs[0])
    return logs[0]


@router.get("/active", response_model=Optional[TimerOut])
def get_active_timer(
    ticket_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if not config.FEATURE_TIMER:
        raise HTTPException(status_code=503, detail="This feature is disabled")
    _get_ticket_or_404(ticket_id, db)
    return db.query(HourLog).filter(HourLog.ticket_id == ticket_id, HourLog.is_running == True).first()
