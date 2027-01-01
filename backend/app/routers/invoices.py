import html as html_lib
from datetime import datetime, date, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..timeutil import office_today, UtcDatetime
from ..billing import money as _money, ticket_lines
from ..database import get_db
from ..ids import next_id
from ..models.models import Client, Invoice, InvoiceLine, InvoicePayment, InvoiceStatus, User, UserRole, Ticket, TicketStatus, ACTIVE_INVOICE_STATUSES
from ..security import get_current_user, require_admin
from .. import email as mail
from ..audit import write_audit
from ..notifications import create_notification
from ..schemas import Amount
from ..sla import change_status
from ..document_branding import get_document_branding, logo_html, render_template, TemplateRenderError

router = APIRouter(prefix="/invoices", tags=["invoices"])


# ─── Schemas ─────────────────────────────────────────────────────────────────

class InvoiceLineIn(BaseModel):
    description: str = Field("", max_length=500)
    qty: Amount = 1
    unit_price: Amount = 0
    amount: float = 0


class InvoiceLineOut(BaseModel):
    id: int
    description: str
    qty: float
    unit_price: float
    amount: float
    model_config = {"from_attributes": True}


class InvoiceIn(BaseModel):
    ticket_id: Optional[str] = None
    client_id: Optional[int] = None
    client_name: str = Field("", max_length=255)
    client_email: str = Field("", max_length=255)
    client_address: str = Field("", max_length=1000)
    status: InvoiceStatus = InvoiceStatus.draft
    issue_date: date = Field(default_factory=office_today)
    due_date: Optional[date] = None
    notes: str = Field("", max_length=5000)
    tax_rate: float = Field(0, ge=0, le=1)   # a fraction: 0.13 is 13%
    lines: list[InvoiceLineIn] = Field(default=[], max_length=200)


class LinkedTicketOut(BaseModel):
    id: str
    title: str
    status: str
    billing_status: str
    model_config = {"from_attributes": True}


class InvoiceOut(BaseModel):
    id: str
    ticket_id: Optional[str]
    client_id: Optional[int]
    client_name: str
    client_email: str
    client_address: str
    status: InvoiceStatus
    issue_date: date
    due_date: Optional[date]
    notes: str
    subtotal: float
    tax_rate: float
    tax_amount: float
    total: float
    created_at: UtcDatetime
    updated_at: UtcDatetime
    created_by: int
    lines: list[InvoiceLineOut] = []
    amount_paid: float = 0
    balance: float = 0
    linked_tickets: list[LinkedTicketOut] = []
    model_config = {"from_attributes": True}


class PaymentIn(BaseModel):
    amount: float = Field(..., gt=0)
    method: str = Field("", max_length=50)
    note: str = Field("", max_length=500)
    payment_date: date = Field(default_factory=office_today)


class PaymentOut(BaseModel):
    id: int
    invoice_id: str
    amount: float
    method: str
    note: str
    payment_date: date
    recorded_by: Optional[int] = None
    created_at: UtcDatetime
    model_config = {"from_attributes": True}


class InvoiceListItem(BaseModel):
    id: str
    client_name: str
    status: InvoiceStatus
    issue_date: date
    due_date: Optional[date]
    total: float
    created_at: UtcDatetime
    model_config = {"from_attributes": True}


class InvoicesPage(BaseModel):
    items: list[InvoiceListItem]
    total: int
    page: int
    page_size: int


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _make_invoice_id(db: Session) -> str:
    return next_id(db, Invoice, "INV")


_MAX_TOTAL = Decimal("9999999999.99")   # what the columns hold


def _line_amount(line) -> Decimal:
    """A line's amount is always qty x unit price, computed here. The client-supplied `amount` is
    ignored: totals used to be summed from it, so a tampered or stale value changed what was billed."""
    return _money(Decimal(str(line.qty)) * Decimal(str(line.unit_price)))


def _compute_totals(lines: list[InvoiceLineIn], tax_rate: float):
    subtotal = sum((_line_amount(l) for l in lines), Decimal("0"))
    tax_amount = _money(subtotal * Decimal(str(tax_rate)))
    if abs(subtotal + tax_amount) > _MAX_TOTAL:
        raise HTTPException(status_code=422, detail="The total is too large")
    return float(subtotal), float(tax_amount), float(subtotal + tax_amount)


def _recompute_totals(inv: Invoice, db: Session) -> None:
    """Re-derive the invoice's totals from its saved lines."""
    db.flush()
    amounts = db.query(InvoiceLine.amount).filter(InvoiceLine.invoice_id == inv.id).all()
    subtotal = sum((_money(a) for (a,) in amounts), Decimal("0"))
    tax = _money(subtotal * Decimal(str(inv.tax_rate)))
    inv.subtotal, inv.tax_amount, inv.total = subtotal, tax, subtotal + tax
    inv.updated_at = datetime.now(timezone.utc)


def issued():
    """Filter: invoices that count as money owed or earned. A Draft doesn't, unless something was paid on it."""
    return or_(Invoice.status.in_([InvoiceStatus.sent, InvoiceStatus.paid]),
               and_(Invoice.status == InvoiceStatus.draft, Invoice.payments.any()))


def _get_invoice_locked(db: Session, invoice_id: str) -> Invoice:
    """Load an invoice and hold it until commit, so two payments or edits at the same moment see each other."""
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).with_for_update(of=Invoice).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return inv


