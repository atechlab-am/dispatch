import html as html_lib
import sys
from datetime import datetime, date, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..timeutil import UtcDatetime, office_today
from ..database import get_db
from ..ids import next_id
from ..models.models import (
    AuditLog, Quote, QuoteLine, QuoteLineType, QuoteStatus, Invoice, InvoiceLine, InvoiceStatus, User,
    Ticket, HourLog, TicketType, TicketStatus, TicketPriority, ClientType, TravelFee, ACTIVE_QUOTE_STATUSES,
)
from ..security import get_current_user
from .. import email as mail
from ..audit import write_audit
from .invoices import _billed_on, _compute_totals, _line_amount, link_ticket   # shared exact-cents math; line amount = qty x unit price, server-side
from .. import config
from ..refs import check_refs
from ..schemas import Amount
from ..sla import recompute as recompute_sla
from ..document_branding import get_document_branding, logo_html, render_template, TemplateRenderError

router = APIRouter(prefix="/quotes", tags=["quotes"])


# ─── Schemas ─────────────────────────────────────────────────────────────────

class QuoteLineIn(BaseModel):
    description: str = Field("", max_length=500)
    item_type: QuoteLineType = QuoteLineType.labor
    qty: Amount = 1
    unit_price: Amount = 0
    amount: float = 0


class QuoteLineOut(BaseModel):
    id: int
    description: str
    item_type: QuoteLineType
    qty: float
    unit_price: float
    amount: float
    model_config = {"from_attributes": True}


class QuoteIn(BaseModel):
    ticket_id: Optional[str] = None
    client_id: Optional[int] = None
    client_name: str = Field("", max_length=255)
    client_email: str = Field("", max_length=255)
    client_address: str = Field("", max_length=1000)
    project_name: str = Field("", max_length=255)
    issue_date: date = Field(default_factory=office_today)
    expiry_date: Optional[date] = None
    notes: str = Field("", max_length=5000)
    tax_rate: float = Field(0, ge=0, le=1)   # a fraction: 0.13 is 13%
    lines: list[QuoteLineIn] = Field(default=[], max_length=200)


class QuoteOut(BaseModel):
    id: str
    ticket_id: Optional[str]
    client_id: Optional[int]
    client_name: str
    client_email: str
    client_address: str
    project_name: str
    project_id: Optional[str] = None
    status: QuoteStatus
    issue_date: date
    expiry_date: Optional[date]
    notes: str
    subtotal: float
    tax_rate: float
    tax_amount: float
    total: float
    created_at: UtcDatetime
    updated_at: UtcDatetime
    created_by: int
    converted_invoice_id: Optional[str]
    lines: list[QuoteLineOut] = []
    model_config = {"from_attributes": True}


class QuoteListItem(BaseModel):
    id: str
    client_name: str
    project_name: str
    status: QuoteStatus
    issue_date: date
    expiry_date: Optional[date]
    total: float
    created_at: UtcDatetime
    model_config = {"from_attributes": True}


class QuotesPage(BaseModel):
    items: list[QuoteListItem]
    total: int
    page: int
    page_size: int


# Status transitions allowed via PATCH /quotes/{id}/status. Draft is the only
# entry state; approved/rejected/expired are terminal (no further transition).
_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    QuoteStatus.draft: {QuoteStatus.sent, QuoteStatus.rejected},
    QuoteStatus.sent: {QuoteStatus.approved, QuoteStatus.rejected, QuoteStatus.expired},
    QuoteStatus.approved: set(),
    QuoteStatus.rejected: set(),
    QuoteStatus.expired: set(),
}


class StatusIn(BaseModel):
    status: QuoteStatus


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _require_quotes_enabled():
    if not config.FEATURE_QUOTES:
        raise HTTPException(status_code=503, detail="This feature is disabled")


def _make_quote_id(db: Session) -> str:
    return next_id(db, Quote, "QUO")


def _get_quote_locked(db: Session, quote_id: str) -> Quote:
    """Held until commit: two clicks can't both approve or convert the same quote."""
    q = db.query(Quote).filter(Quote.id == quote_id).with_for_update(of=Quote).first()
    if not q:
        raise HTTPException(status_code=404, detail="Quote not found")
    return q


# ─── Routes ──────────────────────────────────────────────────────────────────

