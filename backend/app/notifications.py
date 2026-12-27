from typing import Optional

from sqlalchemy.orm import Session

from . import config
from .models.models import Notification, User, UserRole

MAX_MESSAGE = Notification.message.type.length


def create_notification(db: Session, *, user_id: int, ticket_id: Optional[str] = None, kind: str, message: str):
    # No-op regardless of caller when the feature is disabled — every write
    # site across tickets.py/comments.py/appointments.py/inbound_email.py
    # funnels through here, so this is the single gate.
    if not config.FEATURE_NOTIFICATIONS:
        return
    if len(message) > MAX_MESSAGE:   # a long ticket title must not make the whole request fail
        message = message[:MAX_MESSAGE - 1] + "…"
    db.add(Notification(user_id=user_id, ticket_id=ticket_id, kind=kind, message=message))


def notify_admins(db: Session, *, ticket_id: Optional[str] = None, kind: str, message: str) -> None:
    for (uid,) in db.query(User.id).filter(User.role == UserRole.admin, User.active == True).all():  # noqa: E712
        create_notification(db, user_id=uid, ticket_id=ticket_id, kind=kind, message=message)