def _billed_on(db: Session, ticket: Ticket, *, exclude: Optional[str] = None) -> Optional[str]:
    """The live (not void) invoice that already bills this ticket, if any."""
    from ..models.models import invoice_tickets
    row = (
        db.query(Invoice.id)
        .join(invoice_tickets, invoice_tickets.c.invoice_id == Invoice.id)
        .filter(invoice_tickets.c.ticket_id == ticket.id, Invoice.status != InvoiceStatus.void, Invoice.id != (exclude or ""))
        .first()
    )
    return row[0] if row else None


def link_ticket(inv: Invoice, ticket: Ticket) -> None:
    """Record that `inv` bills `ticket`, so the ticket is not offered for invoicing again."""
    if ticket not in inv.linked_tickets:
        inv.linked_tickets.append(ticket)
    ticket.billing_status = "invoiced"


def _paid_total(inv: Invoice) -> Decimal:
    return sum((_money(p.amount) for p in inv.payments), Decimal("0"))


def _balance(inv: Invoice) -> Decimal:
    return _money(inv.total) - _paid_total(inv)


def _sync_ticket_billing(inv: Invoice, db: Session, *, actor_id: Optional[int] = None, actor_label: str = "System") -> None:
    """Sync linked tickets' billing (and workflow) status when the invoice changes.

    Added to an invoice → billing_status "invoiced".
    Invoice paid          → billing_status "paid" AND workflow status Closed.

    `actor_id`/`actor_label` identify the human who triggered this (e.g. whoever
    recorded the payment) so the resulting ticket audit entries aren't misattributed
    to an anonymous "System" actor.
    """
    if not inv.linked_tickets:
        return
    if inv.status == InvoiceStatus.paid:
        for t in inv.linked_tickets:
            if t.billing_status != "paid":
                t.billing_status = "paid"
                if t.status != TicketStatus.closed:
                    write_audit(db, ticket_id=t.id, actor_id=actor_id, actor_label=actor_label,
                                action="status_changed", field="status",
                                old_value=str(t.status.value if hasattr(t.status, "value") else t.status),
                                new_value=str(TicketStatus.closed.value))
                    change_status(t, TicketStatus.closed)
            # Already paid: leave it. A ticket reopened on purpose must not be closed by a later save.
    elif inv.status in (InvoiceStatus.draft, InvoiceStatus.sent):
        for t in inv.linked_tickets:
            if t.billing_status != "paid":
                t.billing_status = "invoiced"
    elif inv.status == InvoiceStatus.void:
        # A voided invoice no longer bills its tickets: release the ones that were only "invoiced"
        # by it (unless another live invoice still covers them) so they can be invoiced again.
        from ..models.models import invoice_tickets
        for t in inv.linked_tickets:
            if t.billing_status != "invoiced":
                continue
            still_billed = (
                db.query(Invoice.id)
                .join(invoice_tickets, invoice_tickets.c.invoice_id == Invoice.id)
                .filter(invoice_tickets.c.ticket_id == t.id, Invoice.id != inv.id, Invoice.status != InvoiceStatus.void)
                .first()
            )
            if not still_billed:
                t.billing_status = "unbilled"


def _apply_payment_and_maybe_mark_paid(
    inv: Invoice, payment: InvoicePayment, db: Session, *, actor_id: Optional[int] = None, actor_label: str = "System",
) -> None:
    """Insert a payment and, if it brings the balance to zero, mark the invoice
    Paid (which in turn closes its linked tickets via _sync_ticket_billing).

    Shared by the manual "record payment" endpoint and the Stripe webhook so the
    auto-mark-paid business rule lives in exactly one place.
    """
    db.add(payment)
    db.flush()
    db.refresh(inv)   # pick up the payment just flushed
    if inv.status != InvoiceStatus.void and _paid_total(inv) >= _money(inv.total):
        inv.status = InvoiceStatus.paid
        _sync_ticket_billing(inv, db, actor_id=actor_id, actor_label=actor_label)
        if inv.created_by:
            create_notification(
                db, user_id=inv.created_by, ticket_id=None, kind="invoice_paid",
                message=f"Invoice {inv.id} was paid in full ({actor_label})",
            )


def _enrich(inv: Invoice) -> dict:
    """Return InvoiceOut dict with computed amount_paid, balance, and linked_tickets."""
    data = InvoiceOut.model_validate(inv).model_dump()
    data["amount_paid"] = float(_paid_total(inv))
    data["balance"] = float(_balance(inv))
    data["linked_tickets"] = [
        {"id": t.id, "title": t.title, "status": t.status, "billing_status": t.billing_status}
        for t in inv.linked_tickets
    ]
    return data


def _validate_refs(db: Session, client_id: Optional[int], ticket_id: Optional[str]) -> None:
    """A dangling client/ticket id used to surface as a 500 (foreign-key violation)."""
    if client_id is not None and not db.query(Client.id).filter(Client.id == client_id).first():
        raise HTTPException(status_code=422, detail="Client not found")
    if ticket_id and not db.query(Ticket.id).filter(Ticket.id == ticket_id).first():
        raise HTTPException(status_code=422, detail="Ticket not found")


def _check_status_change(inv: Invoice, new_status, new_total: Decimal) -> None:
    """Status is mostly driven by payments, so the edit form can't just write any value.

    - Paid is only allowed when the recorded payments already cover the (new) total — setting it by
      hand would close the invoice's tickets and mark it settled with no money recorded. (A $0
      invoice is covered by definition.)
    - A Paid invoice can only be voided; to reopen it, delete the payment.
    Draft <-> Sent and Void are free; a Void invoice can be reinstated as Draft/Sent."""
    if new_status == inv.status:
        return
    if new_status == InvoiceStatus.paid:
        if _paid_total(inv) < new_total:
            raise HTTPException(status_code=400, detail="An invoice becomes Paid by recording payments that cover it, not by changing its status")
        return
    if inv.status == InvoiceStatus.paid and new_status != InvoiceStatus.void:
        raise HTTPException(status_code=400, detail="A paid invoice can only be voided — delete a payment to reopen it")


