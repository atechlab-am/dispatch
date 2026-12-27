"""Inbound email webhook (email-to-ticket).

Deliberately its own router with zero auth dependency, same shape as
routers/payments.py's Stripe webhook — the only other endpoint in the app
with no auth. A shared secret embedded in the URL path is the sole gate
(Postmark's inbound webhook offers no signature verification the way Stripe
does): a wrong or missing secret 404s rather than 401/403, so the endpoint's
existence isn't even confirmable to someone probing the URL.
"""
import hmac
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.orm import Session

from .. import config
from ..database import get_db
from ..models.models import Client, Ticket, TicketComment, TicketStatus, ClientType, TicketPriority
from ..audit import write_audit
from ..notifications import create_notification, notify_admins
from ..sla import change_status
from .tickets import _client_sla_tier, _make_ticket_id, _sla_deadlines

router = APIRouter(prefix="/inbound-email", tags=["inbound-email"])
logger = logging.getLogger(__name__)

TICKET_ID_RE = re.compile(r"\[(TKT-\d{4}-\d{5})\]")
FROM_HEADER_RE = re.compile(r"<([^>]+)>")

MAX_PAYLOAD_BYTES = 2 * 1024 * 1024   # Postmark caps inbound at 35 MB; text we keep is far smaller
MAX_BODY_CHARS = 50_000
MAX_NEW_TICKETS_PER_SENDER_PER_HOUR = 10
MAX_INBOUND_COMMENTS_PER_TICKET_PER_HOUR = 20
_MACHINE_SENDER_RE = re.compile(r"^(mailer-daemon|postmaster|no-?reply|do-?not-?reply|bounce[s]?)(\+|@|$)", re.I)


def _secret_ok(provided: str) -> bool:
    expected = config.INBOUND_EMAIL_SECRET
    return bool(expected) and hmac.compare_digest(provided.encode(), expected.encode())


def _header(payload: dict, name: str) -> str:
    for h in payload.get("Headers") or []:
        if isinstance(h, dict) and str(h.get("Name", "")).lower() == name.lower():
            return str(h.get("Value") or "")
    return ""


def _is_automated(payload: dict, sender_email: str) -> bool:
    """Auto-replies, bounces and bulk mail must not become tickets: our own
    notification emails come back this way and would otherwise loop."""
    auto = _header(payload, "Auto-Submitted").strip().lower()
    if auto and auto != "no":
        return True
    if _header(payload, "Precedence").strip().lower() in ("bulk", "junk", "list", "auto_reply"):
        return True
    if _header(payload, "X-Autoreply") or _header(payload, "X-Autorespond"):
        return True
    return bool(_MACHINE_SENDER_RE.match(sender_email.strip()))


def _extract_sender(payload: dict) -> tuple[str, str]:
    """Return (email, display_name) from a Postmark-shaped inbound payload."""
    email = ((payload.get("FromFull") or {}).get("Email") or "").strip()
    raw_from = payload.get("From") or ""
    if not email:
        m = FROM_HEADER_RE.search(raw_from)
        email = m.group(1).strip() if m else raw_from.strip()
    name = ((payload.get("FromFull") or {}).get("Name") or "").strip()
    if not name:
        name = raw_from.split("<")[0].strip().strip('"') or email
    return email, name


def _extract_body(payload: dict) -> str:
    text = payload.get("TextBody") or ""
    if text:
        return text
    html = payload.get("HtmlBody") or ""
    return re.sub(r"<[^>]+>", "", html).strip()


@router.post("/{secret}")
async def inbound_email_webhook(secret: str, request: Request, db: Session = Depends(get_db)):
    if not _secret_ok(secret):
        raise HTTPException(status_code=404)

    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Payload too large")
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_PAYLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Payload too large")
    try:
        payload = json.loads(raw)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    try:
        _handle_inbound_email(payload, db)
    except (OperationalError, InterfaceError):
        # The database is away for a moment. Anything but a 2xx makes Postmark try again later.
        db.rollback()
        logger.exception("Database unavailable; asking for the email to be delivered again")
        raise HTTPException(status_code=503, detail="Try again later")
    except Exception:
        db.rollback()   # leave the session usable; a failed flush would poison it
        # Log and swallow — Postmark expects 2xx or it will retry/dead-letter.
        # A malformed-but-parseable payload should never surface as a 5xx here.
        logger.exception("Failed to process inbound email payload")

    return {"received": True}


def _client_by_email(db: Session, email: str) -> Client | None:
    """The client this address belongs to. None when several unrelated clients share it: guessing would show
    the email to the wrong one in the portal."""
    if not email:
        return None
    found = db.query(Client).filter(func.lower(Client.email) == email.strip().lower()).order_by(Client.id).all()
    companies = {(c.company or "").strip() or c.id for c in found}
    return found[0] if len(companies) == 1 else None


