from typing import Optional

from sqlalchemy.orm import Session

from . import config
from .apikeys import current_api_key_name
from .models.models import AuditLog, User


def actor_of(current_user: Optional[User]) -> tuple[Optional[int], str]:
    if current_user is None:
        return None, "System"
    return current_user.id, current_user.name


def write_audit(
    db: Session,
    *,
    ticket_id: Optional[str] = None,
    invoice_id: Optional[str] = None,
    actor_id: Optional[int],
    actor_label: str,
    action: str,
    field: Optional[str] = None,
    old_value: Optional[str] = None,
    new_value: Optional[str] = None,
):
    # No-op regardless of caller when the feature is disabled — every write
    # site across tickets.py/invoices.py/appointments.py/inbound_email.py/
    # tasks.py funnels through here, so this is the single gate.
    if not config.FEATURE_AUDIT_LOG:
        return
    # A change made through an API key says so in the trail, whichever router wrote it.
    key_name = current_api_key_name()
    if key_name and actor_id is not None:
        actor_label = f"{actor_label} (API key: {key_name})"[:255]
    db.add(AuditLog(
        ticket_id=ticket_id,
        invoice_id=invoice_id,
        actor_id=actor_id,
        actor_label=actor_label,
        action=action,
        field=field,
        old_value=old_value,
        new_value=new_value,
    ))