def _reconcile_payment_status(inv: Invoice, db: Session, *, actor_id: Optional[int], actor_label: str) -> None:
    """Re-derive Paid / not-Paid after anything that changes the total or the payments, so an invoice
    never stays 'Paid' while money is owed (e.g. a payment was deleted, or the lines were edited up)
    and never stays 'Sent' once payments cover it."""
    if inv.status == InvoiceStatus.void:
        return
    paid, total = _paid_total(inv), _money(inv.total)
    if inv.status == InvoiceStatus.paid and paid < total:
        inv.status = InvoiceStatus.sent
        for t in inv.linked_tickets:
            if t.billing_status == "paid":
                t.billing_status = "invoiced"   # the money is owed again (the ticket's own workflow status is left alone)
                write_audit(db, ticket_id=t.id, actor_id=actor_id, actor_label=actor_label,
                            action="billing_changed", field="billing_status", old_value="paid", new_value="invoiced")
        write_audit(db, invoice_id=inv.id, actor_id=actor_id, actor_label=actor_label,
                    action="status_changed", field="status", old_value="Paid", new_value="Sent")
    elif inv.status in (InvoiceStatus.draft, InvoiceStatus.sent) and paid > 0 and paid >= total:
        old = inv.status.value if hasattr(inv.status, "value") else str(inv.status)
        inv.status = InvoiceStatus.paid
        _sync_ticket_billing(inv, db, actor_id=actor_id, actor_label=actor_label)
        write_audit(db, invoice_id=inv.id, actor_id=actor_id, actor_label=actor_label,
                    action="status_changed", field="status", old_value=old, new_value="Paid")


# ─── Routes ──────────────────────────────────────────────────────────────────