def _handle_inbound_email(payload: dict, db: Session) -> None:
    message_id = str(payload.get("MessageID") or "").strip()[:255] or None
    if message_id:
        if (db.query(TicketComment.id).filter(TicketComment.external_message_id == message_id).first()
                or db.query(Ticket.id).filter(Ticket.external_message_id == message_id).first()):
            return  # already processed this exact inbound message (webhook retry)

    sender_email, sender_name = _extract_sender(payload)
    sender_email = sender_email[:255].replace("\x00", "")
    sender_name = sender_name[:255].replace("\x00", "")
    subject = str(payload.get("Subject") or "")[:500].replace("\x00", "")
    body = _extract_body(payload)[:MAX_BODY_CHARS].replace("\x00", "")   # PostgreSQL text can't hold NUL

    if _is_automated(payload, sender_email):
        logger.info("Ignoring automated inbound email from %s", sender_email)
        return

    match = TICKET_ID_RE.search(subject)
    ticket = None
    if match:
        ticket = db.query(Ticket).filter(Ticket.id == match.group(1)).first()

    if ticket:
        # Threading onto an existing ticket. Replies from an address other than
        # ticket.client_email are still kept (CCed staff, forwarded threads and
        # client staff turnover are legitimate) but stored as internal, so they are
        # staff-visible only and never shown to the client. Postmark's payload
        # offers no sender verification (no SPF/DKIM pass-through) and the ticket
        # ID is guessable, so an unverified sender must not create client-visible
        # comments. The flood cap is per ticket, not per sender, so varying the
        # From address can't bypass it.
        now = datetime.now(timezone.utc)
        recent_inbound = db.query(func.count(TicketComment.id)).filter(
            TicketComment.ticket_id == ticket.id,
            TicketComment.author_id.is_(None),
            TicketComment.created_at >= now - timedelta(hours=1),
        ).scalar()
        if recent_inbound >= MAX_INBOUND_COMMENTS_PER_TICKET_PER_HOUR:
            logger.warning("Inbound email flood on ticket %s; dropping", ticket.id)
            return
        sender_matches = sender_email.strip().lower() == (ticket.client_email or "").strip().lower()
        comment = TicketComment(
            ticket_id=ticket.id,
            author_id=None,
            author_label=sender_name or sender_email,
            external_message_id=message_id,
            body=body,
            is_internal=not sender_matches,
        )
        db.add(comment)
        # The client says it isn't solved. A Closed ticket is usually paid for, so there staff decide.
        reopened = sender_matches and ticket.status == TicketStatus.resolved
        if reopened:
            change_status(ticket, TicketStatus.open, now)
            write_audit(db, ticket_id=ticket.id, actor_id=None, actor_label=sender_email, action="status_changed",
                        field="status", old_value="Resolved", new_value="Open")
        message = f"New reply from {sender_email} on ticket {ticket.id}"
        if reopened:
            message += " (reopened)"
        elif ticket.status == TicketStatus.closed:
            message += " (closed)"
        if ticket.assigned_to:
            create_notification(db, user_id=ticket.assigned_to, ticket_id=ticket.id, kind="comment_added", message=message)
        else:
            notify_admins(db, ticket_id=ticket.id, kind="comment_added", message=message)
        write_audit(db, ticket_id=ticket.id, actor_id=None, actor_label=sender_email, action="comment_added")
        db.commit()
        return

    # No ticket ID in the subject, or the tagged ticket no longer exists — either
    # way, create a new ticket from the email rather than erroring (Postmark
    # expects 200; erroring here would just cause pointless retries).
    now = datetime.now(timezone.utc)
    recent = db.query(func.count(Ticket.id)).filter(
        Ticket.created_by.is_(None),
        Ticket.client_email == sender_email,
        Ticket.created_at >= now - timedelta(hours=1),
    ).scalar()
    if recent >= MAX_NEW_TICKETS_PER_SENDER_PER_HOUR:
        logger.warning("Inbound email flood from %s; dropping", sender_email)
        return
    ticket_id = _make_ticket_id(db)
    client = _client_by_email(db, sender_email)
    sla_response, sla_resolution = _sla_deadlines(
        TicketPriority.medium.value, now, _client_sla_tier(db, client.id if client else None))
    new_ticket = Ticket(
        id=ticket_id,
        client_type=client.client_type if client else ClientType.business,
        client_id=client.id if client else None,
        external_message_id=message_id,
        client_name=sender_name or sender_email,
        client_email=sender_email,
        title=subject or "(no subject)",
        description=body,
        priority=TicketPriority.medium,
        created_by=None,
        created_at=now,
        updated_at=now,
        sla_response_due=sla_response,
        sla_resolution_due=sla_resolution,
    )
    db.add(new_ticket)
    db.flush()
    write_audit(db, ticket_id=ticket_id, actor_id=None, actor_label=sender_email, action="created")
    notify_admins(db, ticket_id=ticket_id, kind="email_ticket_created",
                  message=f"New ticket {ticket_id} by email from {sender_email}: {new_ticket.title}")
    db.commit()