@router.get("", response_model=QuotesPage)
def list_quotes(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    status_filter: Optional[str] = Query(None, alias="status"),
    ticket_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    _require_quotes_enabled()
    q = db.query(Quote)
    if status_filter and status_filter != "All":
        if status_filter == "Active":
            q = q.filter(Quote.status.in_(ACTIVE_QUOTE_STATUSES))
        else:
            q = q.filter(Quote.status == status_filter)
    if ticket_id:
        q = q.filter(Quote.ticket_id == ticket_id)
    total = q.count()
    items = q.order_by(Quote.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return QuotesPage(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
def create_quote(
    body: QuoteIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_quotes_enabled()
    check_refs(db, client_id=body.client_id, ticket_id=body.ticket_id)
    subtotal, tax_amount, total = _compute_totals(body.lines, body.tax_rate)
    now = datetime.now(timezone.utc)
    q = Quote(
        id=_make_quote_id(db),
        ticket_id=body.ticket_id,
        client_id=body.client_id,
        client_name=body.client_name,
        client_email=body.client_email,
        client_address=body.client_address,
        project_name=body.project_name,
        status=QuoteStatus.draft,
        issue_date=body.issue_date,
        expiry_date=body.expiry_date,
        notes=body.notes,
        subtotal=subtotal,
        tax_rate=body.tax_rate,
        tax_amount=tax_amount,
        total=total,
        created_at=now,
        updated_at=now,
        created_by=current_user.id,
    )
    db.add(q)
    db.flush()
    for l in body.lines:
        db.add(QuoteLine(quote_id=q.id, description=l.description, item_type=l.item_type, qty=l.qty, unit_price=l.unit_price, amount=_line_amount(l)))
    db.commit()
    db.refresh(q)
    return q


@router.get("/{quote_id}", response_model=QuoteOut)
def get_quote(quote_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    _require_quotes_enabled()
    q = db.query(Quote).filter(Quote.id == quote_id).first()
    if not q:
        raise HTTPException(status_code=404, detail="Quote not found")
    return q


@router.put("/{quote_id}", response_model=QuoteOut)
def update_quote(
    quote_id: str,
    body: QuoteIn,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    _require_quotes_enabled()
    q = _get_quote_locked(db, quote_id)
    if q.status != QuoteStatus.draft:
        raise HTTPException(status_code=400, detail="Only Draft quotes can be edited")

    check_refs(db, client_id=body.client_id, ticket_id=body.ticket_id)
    subtotal, tax_amount, total = _compute_totals(body.lines, body.tax_rate)
    q.ticket_id = body.ticket_id
    q.client_id = body.client_id
    q.client_name = body.client_name
    q.client_email = body.client_email
    q.client_address = body.client_address
    q.project_name = body.project_name
    q.issue_date = body.issue_date
    q.expiry_date = body.expiry_date
    q.notes = body.notes
    q.tax_rate = body.tax_rate
    q.subtotal = subtotal
    q.tax_amount = tax_amount
    q.total = total
    q.updated_at = datetime.now(timezone.utc)

    db.query(QuoteLine).filter(QuoteLine.quote_id == quote_id).delete()
    db.flush()
    for l in body.lines:
        db.add(QuoteLine(quote_id=q.id, description=l.description, item_type=l.item_type, qty=l.qty, unit_price=l.unit_price, amount=_line_amount(l)))
    db.commit()
    db.refresh(q)
    return q


@router.delete("/{quote_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quote(quote_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    _require_quotes_enabled()
    q = db.query(Quote).filter(Quote.id == quote_id).first()
    if not q:
        raise HTTPException(status_code=404, detail="Quote not found")
    db.delete(q)
    db.commit()


def _make_ticket_id(db: Session) -> str:
    return next_id(db, Ticket, "TKT")


def _auto_create_ticket_from_quote(db: Session, q: Quote, current_user: User):
    """Approving a quote spins up the work order automatically. This is a
    derived side effect of the approval the user actually requested, so a
    failure here must never block or roll back the quote's own status
    change — caught, logged, and the quote still reaches Approved."""
    try:
        now = datetime.now(timezone.utc)
        ticket = Ticket(
            id=_make_ticket_id(db),
            ticket_type=TicketType.request,
            status=TicketStatus.open,
            priority=TicketPriority.medium,
            client_type=ClientType.business,
            client_id=q.client_id,
            client_name=q.client_name,
            client_email=q.client_email,
            client_address=q.client_address,
            title=f"{q.project_name} — Quote {q.id} approved" if q.project_name else f"Quote {q.id} approved — work order",
            description=q.notes,
            travel_fee=TravelFee.none,
            created_at=now,
            updated_at=now,
            created_by=current_user.id,
        )
        recompute_sla(db, ticket)
        db.add(ticket)
        db.flush()
        for line in q.lines:
            db.add(HourLog(
                ticket_id=ticket.id,
                date=office_today(),
                hours=1,
                rate=line.amount,
                description=f"[{line.item_type}] {line.description}",
            ))
        write_audit(db, ticket_id=ticket.id, actor_id=current_user.id, actor_label=current_user.name,
                    action="created", field="quote", new_value=q.id)
        q.ticket_id = ticket.id
    except Exception as e:
        db.rollback()
        q.status = QuoteStatus.approved
        q.updated_at = datetime.now(timezone.utc)
        print(f"[quote-ticket-autocreate] failed for {q.id}: {e}", file=sys.stderr)


@router.patch("/{quote_id}/status", response_model=QuoteOut)
def update_quote_status(
    quote_id: str,
    body: StatusIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_quotes_enabled()
    q = _get_quote_locked(db, quote_id)
    allowed = _ALLOWED_TRANSITIONS.get(q.status, set())
    if body.status not in allowed:
        raise HTTPException(status_code=400, detail=f"Cannot move quote from {q.status} to {body.status.value}")
    q.status = body.status
    q.updated_at = datetime.now(timezone.utc)
    if body.status == QuoteStatus.approved and not q.ticket_id:
        _auto_create_ticket_from_quote(db, q, current_user)
    db.commit()
    db.refresh(q)
    return q


def _make_invoice_id(db: Session) -> str:
    return next_id(db, Invoice, "INV")


def _is_work_order(db: Session, q: Quote) -> bool:
    """Was the quote's ticket created by approving it? Then the ticket is seeded with the quote's own lines."""
    return db.query(AuditLog.id).filter(
        AuditLog.ticket_id == q.ticket_id, AuditLog.action == "created",
        AuditLog.field == "quote", AuditLog.new_value == q.id,
    ).first() is not None


@router.post("/{quote_id}/convert", status_code=status.HTTP_201_CREATED)
def convert_quote_to_invoice(
    quote_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Approved quotes only — creates an Invoice copying the quote's client/lines/tax,
    marks the quote converted, and logs the creation on the resulting invoice's audit
    trail (quotes have no audit trail of their own).

    The quote's ticket is linked to the new invoice, so its hour logs can't be invoiced a second time."""
    _require_quotes_enabled()
    q = _get_quote_locked(db, quote_id)
    if q.status != QuoteStatus.approved:
        raise HTTPException(status_code=400, detail="Only Approved quotes can be converted to an invoice")
    if q.converted_invoice_id:
        raise HTTPException(status_code=400, detail="Quote was already converted to an invoice")
    ticket = db.query(Ticket).filter(Ticket.id == q.ticket_id).first() if q.ticket_id else None
    ticket_is_billed = ticket is not None and ticket.billing_status in ("invoiced", "paid")
    if ticket_is_billed and _is_work_order(db, q):
        other = _billed_on(db, ticket)
        raise HTTPException(status_code=409, detail=f"This quote's work order {ticket.id} is already {ticket.billing_status}"
                                                    + (f" on invoice {other}" if other else "") + ", so converting it would bill the work twice")

    now = datetime.now(timezone.utc)
    inv = Invoice(
        id=_make_invoice_id(db),
        ticket_id=q.ticket_id,
        client_id=q.client_id,
        client_name=q.client_name,
        client_email=q.client_email,
        client_address=q.client_address,
        status=InvoiceStatus.draft,
        issue_date=office_today(),
        due_date=office_today() + timedelta(days=config.INVOICE_DUE_DAYS),
        notes=q.notes,
        subtotal=q.subtotal,
        tax_rate=q.tax_rate,
        tax_amount=q.tax_amount,
        total=q.total,
        created_at=now,
        updated_at=now,
        created_by=current_user.id,
    )
    db.add(inv)
    db.flush()
    for l in q.lines:
        db.add(InvoiceLine(invoice_id=inv.id, description=l.description, qty=l.qty, unit_price=l.unit_price, amount=l.amount))
    if ticket and not ticket_is_billed:
        link_ticket(inv, ticket)
    q.converted_invoice_id = inv.id
    write_audit(db, invoice_id=inv.id, actor_id=current_user.id, actor_label=current_user.name,
                action="created", field="quote", new_value=q.id)
    db.commit()
    db.refresh(inv)
    return {"invoice_id": inv.id}


# ─── PDF (styled HTML, opened by browser print dialog) ───────────────────────

def _quote_template_context(q: Quote, branding) -> dict:
    """Build the full {{placeholder}} -> value context for a quote document.
    Shared by the default built-in layout and any custom template."""
    tax_pct = round(float(q.tax_rate) * 100, 3)
    lines_html = "".join(
        f"<tr><td style='padding:8px 12px;border-bottom:1px solid #e2e8f0'>{html_lib.escape(l.description)}</td>"
        f"<td style='padding:8px 12px;border-bottom:1px solid #e2e8f0;text-align:center'>{float(l.qty):g}</td>"
        f"<td style='padding:8px 12px;border-bottom:1px solid #e2e8f0;text-align:right'>${float(l.unit_price):,.2f}</td>"
        f"<td style='padding:8px 12px;border-bottom:1px solid #e2e8f0;text-align:right'>${float(l.amount):,.2f}</td></tr>"
        for l in q.lines
    )
    status_color = {"Draft": "#64748b", "Sent": branding.primary_color, "Approved": "#059669", "Rejected": "#dc2626", "Expired": "#94a3b8"}.get(str(q.status), "#64748b")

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
        "quote_id": q.id,
        "status": str(q.status),
        "status_color": status_color,
        "client_name": html_lib.escape(q.client_name or "—"),
        "client_email_html": f"<p>{html_lib.escape(q.client_email)}</p>" if q.client_email else "",
        "project_html": f"<p><strong>Project:</strong> {html_lib.escape(q.project_name)}</p>" if q.project_name else "",
        "issue_date": str(q.issue_date),
        "expiry_html": f"<p><strong>Expires:</strong> {q.expiry_date}</p>" if q.expiry_date else "",
        "lines_html": lines_html,
        "subtotal": f"{float(q.subtotal):,.2f}",
        "tax_line_html": "" if tax_pct == 0 else f"<tr><td>Tax ({tax_pct}%)</td><td style='text-align:right'>${float(q.tax_amount):,.2f}</td></tr>",
        "total": f"{float(q.total):,.2f}",
        "notes_html": f'<div class="notes">{html_lib.escape(q.notes)}</div>' if q.notes else "",
    }


_QUOTE_DEFAULT_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Quote {{quote_id}}</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:Arial,sans-serif;font-size:{{font_size_body}}px;color:{{text_color}};background:#f1f5f9;padding:32px}
  .page{max-width:780px;margin:0 auto;background:#fff;border-radius:12px;box-shadow:0 2px 16px rgba(0,0,0,0.10);overflow:hidden}
  .header{background:{{primary_color}};color:{{on_color_text}};padding:28px 36px;display:flex;justify-content:space-between;align-items:flex-start}
  .logo{font-size:{{font_size_header}}px;font-weight:800;letter-spacing:-0.5px}
  .logo span{color:{{accent_color}}}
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
  <div class="header">
    <div>
      {{logo_html}}
      <div style="font-size:12px;opacity:0.75;margin-top:4px">{{website}}</div>
    </div>
    <div style="text-align:right">
      <div style="font-size:28px;font-weight:800;letter-spacing:-0.5px;opacity:0.95">{{quote_id}}</div>
      <div style="margin-top:6px"><span class="badge">{{status}}</span></div>
    </div>
  </div>
  <div class="body">
    <div class="meta">
      <div class="meta-block">
        <strong>Quote For</strong>
        <p style="font-weight:600">{{client_name}}</p>
        {{client_email_html}}
      </div>
      <div class="meta-block">
        <strong>Quote Details</strong>
        {{project_html}}
        <p><strong>Issue Date:</strong> {{issue_date}}</p>
        {{expiry_html}}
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
      </table>
    </div>
    {{notes_html}}
  </div>
  <div class="footer">{{company_name}} &nbsp;|&nbsp; {{website}}</div>
</div>
<script>window.onload = function(){ window.print(); }</script>
</body>
</html>"""


def _build_quote_html(q: Quote, db: Session) -> str:
    branding = get_document_branding(db)
    context = _quote_template_context(q, branding)
    if branding.use_custom_quote_template and branding.custom_quote_template:
        try:
            return render_template(branding.custom_quote_template, context)
        except TemplateRenderError:
            pass
    return render_template(_QUOTE_DEFAULT_TEMPLATE, context)


@router.get("/{quote_id}/pdf", response_class=HTMLResponse)
def quote_pdf(quote_id: str, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    _require_quotes_enabled()
    q = db.query(Quote).filter(Quote.id == quote_id).first()
    if not q:
        raise HTTPException(status_code=404, detail="Quote not found")
    return HTMLResponse(content=_build_quote_html(q, db))


# ─── Send quote by email ──────────────────────────────────────────────────────

class SendQuoteIn(BaseModel):
    to: str = Field(..., max_length=255)
    message: str = Field("", max_length=2000)


@router.post("/{quote_id}/send", status_code=status.HTTP_204_NO_CONTENT)
def send_quote(
    quote_id: str,
    body: SendQuoteIn,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    _require_quotes_enabled()
    q = db.query(Quote).filter(Quote.id == quote_id).first()
    if not q:
        raise HTTPException(status_code=404, detail="Quote not found")
    if q.status not in (QuoteStatus.draft, QuoteStatus.sent):
        raise HTTPException(status_code=400, detail=f"Cannot send a quote in {q.status} status")

    branding = get_document_branding(db)
    tax_pct = round(float(q.tax_rate) * 100, 3)
    lines_html = "".join(
        f"<tr><td style='padding:6px 10px;border-bottom:1px solid #e2e8f0'>{html_lib.escape(l.description)}</td>"
        f"<td style='padding:6px 10px;border-bottom:1px solid #e2e8f0;text-align:right'>{float(l.qty):g} × ${float(l.unit_price):,.2f}</td>"
        f"<td style='padding:6px 10px;border-bottom:1px solid #e2e8f0;text-align:right'>${float(l.amount):,.2f}</td></tr>"
        for l in q.lines
    )
    note_block = f"<div style='background:#f8fafc;border-left:3px solid {branding.primary_color};padding:12px;border-radius:0 6px 6px 0;margin:16px 0;font-size:13px;white-space:pre-wrap'>{html_lib.escape(body.message)}</div>" if body.message else ""
    expiry_line = f"<p style='margin:4px 0'><strong>Expires:</strong> {q.expiry_date}</p>" if q.expiry_date else ""
    project_line = f"<p style='margin:4px 0'><strong>Project:</strong> {html_lib.escape(q.project_name)}</p>" if q.project_name else ""
    client_display_safe = html_lib.escape(q.client_name or body.to)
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
        <p style="font-size:16px;font-weight:700;margin:0 0 8px">Quote {q.id}</p>
        <p style="margin:4px 0"><strong>To:</strong> {client_display_safe}</p>
        {project_line}
        <p style="margin:4px 0"><strong>Issued:</strong> {q.issue_date}</p>
        {expiry_line}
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
          <tr><td style="padding:4px 10px">Subtotal</td><td style="text-align:right;padding:4px 10px">${float(q.subtotal):,.2f}</td></tr>
          {"" if tax_pct == 0 else f"<tr><td style='padding:4px 10px'>Tax ({tax_pct}%)</td><td style='text-align:right;padding:4px 10px'>${float(q.tax_amount):,.2f}</td></tr>"}
          <tr style="font-weight:700;font-size:15px;border-top:2px solid #0f172a">
            <td style="padding:6px 10px">Total</td><td style="text-align:right;padding:6px 10px">${float(q.total):,.2f}</td>
          </tr>
        </table>
      </div>
      <div class="footer">{company_name_safe} &nbsp;|&nbsp; {website_safe}</div>
    </div></body></html>"""

    try:
        mail._send(body.to, f"Quote {q.id} from {branding.company_name}", html)
    except mail.EmailError as e:
        raise HTTPException(status_code=e.status_code, detail=f"Quote not sent: {e}")
    db.refresh(q, with_for_update={"of": Quote})   # it may have been approved or rejected while the mail went out
    if q.status == QuoteStatus.draft:
        q.status = QuoteStatus.sent
        q.updated_at = datetime.now(timezone.utc)
        db.commit()