@router.get("", response_model=InvoicesPage)
def list_invoices(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    status_filter: Optional[str] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Invoice)
    if status_filter and status_filter != "All":
        if status_filter == "Active":
            q = q.filter(Invoice.status.in_(ACTIVE_INVOICE_STATUSES))
        else:
            q = q.filter(Invoice.status == status_filter)
    total = q.count()
    items = q.order_by(Invoice.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return InvoicesPage(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(
    body: InvoiceIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _validate_refs(db, body.client_id, body.ticket_id)
    subtotal, tax_amount, total = _compute_totals(body.lines, body.tax_rate)
    if body.status == InvoiceStatus.paid and total > 0:
        raise HTTPException(status_code=400, detail="An invoice becomes Paid by recording payments, not by creating it as Paid")
    source_ticket = (db.query(Ticket).filter(Ticket.id == body.ticket_id).with_for_update(of=Ticket, key_share=True).first()
                     if body.ticket_id else None)
    if source_ticket and source_ticket.billing_status in ("invoiced", "paid"):
        other = _billed_on(db, source_ticket)
        raise HTTPException(status_code=409, detail=f"Ticket {source_ticket.id} is already {source_ticket.billing_status}"
                                                    + (f" on invoice {other}" if other else "") + " and cannot be billed again")
    now = datetime.now(timezone.utc)
    inv = Invoice(
        id=_make_invoice_id(db),
        ticket_id=body.ticket_id,
        client_id=body.client_id,
        client_name=body.client_name,
        client_email=body.client_email,
        client_address=body.client_address,
        status=body.status,
        issue_date=body.issue_date,
        due_date=body.due_date,
        notes=body.notes,
        subtotal=subtotal,
        tax_rate=body.tax_rate,
        tax_amount=tax_amount,
        total=total,
        created_at=now,
        updated_at=now,
        created_by=current_user.id,
    )
    db.add(inv)
    db.flush()
    for l in body.lines:
        db.add(InvoiceLine(invoice_id=inv.id, description=l.description, qty=l.qty, unit_price=l.unit_price, amount=_line_amount(l)))
    if source_ticket and inv.status != InvoiceStatus.void:
        link_ticket(inv, source_ticket)
        _sync_ticket_billing(inv, db, actor_id=current_user.id, actor_label=current_user.name)
    db.commit()
    db.refresh(inv)
    return _enrich(inv)


class UnbilledTicketOut(BaseModel):
    id: str
    title: str
    status: str
    created_at: UtcDatetime
    model_config = {"from_attributes": True}


def _client_id_set(db: Session, client_id: int) -> set[int]:
    """Return all client IDs in the same company as client_id (company-wide scope)."""
    from ..models.models import Client
    anchor = db.query(Client).filter(Client.id == client_id).first()
    if not anchor or not anchor.company:
        return {client_id}
    siblings = db.query(Client.id).filter(Client.company == anchor.company).all()
    return {row[0] for row in siblings}


# NOTE: this static route MUST be declared before the dynamic "/{invoice_id}" route
# below, otherwise "/invoices/unbilled-tickets" is captured as invoice_id="unbilled-tickets".
@router.get("/unbilled-tickets", response_model=list[UnbilledTicketOut])
def list_unbilled_tickets_for_client(
    client_id: Optional[int] = Query(None),
    client_name: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return unbilled *resolved* tickets for a client before an invoice exists (new-invoice creation)."""
    q = db.query(Ticket).filter(
        or_(Ticket.billing_status == "unbilled", Ticket.billing_status == None),
        Ticket.status == TicketStatus.resolved,
    )
    if client_id:
        ids = _client_id_set(db, client_id)
        q = q.filter(Ticket.client_id.in_(ids))
    elif client_name:
        q = q.filter(Ticket.client_name == client_name)
    else:
        return []
    return q.order_by(Ticket.created_at.desc()).all()


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return _enrich(inv)


@router.put("/{invoice_id}", response_model=InvoiceOut)
def update_invoice(
    invoice_id: str,
    body: InvoiceIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    inv = _get_invoice_locked(db, invoice_id)
    _validate_refs(db, body.client_id, body.ticket_id)
    subtotal, tax_amount, total = _compute_totals(body.lines, body.tax_rate)
    _check_status_change(inv, body.status, _money(total))
    old_status = inv.status
    if body.status == InvoiceStatus.void and old_status != InvoiceStatus.void and current_user.role != UserRole.admin:
        raise HTTPException(status_code=403, detail="Only an admin can void an invoice")
    if old_status == InvoiceStatus.void and body.status != InvoiceStatus.void:
        # Voiding released its tickets; bringing it back must not bill one that was invoiced again since.
        rebilled = [f"{t.id} (now on {other})" for t in inv.linked_tickets if (other := _billed_on(db, t, exclude=inv.id))]
        if rebilled:
            raise HTTPException(status_code=409, detail=f"Can't reinstate this invoice, its tickets were invoiced again: {', '.join(rebilled)}")
    inv.ticket_id = body.ticket_id
    inv.client_id = body.client_id
    inv.client_name = body.client_name
    inv.client_email = body.client_email
    inv.client_address = body.client_address
    inv.status = body.status
    inv.issue_date = body.issue_date
    inv.due_date = body.due_date
    inv.notes = body.notes
    inv.tax_rate = body.tax_rate
    inv.subtotal = subtotal
    inv.tax_amount = tax_amount
    inv.total = total
    inv.updated_at = datetime.now(timezone.utc)

    db.query(InvoiceLine).filter(InvoiceLine.invoice_id == invoice_id).delete()
    db.flush()
    for l in body.lines:
        db.add(InvoiceLine(invoice_id=inv.id, description=l.description, qty=l.qty, unit_price=l.unit_price, amount=_line_amount(l)))
    db.flush()
    db.refresh(inv)
    if old_status != inv.status:
        write_audit(db, invoice_id=inv.id, actor_id=current_user.id, actor_label=current_user.name,
                    action="status_changed", field="status",
                    old_value=str(getattr(old_status, "value", old_status)), new_value=str(getattr(inv.status, "value", inv.status)))
    _sync_ticket_billing(inv, db, actor_id=current_user.id, actor_label=current_user.name)
    _reconcile_payment_status(inv, db, actor_id=current_user.id, actor_label=current_user.name)
    db.commit()
    db.refresh(inv)
    return _enrich(inv)


@router.delete("/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice(invoice_id: str, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    inv = _get_invoice_locked(db, invoice_id)

    # Reset billing status on the tickets this invoice covered. Deleting the invoice
    # removes the join rows via CASCADE but would otherwise leave the tickets stuck
    # showing "invoiced"/"paid" with no invoice behind them. Links to void invoices don't count:
    # those bill nothing. For the same reason a void invoice says nothing about a "paid" ticket.
    was_void = inv.status == InvoiceStatus.void
    tickets = list(inv.linked_tickets)
    db.delete(inv)
    db.flush()
    for ticket in tickets:
        if not (was_void and ticket.billing_status == "paid") and not _billed_on(db, ticket):
            ticket.billing_status = "unbilled"
    db.commit()


# ─── Ticket linking ───────────────────────────────────────────────────────────

class AttachTicketsIn(BaseModel):
    ticket_ids: list[str]


@router.get("/{invoice_id}/unbilled-tickets", response_model=list[UnbilledTicketOut])
def list_unbilled_tickets(
    invoice_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return unbilled *resolved* tickets in the same company as this invoice's client."""
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    q = db.query(Ticket).filter(
        or_(Ticket.billing_status == "unbilled", Ticket.billing_status == None),
        Ticket.status == TicketStatus.resolved,
    )
    if inv.client_id:
        ids = _client_id_set(db, inv.client_id)
        q = q.filter(Ticket.client_id.in_(ids))
    else:
        # No client_id — match by client_name (manual entry invoices)
        q = q.filter(Ticket.client_name == inv.client_name)

    # Exclude tickets already on this invoice
    already = {t.id for t in inv.linked_tickets}
    tickets = [t for t in q.order_by(Ticket.created_at.desc()).all() if t.id not in already]
    return tickets


@router.post("/{invoice_id}/tickets", response_model=InvoiceOut)
def attach_tickets(
    invoice_id: str,
    body: AttachTicketsIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Attach tickets to an invoice and import everything they charge for as invoice lines."""
    inv = _get_invoice_locked(db, invoice_id)
    if inv.status == InvoiceStatus.void:
        raise HTTPException(status_code=400, detail="Tickets can't be added to a voided invoice")

    # A ticket that is already invoiced or paid (on any invoice) must not be billed
    # again. Validate up-front so the whole request is rejected atomically rather than
    # partially attaching. Tickets already on *this* invoice are a harmless no-op.
    # The rows are locked, so another invoice can't take the same ticket in between.
    on_this_invoice = {t.id for t in inv.linked_tickets}
    db.query(Ticket.id).filter(Ticket.id.in_(body.ticket_ids)).order_by(Ticket.id).with_for_update(key_share=True).all()
    already_billed = [
        tid for tid in body.ticket_ids
        if tid not in on_this_invoice
        and (t := db.query(Ticket).filter(Ticket.id == tid).first()) is not None
        and t.billing_status in ("invoiced", "paid")
    ]
    if already_billed:
        raise HTTPException(
            status_code=409,
            detail=f"Already invoiced and cannot be billed again: {', '.join(already_billed)}",
        )

    for tid in body.ticket_ids:
        ticket = db.query(Ticket).filter(Ticket.id == tid).first()
        if not ticket:
            continue
        if ticket in inv.linked_tickets:
            continue

        link_ticket(inv, ticket)
        for line in ticket_lines(ticket):
            db.add(InvoiceLine(
                invoice_id=inv.id,
                description=f"[{ticket.id}] {line.description}"[:500],   # detach_ticket finds these by the prefix
                qty=line.qty,
                unit_price=line.unit_price,
                amount=line.amount,
            ))

    _recompute_totals(inv, db)
    # A Paid invoice that now has money owing goes back to Sent before its tickets are synced;
    # otherwise the new tickets would be marked paid and closed without being paid for.
    _reconcile_payment_status(inv, db, actor_id=current_user.id, actor_label=current_user.name)
    _sync_ticket_billing(inv, db, actor_id=current_user.id, actor_label=current_user.name)
    db.commit()
    db.refresh(inv)
    return _enrich(inv)


@router.delete("/{invoice_id}/tickets/{ticket_id}", response_model=InvoiceOut)
def detach_ticket(
    invoice_id: str,
    ticket_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Remove a ticket from an invoice, drop its imported lines, and recompute totals."""
    inv = _get_invoice_locked(db, invoice_id)
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if ticket and ticket in inv.linked_tickets:
        imported = db.query(InvoiceLine.id).filter(
            InvoiceLine.invoice_id == inv.id, InvoiceLine.description.like(f"[{ticket_id}]%")).first()
        if inv.ticket_id == ticket_id and not imported and inv.lines and inv.status != InvoiceStatus.void:
            # Made from this ticket or from its quote: nothing marks which lines are the ticket's. Releasing the
            # ticket while the lines stay would bill the work twice.
            raise HTTPException(status_code=409, detail=f"This invoice was made from ticket {ticket_id}, so its lines still charge for it. "
                                                        "Remove those lines first, or void the invoice")
        inv.linked_tickets.remove(ticket)
        if inv.ticket_id == ticket_id:
            inv.ticket_id = None   # it was created from this ticket, but no longer bills it

        # Drop the line items that were imported from this ticket so the invoice
        # total no longer charges for a ticket that is no longer linked.
        db.query(InvoiceLine).filter(
            InvoiceLine.invoice_id == inv.id,
            InvoiceLine.description.like(f"[{ticket_id}]%"),
        ).delete(synchronize_session=False)
        _recompute_totals(inv, db)

        # Only revert to unbilled if not on another invoice
        if not (inv.status == InvoiceStatus.void and ticket.billing_status == "paid") and not _billed_on(db, ticket):
            ticket.billing_status = "unbilled"
        _reconcile_payment_status(inv, db, actor_id=current_user.id, actor_label=current_user.name)
    db.commit()
    db.refresh(inv)
    return _enrich(inv)


class MarkPaidIn(BaseModel):
    ticket_ids: list[str]


@router.post("/tickets/mark-paid", status_code=status.HTTP_204_NO_CONTENT)
def mark_tickets_paid(
    body: MarkPaidIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Bulk-mark tickets as paid and close them (paid work is fully done). Each change is written to
    the ticket's audit trail under the admin who did it (the old bulk UPDATE left no trace)."""
    for t in db.query(Ticket).filter(Ticket.id.in_(body.ticket_ids)).all():
        if t.billing_status != "paid":
            write_audit(db, ticket_id=t.id, actor_id=current_user.id, actor_label=current_user.name,
                        action="billing_changed", field="billing_status",
                        old_value=str(t.billing_status), new_value="paid")
            t.billing_status = "paid"
        if t.status != TicketStatus.closed:
            write_audit(db, ticket_id=t.id, actor_id=current_user.id, actor_label=current_user.name,
                        action="status_changed", field="status",
                        old_value=str(getattr(t.status, "value", t.status)), new_value=TicketStatus.closed.value)
            change_status(t, TicketStatus.closed)
    db.commit()


# ─── Payments ─────────────────────────────────────────────────────────────────

@router.get("/{invoice_id}/payments", response_model=list[PaymentOut])
def list_payments(invoice_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return inv.payments


@router.post("/{invoice_id}/payments", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def record_payment(
    invoice_id: str,
    body: PaymentIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    inv = _get_invoice_locked(db, invoice_id)
    if inv.status == InvoiceStatus.void:
        raise HTTPException(status_code=400, detail="Cannot record payment on a voided invoice")
    balance = _balance(inv)
    if balance <= 0:
        raise HTTPException(status_code=400, detail="This invoice has no balance due")
    if _money(body.amount) > balance:
        raise HTTPException(status_code=400, detail=f"Payment of ${_money(body.amount)} is more than the ${balance} balance due")
    p = InvoicePayment(
        invoice_id=invoice_id,
        amount=body.amount,
        method=body.method,
        note=body.note,
        payment_date=body.payment_date,
        recorded_by=current_user.id,
        created_at=datetime.now(timezone.utc),
    )
    _apply_payment_and_maybe_mark_paid(inv, p, db, actor_id=current_user.id, actor_label=current_user.name)
    db.commit()
    db.refresh(p)
    return p


@router.delete("/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment(payment_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_admin)):
    p = db.query(InvoicePayment).filter(InvoicePayment.id == payment_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Payment not found")
    inv = _get_invoice_locked(db, p.invoice_id)
    if not db.query(InvoicePayment.id).filter(InvoicePayment.id == payment_id).first():
        raise HTTPException(status_code=404, detail="Payment not found")   # deleted while we waited
    write_audit(db, invoice_id=inv.id, actor_id=current_user.id, actor_label=current_user.name,
                action="payment_deleted", field="payment", old_value=f"${_money(p.amount)} ({p.method or 'payment'})")
    db.delete(p)
    db.flush()
    db.refresh(inv)
    _reconcile_payment_status(inv, db, actor_id=current_user.id, actor_label=current_user.name)   # Paid -> Sent if now short
    db.commit()


# ─── PDF (styled HTML, opened by browser print dialog) ───────────────────────

def _invoice_template_context(inv: Invoice, branding) -> dict:
    """Build the full {{placeholder}} -> value context for an invoice
    document. Shared by the default built-in layout and any custom
    template, so both always see exactly the same data."""
    paid = round(float(sum(p.amount for p in inv.payments)), 2)
    balance = round(float(inv.total) - paid, 2)
    tax_pct = round(float(inv.tax_rate) * 100, 3)

    lines_html = "".join(
        f"<tr><td style='padding:8px 12px;border-bottom:1px solid #e2e8f0'>{html_lib.escape(l.description)}</td>"
        f"<td style='padding:8px 12px;border-bottom:1px solid #e2e8f0;text-align:center'>{float(l.qty):g}</td>"
        f"<td style='padding:8px 12px;border-bottom:1px solid #e2e8f0;text-align:right'>${float(l.unit_price):,.2f}</td>"
        f"<td style='padding:8px 12px;border-bottom:1px solid #e2e8f0;text-align:right'>${float(l.amount):,.2f}</td></tr>"
        for l in inv.lines
    )
    payments_html = ""
    if inv.payments:
        rows = "".join(
            f"<tr><td style='padding:6px 12px'>{p.payment_date}</td>"
            f"<td style='padding:6px 12px'>{html_lib.escape(p.method) or '—'}</td>"
            f"<td style='padding:6px 12px;text-align:right'>${float(p.amount):,.2f}</td>"
            f"<td style='padding:6px 12px;color:{branding.muted_color}'>{html_lib.escape(p.note)}</td></tr>"
            for p in inv.payments
        )
        payments_html = f"""
        <h3 style='margin:28px 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:0.5px;color:{branding.muted_color}'>Payments Received</h3>
        <table style='width:100%;border-collapse:collapse;font-size:13px;background:#f8fafc;border-radius:8px;overflow:hidden'>
          <thead><tr style='background:#e2e8f0'>
            <th style='padding:8px 12px;text-align:left;font-size:11px;text-transform:uppercase'>Date</th>
            <th style='padding:8px 12px;text-align:left;font-size:11px;text-transform:uppercase'>Method</th>
            <th style='padding:8px 12px;text-align:right;font-size:11px;text-transform:uppercase'>Amount</th>
            <th style='padding:8px 12px;text-align:left;font-size:11px;text-transform:uppercase'>Note</th>
          </tr></thead>
          <tbody>{rows}</tbody>
        </table>"""

    status_color = {"Draft": "#64748b", "Sent": branding.primary_color, "Paid": "#059669", "Void": "#dc2626"}.get(str(inv.status), "#64748b")

    return {
        "company_name": html_lib.escape(branding.company_name),
        "website": html_lib.escape(branding.website),
        "footer_text": html_lib.escape(branding.footer_text),
        "logo_html": logo_html(branding),
        "primary_color": branding.primary_color,
        "accent_color": branding.accent_color,
        "text_color": branding.text_color,
        "muted_color": branding.muted_color,
        "on_color_text": branding.on_color_text,
        "font_size_header": branding.font_size_header,
        "font_size_body": branding.font_size_body,
        "font_size_table": branding.font_size_table,
        "font_size_totals": branding.font_size_totals,
        "invoice_id": inv.id,
        "status": str(inv.status),
        "status_color": status_color,
        "paid_stamp_html": '<div class="paid-stamp">Paid</div>' if inv.status == InvoiceStatus.paid else "",
        "client_name": html_lib.escape(inv.client_name or "—"),
        "client_email_html": f"<p>{html_lib.escape(inv.client_email)}</p>" if inv.client_email else "",
        "address_html": f"<p style='white-space:pre-line'>{html_lib.escape(inv.client_address)}</p>" if inv.client_address else "",
        "issue_date": str(inv.issue_date),
        "due_date_html": f"<p><strong>Due Date:</strong> {inv.due_date}</p>" if inv.due_date else "",
        "tickets_html": (
            f"<p><strong>Tickets:</strong> {', '.join(t.id for t in inv.linked_tickets)}</p>" if inv.linked_tickets
            else (f"<p><strong>Ticket:</strong> {inv.ticket_id}</p>" if inv.ticket_id else "")
        ),
        "lines_html": lines_html,
        "subtotal": f"{float(inv.subtotal):,.2f}",
        "tax_line_html": "" if tax_pct == 0 else f"<tr><td>Tax ({tax_pct}%)</td><td style='text-align:right'>${float(inv.tax_amount):,.2f}</td></tr>",
        "total": f"{float(inv.total):,.2f}",
        "paid_line_html": f"<tr><td style='color:#059669'>Paid</td><td style='text-align:right;color:#059669'>-${paid:,.2f}</td></tr>" if paid > 0 else "",
        "balance_line_html": f"<tr><td style='font-weight:700'>Balance Due</td><td style='text-align:right;font-weight:700'>${balance:,.2f}</td></tr>" if paid > 0 else "",
        "payments_html": payments_html,
        "notes_html": f'<div class="notes">{html_lib.escape(inv.notes)}</div>' if inv.notes else "",
    }


_INVOICE_DEFAULT_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Invoice {{invoice_id}}</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:'Inter',Arial,sans-serif;font-size:{{font_size_body}}px;color:{{text_color}};background:#f1f5f9;padding:32px}
  .page{position:relative;max-width:780px;margin:0 auto;background:#fff;border-radius:12px;box-shadow:0 2px 16px rgba(0,0,0,0.10);overflow:hidden}
  .paid-stamp{position:absolute;top:120px;right:-60px;background:rgba(5,150,105,0.12);color:#059669;border:4px solid #059669;border-radius:10px;padding:8px 70px;font-size:28px;font-weight:800;letter-spacing:4px;text-transform:uppercase;transform:rotate(20deg);pointer-events:none;z-index:1}
  .header{background:{{primary_color}};color:{{on_color_text}};padding:28px 36px;display:flex;justify-content:space-between;align-items:flex-start}
  .logo{font-size:{{font_size_header}}px;font-weight:800;letter-spacing:-0.5px}
  .logo span{color:{{accent_color}}}
  .inv-id{font-size:28px;font-weight:800;letter-spacing:-0.5px;opacity:0.95}
  .body{padding:28px 36px}
  .meta{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-bottom:24px}
  .meta-block p{margin:3px 0;font-size:{{font_size_body}}px;color:{{text_color}}}
  .meta-block strong{font-size:11px;text-transform:uppercase;letter-spacing:0.5px;color:{{muted_color}};display:block;margin-bottom:4px}
  .badge{display:inline-block;padding:3px 12px;border-radius:20px;font-size:11px;font-weight:700;text-transform:uppercase;color:#fff;background:{{status_color}}}
  table{width:100%;border-collapse:collapse;margin-top:4px}
  thead th{background:#f8fafc;padding:8px 12px;text-align:left;font-size:{{font_size_table}}px;text-transform:uppercase;letter-spacing:0.4px;color:{{muted_color}};border-bottom:2px solid #e2e8f0}
  .totals{margin-top:16px;display:flex;justify-content:flex-end}
  .totals table{width:260px}
  .totals td{padding:5px 12px;font-size:{{font_size_totals}}px}
  .totals .grand{font-weight:700;font-size:{{font_size_totals}}px;border-top:2px solid {{text_color}}}
  .notes{margin-top:24px;padding:16px;background:#f8fafc;border-radius:8px;font-size:{{font_size_body}}px;color:{{text_color}};white-space:pre-wrap;border-left:3px solid {{primary_color}}}
  .footer{background:#f1f5f9;padding:14px 36px;font-size:11px;color:{{muted_color}};text-align:center;border-top:1px solid #e2e8f0}
  @media print{body{background:#fff;padding:0} .page{box-shadow:none;border-radius:0}}
</style>
</head>
<body>
<div class="page">
  {{paid_stamp_html}}
  <div class="header">
    <div>
      {{logo_html}}
      <div style="font-size:12px;opacity:0.75;margin-top:4px">{{website}}</div>
    </div>
    <div style="text-align:right">
      <div class="inv-id">{{invoice_id}}</div>
      <div style="margin-top:6px"><span class="badge">{{status}}</span></div>
    </div>
  </div>
  <div class="body">
    <div class="meta">
      <div class="meta-block">
        <strong>Bill To</strong>
        <p style="font-weight:600">{{client_name}}</p>
        {{client_email_html}}
        {{address_html}}
      </div>
      <div class="meta-block">
        <strong>Invoice Details</strong>
        <p><strong>Issue Date:</strong> {{issue_date}}</p>
        {{due_date_html}}
        {{tickets_html}}
      </div>
    </div>

    <table>
      <thead>
        <tr>
          <th style="width:55%">Description</th>
          <th style="width:10%;text-align:center">Qty</th>
          <th style="width:17%;text-align:right">Unit Price</th>
          <th style="width:18%;text-align:right">Amount</th>
        </tr>
      </thead>
      <tbody>{{lines_html}}</tbody>
    </table>

    <div class="totals">
      <table>
        <tr><td>Subtotal</td><td style="text-align:right">${{subtotal}}</td></tr>
        {{tax_line_html}}
        <tr class="grand"><td>Total</td><td style="text-align:right">${{total}}</td></tr>
        {{paid_line_html}}
        {{balance_line_html}}
      </table>
    </div>

    {{payments_html}}

    {{notes_html}}
  </div>
  <div class="footer">{{company_name}} &nbsp;|&nbsp; {{website}} &nbsp;|&nbsp; {{footer_text}}</div>
</div>
<script>window.onload = function(){ window.print(); }</script>
</body>
</html>"""


def _build_invoice_html(inv: Invoice, db: Session) -> str:
    branding = get_document_branding(db)
    context = _invoice_template_context(inv, branding)
    template = _INVOICE_DEFAULT_TEMPLATE
    if branding.use_custom_invoice_template and branding.custom_invoice_template:
        try:
            return render_template(branding.custom_invoice_template, context)
        except TemplateRenderError:
            # A broken saved template must never break a real invoice —
            # fall back to the built-in layout rather than 500ing.
            pass
    return render_template(template, context)


@router.get("/{invoice_id}/pdf", response_class=HTMLResponse)
def invoice_pdf(invoice_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return HTMLResponse(content=_build_invoice_html(inv, db))


# ─── Send invoice by email ────────────────────────────────────────────────────

class SendInvoiceIn(BaseModel):
    to: str = Field(..., max_length=255)
    message: str = Field("", max_length=2000)


def _send_invoice_email(inv: Invoice, to: str, message: str, db: Session) -> None:
    """Build and send the invoice HTML email, then mark Sent if still Draft. Raises mail.EmailError
    if it did not go out, leaving the status alone. Shared by the manual send-invoice endpoint and the recurring-invoice
    auto-send path so the template/status-flip logic lives in one place."""
    branding = get_document_branding(db)
    paid = round(float(sum(p.amount for p in inv.payments)), 2)
    balance = round(float(inv.total) - paid, 2)
    tax_pct = round(float(inv.tax_rate) * 100, 3)

    lines_html = "".join(
        f"<tr><td style='padding:6px 10px;border-bottom:1px solid #e2e8f0'>{html_lib.escape(l.description)}</td>"
        f"<td style='padding:6px 10px;border-bottom:1px solid #e2e8f0;text-align:right'>{float(l.qty):g} × ${float(l.unit_price):,.2f}</td>"
        f"<td style='padding:6px 10px;border-bottom:1px solid #e2e8f0;text-align:right'>${float(l.amount):,.2f}</td></tr>"
        for l in inv.lines
    )

    note_block = f"<div style='background:#f8fafc;border-left:3px solid {branding.primary_color};padding:12px;border-radius:0 6px 6px 0;margin:16px 0;font-size:13px;white-space:pre-wrap'>{html_lib.escape(message)}</div>" if message else ""
    due_line = f"<p style='margin:4px 0'><strong>Due:</strong> {inv.due_date}</p>" if inv.due_date else ""
    client_display_safe = html_lib.escape(inv.client_name or to)
    website_safe = html_lib.escape(branding.website)
    company_name_safe = html_lib.escape(branding.company_name)

    html = f"""<!DOCTYPE html><html><head><style>
    body{{font-family:'Segoe UI',Arial,sans-serif;font-size:14px;color:{branding.text_color};background:#f4f7fc;margin:0;padding:0}}
    .wrap{{max-width:580px;margin:32px auto;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 2px 12px rgba(0,0,0,0.08)}}
    .header{{background:{branding.primary_color};padding:20px 28px;color:{branding.on_color_text}}}
    .logo{{font-size:20px;font-weight:800}}.logo span{{color:{branding.accent_color}}}
    .body{{padding:24px 28px}}
    .footer{{background:#f4f7fc;padding:12px 28px;font-size:11px;color:{branding.muted_color};border-top:1px solid #e2e8f0}}
    </style></head><body>
    <div class="wrap">
      <div class="header">{logo_html(branding)}</div>
      <div class="body">
        <p style="font-size:16px;font-weight:700;margin:0 0 8px">Invoice {inv.id}</p>
        <p style="margin:4px 0"><strong>To:</strong> {client_display_safe}</p>
        <p style="margin:4px 0"><strong>Issued:</strong> {inv.issue_date}</p>
        {due_line}
        {note_block}
        <table style="width:100%;border-collapse:collapse;margin-top:16px;font-size:13px">
          <thead><tr style="background:#f8fafc">
            <th style="padding:6px 10px;text-align:left;font-size:11px;text-transform:uppercase">Description</th>
            <th style="padding:6px 10px;text-align:right;font-size:11px;text-transform:uppercase">Qty × Price</th>
            <th style="padding:6px 10px;text-align:right;font-size:11px;text-transform:uppercase">Amount</th>
          </tr></thead>
          <tbody>{lines_html}</tbody>
        </table>
        <table style="width:100%;border-collapse:collapse;margin-top:8px;font-size:13px">
          <tr><td style="padding:4px 10px">Subtotal</td><td style="text-align:right;padding:4px 10px">${float(inv.subtotal):,.2f}</td></tr>
          {"" if tax_pct == 0 else f"<tr><td style='padding:4px 10px'>Tax ({tax_pct}%)</td><td style='text-align:right;padding:4px 10px'>${float(inv.tax_amount):,.2f}</td></tr>"}
          <tr style="font-weight:700;font-size:15px;border-top:2px solid #0f172a">
            <td style="padding:6px 10px">Total</td><td style="text-align:right;padding:6px 10px">${float(inv.total):,.2f}</td>
          </tr>
          {f"<tr><td style='padding:4px 10px;color:#059669'>Paid</td><td style='text-align:right;padding:4px 10px;color:#059669'>-${paid:,.2f}</td></tr>" if paid > 0 else ""}
          {f"<tr style='font-weight:700'><td style='padding:4px 10px'>Balance Due</td><td style='text-align:right;padding:4px 10px'>${balance:,.2f}</td></tr>" if paid > 0 else ""}
        </table>
      </div>
      <div class="footer">{company_name_safe} &nbsp;|&nbsp; {website_safe}</div>
    </div></body></html>"""

    mail._send(to, f"Invoice {inv.id} from {branding.company_name}", html)
    # mark as Sent if still Draft
    db.refresh(inv, with_for_update={"of": Invoice})   # it may have been paid or voided while the mail went out
    if inv.status == InvoiceStatus.draft:
        inv.status = InvoiceStatus.sent
        db.commit()


@router.post("/{invoice_id}/send", status_code=status.HTTP_204_NO_CONTENT)
def send_invoice(
    invoice_id: str,
    body: SendInvoiceIn,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    try:
        _send_invoice_email(inv, body.to, body.message, db)
    except mail.EmailError as e:
        raise HTTPException(status_code=e.status_code, detail=f"Invoice not sent: {e}")
