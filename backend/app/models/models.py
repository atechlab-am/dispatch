from datetime import datetime, date, timezone
from sqlalchemy import (
    Column, String, Integer, BigInteger, Numeric, Boolean, Date,
    DateTime, ForeignKey, Text, Enum as SAEnum, Table, CheckConstraint
)
from sqlalchemy.orm import relationship, validates
import enum

from ..database import Base
from ..timeutil import office_today


# Many-to-many: invoices ↔ tickets
invoice_tickets = Table(
    "invoice_tickets",
    Base.metadata,
    Column("invoice_id", String(32), ForeignKey("invoices.id", ondelete="CASCADE"), primary_key=True),
    Column("ticket_id",  String(32), ForeignKey("tickets.id",  ondelete="CASCADE"), primary_key=True),
)


class UserRole(str, enum.Enum):
    admin = "admin"
    technician = "technician"


class TicketType(str, enum.Enum):
    incident       = "Incident"
    request        = "Request"
    change_request = "Change Request"


class TicketStatus(str, enum.Enum):
    open = "Open"
    in_progress = "In Progress"
    awaiting_client = "Awaiting Client"
    on_hold = "On Hold"
    resolved = "Resolved"
    closed = "Closed"


# "Active" ticket statuses — deliberately excludes On Hold as well as
# Resolved/Closed, matching the Dashboard's existing definition of active work.
ACTIVE_TICKET_STATUSES = {"Open", "In Progress", "Awaiting Client"}


class TicketPriority(str, enum.Enum):
    low = "Low"
    medium = "Medium"
    high = "High"
    urgent = "Urgent"


class ClientType(str, enum.Enum):
    business = "business"
    residential = "residential"


class TravelFee(str, enum.Enum):
    none = "travel_none"
    within_15 = "travel_15"
    within_30 = "travel_30"
    over_30 = "travel_30p"


class WorkLocation(str, enum.Enum):
    on_site = "on_site"
    remote = "remote"


class ServiceLineType(str, enum.Enum):
    flat = "flat"
    per_unit = "per_unit"
    hourly = "hourly"


class ClientSlaTier(str, enum.Enum):
    gold = "gold"
    silver = "silver"
    bronze = "bronze"


class Client(Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False, default="")
    phone = Column(String(50), nullable=False, default="")
    address = Column(Text, nullable=False, default="")
    client_type = Column(SAEnum(ClientType, values_callable=lambda e: [m.value for m in e]), nullable=False, default=ClientType.business)
    company = Column(String(255), nullable=False, default="")
    notes = Column(Text, nullable=False, default="")
    slug = Column(String(100), unique=True, nullable=True, index=True)  # e.g. "acme-corp" → portal at /p/acme-corp
    sla_tier = Column(SAEnum(ClientSlaTier, values_callable=lambda e: [m.value for m in e]), nullable=True)  # null = use the global per-priority table
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    tickets = relationship("Ticket", back_populates="client")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(SAEnum(UserRole, values_callable=lambda e: [m.value for m in e]), nullable=False, default=UserRole.technician)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    totp_secret = Column(String(255), nullable=True)  # Fernet-encrypted base32 secret ("enc1:…"); null = 2FA not set up
    totp_enabled = Column(Boolean, nullable=False, default=False)
    backup_codes = Column(Text, nullable=True)  # JSON list of bcrypt-hashed one-time backup codes
    sessions_revoked_ms = Column(BigInteger, nullable=False, default=0, server_default="0")  # access tokens issued before this are refused
    login_failed_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    login_locked_until = Column(DateTime, nullable=True)
    totp_last_step = Column(Integer, nullable=True)  # last accepted 30s step — a code can't be replayed
    totp_failed_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    totp_locked_until = Column(DateTime, nullable=True)  # 2FA step locked after repeated wrong codes

    tickets = relationship("Ticket", foreign_keys="Ticket.created_by", back_populates="creator")
    assigned_tickets = relationship("Ticket", foreign_keys="Ticket.assigned_to", back_populates="assignee")
    refresh_tokens = relationship("RefreshToken", back_populates="user", cascade="all, delete-orphan")
    comments = relationship("TicketComment", back_populates="author", cascade="all, delete-orphan")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="refresh_tokens")


class Ticket(Base):
    __tablename__ = "tickets"

    _enum_vals = staticmethod(lambda e: [m.value for m in e])

    id = Column(String(32), primary_key=True)  # TKT-YYYY-NNNNN
    ticket_type = Column(SAEnum(TicketType, values_callable=_enum_vals), nullable=False, default=TicketType.incident)
    status = Column(SAEnum(TicketStatus, values_callable=_enum_vals), nullable=False, default=TicketStatus.open, index=True)
    priority = Column(SAEnum(TicketPriority, values_callable=_enum_vals), nullable=False, default=TicketPriority.medium)
    client_type = Column(SAEnum(ClientType, values_callable=_enum_vals), nullable=False, default=ClientType.business)
    client_name = Column(String(255), nullable=False, default="")
    client_email = Column(String(255), nullable=False, default="")
    client_phone = Column(String(50), nullable=False, default="")
    client_address = Column(Text, nullable=False, default="")
    title = Column(String(500), nullable=False, default="")
    description = Column(Text, nullable=False, default="")
    internal_notes = Column(Text, nullable=False, default="")
    travel_fee = Column(SAEnum(TravelFee, values_callable=_enum_vals), nullable=False, default=TravelFee.none)
    work_location = Column(SAEnum(WorkLocation, values_callable=_enum_vals), nullable=False, default=WorkLocation.on_site)
    # Whether this ticket should appear in the Schedule tab's "Unscheduled
    # Tickets" sidebar. Independent of work_location — a remote ticket may
    # still need a call booked, so remote doesn't automatically mean "no
    # scheduling needed"; it only sets this default at ticket-creation time.
    needs_scheduling = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    sla_response_due = Column(DateTime, nullable=True)
    sla_resolution_due = Column(DateTime, nullable=True)
    sla_paused_at = Column(DateTime, nullable=True)  # set when Awaiting Client, cleared on resume
    # When the work was finished (Resolved or Closed); empty while the ticket is open. Kept by _track_resolved.
    resolved_at = Column(DateTime, nullable=True, index=True)
    sla_paused_seconds = Column(Integer, nullable=False, default=0, server_default="0")  # finished pauses, see sla.py
    first_response_at = Column(DateTime, nullable=True)  # first staff answer, or when someone picked it up
    # Guards against repeating a warning every escalation cycle: late first answer, late solution.
    sla_response_notified_at = Column(DateTime, nullable=True)
    sla_breach_notified_at = Column(DateTime, nullable=True)
    external_message_id = Column(String(255), nullable=True, unique=True, index=True)  # email it was created from
    client_id = Column(Integer, ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)  # null = auto-created (e.g. inbound email)
    assigned_to = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    billing_status = Column(String(20), nullable=False, default="unbilled", index=True)  # unbilled | invoiced | paid

    client = relationship("Client", back_populates="tickets")
    creator = relationship("User", foreign_keys=[created_by], back_populates="tickets")
    assignee = relationship("User", foreign_keys=[assigned_to], back_populates="assigned_tickets")
    service_lines = relationship("ServiceLine", back_populates="ticket", cascade="all, delete-orphan")
    hour_logs = relationship("HourLog", back_populates="ticket", cascade="all, delete-orphan")
    materials_used = relationship("TicketMaterial", back_populates="ticket", cascade="all, delete-orphan")
    comments = relationship("TicketComment", back_populates="ticket", cascade="all, delete-orphan", order_by="TicketComment.created_at")
    attachments = relationship("TicketAttachment", back_populates="ticket", cascade="all, delete-orphan", order_by="TicketAttachment.created_at")
    audit_logs = relationship("AuditLog", back_populates="ticket", cascade="all, delete-orphan", order_by="AuditLog.created_at")
    appointments = relationship("Appointment", back_populates="ticket", cascade="all, delete-orphan", order_by="Appointment.start_at")

    @validates("status")
    def _track_resolved(self, _key, value):
        """Reports need the moment the work was done. `updated_at` also moves on invoicing and payment."""
        if value in ("Resolved", "Closed"):
            if self.resolved_at is None:
                self.resolved_at = datetime.now(timezone.utc)
        else:
            self.resolved_at = None
        return value

    @property
    def revision(self) -> str:
        from ..ticket_revision import ticket_revision
        return ticket_revision(self)


class InvoiceStatus(str, enum.Enum):
    draft = "Draft"
    sent = "Sent"
    paid = "Paid"
    void = "Void"


# "Active" invoice statuses — still-open/unpaid, excludes Paid (done) and Void (cancelled).
ACTIVE_INVOICE_STATUSES = {"Draft", "Sent"}


class QuoteStatus(str, enum.Enum):
    draft = "Draft"
    sent = "Sent"
    approved = "Approved"
    rejected = "Rejected"
    expired = "Expired"


# "Active" quote statuses — still in play, excludes Approved (won), Rejected
# (lost), and Expired (dead).
ACTIVE_QUOTE_STATUSES = {"Draft", "Sent"}


class Project(Base):
    """Top-level container for a Quote -> Ticket -> Invoice chain. Created with
    just a name; a Draft Quote is created alongside it and linked via
    Quote.project_id. Status is always derived by following that quote's own
    ticket_id / converted_invoice_id, same as the Dashboard funnel already does
    — Project itself carries no status of its own."""
    __tablename__ = "projects"

    id = Column(String(32), primary_key=True)          # PRJ-YYYY-NNNNN
    name = Column(String(255), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)

    quote = relationship("Quote", back_populates="project", uselist=False)


class Quote(Base):
    __tablename__ = "quotes"

    id = Column(String(32), primary_key=True)          # QUO-YYYY-NNNNN
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="SET NULL"), nullable=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True)
    client_name = Column(String(255), nullable=False, default="")
    client_email = Column(String(255), nullable=False, default="")
    client_address = Column(Text, nullable=False, default="")
    project_name = Column(String(255), nullable=False, default="")
    project_id = Column(String(32), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(20), nullable=False, default=QuoteStatus.draft, index=True)
    issue_date = Column(Date, nullable=False, default=office_today)
    expiry_date = Column(Date, nullable=True)
    notes = Column(Text, nullable=False, default="")
    subtotal = Column(Numeric(12, 2), nullable=False, default=0)
    tax_rate = Column(Numeric(6, 5), nullable=False, default=0)
    tax_amount = Column(Numeric(12, 2), nullable=False, default=0)
    total = Column(Numeric(12, 2), nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    converted_invoice_id = Column(String(32), ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True)

    ticket = relationship("Ticket")
    client = relationship("Client")
    lines = relationship("QuoteLine", back_populates="quote", cascade="all, delete-orphan")
    converted_invoice = relationship("Invoice")
    project = relationship("Project", back_populates="quote")


class QuoteLineType(str, enum.Enum):
    labor = "Labor"
    material = "Material"
    service = "Service"


class QuoteLine(Base):
    __tablename__ = "quote_lines"

    id = Column(Integer, primary_key=True, index=True)
    quote_id = Column(String(32), ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False, index=True)
    description = Column(String(500), nullable=False, default="")
    item_type = Column(String(20), nullable=False, default=QuoteLineType.labor)
    qty = Column(Numeric(10, 2), nullable=False, default=1)
    unit_price = Column(Numeric(12, 2), nullable=False, default=0)
    amount = Column(Numeric(12, 2), nullable=False, default=0)

    quote = relationship("Quote", back_populates="lines")


class Invoice(Base):
    __tablename__ = "invoices"

    _ev = staticmethod(lambda e: [m.value for m in e])

    id = Column(String(32), primary_key=True)          # INV-YYYY-NNNNN
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="SET NULL"), nullable=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True)
    client_name = Column(String(255), nullable=False, default="")
    client_email = Column(String(255), nullable=False, default="")
    client_address = Column(Text, nullable=False, default="")
    status = Column(String(20), nullable=False, default=InvoiceStatus.draft, index=True)
    issue_date = Column(Date, nullable=False, default=office_today)
    due_date = Column(Date, nullable=True)
    notes = Column(Text, nullable=False, default="")
    subtotal = Column(Numeric(12, 2), nullable=False, default=0)
    tax_rate = Column(Numeric(6, 5), nullable=False, default=0)  # e.g. 0.14975 for QC
    tax_amount = Column(Numeric(12, 2), nullable=False, default=0)
    total = Column(Numeric(12, 2), nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    stripe_checkout_session_id = Column(String(255), nullable=True)

    ticket = relationship("Ticket")
    client = relationship("Client")
    lines = relationship("InvoiceLine", back_populates="invoice", cascade="all, delete-orphan")
    payments = relationship("InvoicePayment", back_populates="invoice", cascade="all, delete-orphan")
    linked_tickets = relationship("Ticket", secondary="invoice_tickets", lazy="joined")
    audit_logs = relationship("AuditLog", back_populates="invoice", cascade="all, delete-orphan", order_by="AuditLog.created_at")


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(String(32), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    description = Column(String(500), nullable=False, default="")
    qty = Column(Numeric(10, 2), nullable=False, default=1)
    unit_price = Column(Numeric(12, 2), nullable=False, default=0)
    amount = Column(Numeric(12, 2), nullable=False, default=0)

    invoice = relationship("Invoice", back_populates="lines")


class ServiceLine(Base):
    __tablename__ = "service_lines"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    service_id = Column(String(100), nullable=False)
    name = Column(String(500), nullable=False)
    type = Column(SAEnum(ServiceLineType, values_callable=lambda e: [m.value for m in e]), nullable=False)
    rate = Column(Numeric(10, 2), nullable=False, default=0)
    base = Column(Numeric(10, 2), nullable=False, default=0)
    per_unit = Column(Numeric(10, 2), nullable=False, default=0)
    per_unit_label = Column(String(255), nullable=False, default="")
    unit_label = Column(String(100), nullable=False, default="unit")
    qty = Column(Integer, nullable=False, default=1)
    extra_qty = Column(Integer, nullable=False, default=0)

    ticket = relationship("Ticket", back_populates="service_lines")


class HourLog(Base):
    __tablename__ = "hour_logs"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(Date, nullable=False, default=office_today)
    hours = Column(Numeric(6, 2), nullable=False, default=0)
    rate = Column(Numeric(10, 2), nullable=False, default=0)
    description = Column(Text, nullable=False, default="")
    started_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    is_running = Column(Boolean, nullable=False, default=False)

    ticket = relationship("Ticket", back_populates="hour_logs")


class TicketMaterial(Base):
    """Materials used on a ticket, billing/reference only (no inventory
    tracking). Name/unit_price are a snapshot at time of use, mirroring
    ServiceLine's snapshot-from-catalogue pattern, so later edits or deletion
    of the source Material never change a ticket's historical cost."""
    __tablename__ = "ticket_materials"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    material_id = Column(Integer, ForeignKey("materials.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(255), nullable=False)
    unit_price = Column(Numeric(10, 2), nullable=False, default=0)
    qty = Column(Integer, nullable=False, default=1)

    ticket = relationship("Ticket", back_populates="materials_used")


class TicketComment(Base):
    __tablename__ = "ticket_comments"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # null = non-staff author (e.g. inbound email)
    author_label = Column(String(255), nullable=True)  # denormalized display name/email when author_id is null
    external_message_id = Column(String(255), nullable=True, unique=True)  # inbound email Message-ID, for idempotency
    body = Column(Text, nullable=False)
    is_internal = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    ticket = relationship("Ticket", back_populates="comments")
    author = relationship("User", back_populates="comments")


class AuditLog(Base):
    """Immutable record of who changed what on a ticket or invoice, and when.

    No update/delete endpoint is ever exposed for this table — that is what
    makes it an audit trail rather than just another editable log.
    """
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    invoice_id = Column(String(32), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=True, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # null = system-generated
    actor_label = Column(String(255), nullable=False, default="")
    action = Column(String(50), nullable=False)
    field = Column(String(100), nullable=True)
    old_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    ticket = relationship("Ticket", back_populates="audit_logs")
    invoice = relationship("Invoice", back_populates="audit_logs")
    actor = relationship("User")


class Notification(Base):
    """In-app notification for staff — assignments, reassignments, status
    changes, and internal comments on tickets they're assigned to. Staff-only;
    no portal/client equivalent."""
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    kind = Column(String(50), nullable=False)
    message = Column(String(500), nullable=False)
    read = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    user = relationship("User")
    ticket = relationship("Ticket")


class Appointment(Base):
    """A scheduled on-site visit or technician appointment for a ticket, OR a
    lead follow-up reminder — exactly one of ticket_id/lead_id is set (never
    both, never neither; enforced by the check constraint below and by the
    API layer). Independent of Ticket.assigned_to — a ticket can have zero,
    one, or many appointments (e.g. an initial visit plus a follow-up)."""
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint(
            "(ticket_id IS NOT NULL AND lead_id IS NULL) OR (ticket_id IS NULL AND lead_id IS NOT NULL)",
            name="ck_appointment_exactly_one_of_ticket_or_lead",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=True, index=True)
    technician_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    start_at = Column(DateTime, nullable=False, index=True)
    end_at = Column(DateTime, nullable=False)
    notes = Column(Text, nullable=False, default="")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    ticket = relationship("Ticket", back_populates="appointments")
    lead = relationship("Lead")
    technician = relationship("User", foreign_keys=[technician_id])


class TicketAttachment(Base):
    __tablename__ = "ticket_attachments"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)        # UUID-based stored name
    original_name = Column(String(500), nullable=False)   # original upload filename
    mime_type = Column(String(127), nullable=False)
    size = Column(Integer, nullable=False)                # bytes
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    ticket = relationship("Ticket", back_populates="attachments")
    uploader = relationship("User")


class RecurringInterval(str, enum.Enum):
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"
    quarterly = "quarterly"


class RecurringTicket(Base):
    __tablename__ = "recurring_tickets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    interval = Column(SAEnum(RecurringInterval, values_callable=lambda e: [m.value for m in e]), nullable=False)
    ticket_type = Column(SAEnum(TicketType, values_callable=lambda e: [m.value for m in e]), nullable=False, default=TicketType.incident)
    client_type = Column(SAEnum(ClientType, values_callable=lambda e: [m.value for m in e]), nullable=False, default=ClientType.business)
    priority = Column(SAEnum(TicketPriority, values_callable=lambda e: [m.value for m in e]), nullable=False, default=TicketPriority.medium)
    client_id = Column(Integer, ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True)
    client_name = Column(String(255), nullable=False, default="")
    client_email = Column(String(255), nullable=False, default="")
    client_phone = Column(String(50), nullable=False, default="")
    client_address = Column(Text, nullable=False, default="")
    title = Column(String(500), nullable=False, default="")
    description = Column(Text, nullable=False, default="")
    internal_notes = Column(Text, nullable=False, default="")
    travel_fee = Column(SAEnum(TravelFee, values_callable=lambda e: [m.value for m in e]), nullable=False, default=TravelFee.none)
    assigned_to = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    next_run = Column(DateTime, nullable=False)
    anchor_day = Column(Integer, nullable=True)  # day of the month it was planned on; short months clamp it
    last_ticket_id = Column(String(32), nullable=True)
    consecutive_failures = Column(Integer, nullable=False, default=0, server_default="0")
    last_error = Column(String(500), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class RecurringInvoice(Base):
    """Schedule that generates an invoice (e.g. a monthly managed-services
    retainer) on a recurring interval. Mirrors RecurringTicket's shape."""
    __tablename__ = "recurring_invoices"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    interval = Column(SAEnum(RecurringInterval, values_callable=lambda e: [m.value for m in e]), nullable=False)
    client_id = Column(Integer, ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True)
    client_name = Column(String(255), nullable=False, default="")
    client_email = Column(String(255), nullable=False, default="")
    client_address = Column(Text, nullable=False, default="")
    tax_rate = Column(Numeric(6, 5), nullable=False, default=0)
    notes = Column(Text, nullable=False, default="")
    auto_send = Column(Boolean, nullable=False, default=False)
    next_run = Column(DateTime, nullable=False)
    anchor_day = Column(Integer, nullable=True)  # day of the month it was planned on; short months clamp it
    last_invoice_id = Column(String(32), nullable=True)
    consecutive_failures = Column(Integer, nullable=False, default=0, server_default="0")
    last_error = Column(String(500), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    lines = relationship("RecurringInvoiceLine", back_populates="recurring_invoice", cascade="all, delete-orphan")


class RecurringInvoiceLine(Base):
    """Template line item copied onto each invoice this schedule generates.
    description may contain a literal '{month}' token, interpolated to e.g.
    'July 2026' at generation time."""
    __tablename__ = "recurring_invoice_lines"

    id = Column(Integer, primary_key=True, index=True)
    recurring_invoice_id = Column(Integer, ForeignKey("recurring_invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    description = Column(String(500), nullable=False, default="")
    qty = Column(Numeric(10, 2), nullable=False, default=1)
    unit_price = Column(Numeric(12, 2), nullable=False, default=0)

    recurring_invoice = relationship("RecurringInvoice", back_populates="lines")


class InvoicePayment(Base):
    __tablename__ = "invoice_payments"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(String(32), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    method = Column(String(50), nullable=False, default="")   # cash, cheque, e-transfer, card, other
    note = Column(String(500), nullable=False, default="")
    payment_date = Column(Date, nullable=False, default=office_today)
    recorded_by = Column(Integer, ForeignKey("users.id"), nullable=True)  # null = automated (e.g. Stripe)
    stripe_payment_intent_id = Column(String(255), nullable=True, unique=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    invoice = relationship("Invoice", back_populates="payments")


class Document(Base):
    """Playbook entries and client-facing forms stored in the uploads volume."""
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=False, default="")
    category = Column(String(60), nullable=False, default="on_demand_support")
    # comma-separated ticket type values, e.g. "Incident,Service Request"
    ticket_types = Column(Text, nullable=False, default="")
    # comma-separated free-form tags, e.g. "networking,backup"
    tags = Column(Text, nullable=False, default="")
    requires_signature = Column(Boolean, nullable=False, default=False)
    filename = Column(String(255), nullable=False)       # UUID-based name on disk
    original_name = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=False, default="")
    size = Column(Integer, nullable=False, default=0)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class TicketDocument(Base):
    """Links a document to a ticket with acknowledgement and signature tracking."""
    __tablename__ = "ticket_documents"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    acknowledged = Column(Boolean, nullable=False, default=False)
    signature_obtained = Column(Boolean, nullable=False, default=False)
    noted_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    noted_at = Column(DateTime, nullable=True)


class FormTemplate(Base):
    """Reusable form definitions with typed fields (stored as JSON)."""
    __tablename__ = "form_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=False, default="")
    ticket_types = Column(Text, nullable=False, default="")   # comma-separated
    # JSON array: [{id, label, type, required, options}]
    fields = Column(Text, nullable=False, default="[]")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    instances = relationship("FormInstance", back_populates="template", cascade="all, delete-orphan")


class FormInstance(Base):
    """A filled copy of a FormTemplate, scoped to a ticket."""
    __tablename__ = "form_instances"

    id = Column(Integer, primary_key=True, index=True)
    template_id = Column(Integer, ForeignKey("form_templates.id", ondelete="CASCADE"), nullable=False)
    ticket_id = Column(String(32), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    # JSON object: {field_id: value, ...}
    values = Column(Text, nullable=False, default="{}")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    template = relationship("FormTemplate", back_populates="instances")


class ClientPortalUser(Base):
    """Login credentials for client-facing portal accounts."""
    __tablename__ = "client_portal_users"

    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    must_change_password = Column(Boolean, nullable=False, default=True)
    login_failed_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    login_locked_until = Column(DateTime, nullable=True)
    sessions_revoked_ms = Column(BigInteger, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    client = relationship("Client")
    refresh_tokens = relationship("PortalRefreshToken", back_populates="portal_user", cascade="all, delete-orphan")


class PortalRefreshToken(Base):
    __tablename__ = "portal_refresh_tokens"

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    portal_user_id = Column(Integer, ForeignKey("client_portal_users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    portal_user = relationship("ClientPortalUser", back_populates="refresh_tokens")


class TicketTemplate(Base):
    __tablename__ = "ticket_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    ticket_type = Column(SAEnum(TicketType, values_callable=lambda e: [m.value for m in e]), nullable=False, default=TicketType.incident)
    client_type = Column(SAEnum(ClientType, values_callable=lambda e: [m.value for m in e]), nullable=False, default=ClientType.business)
    priority = Column(SAEnum(TicketPriority, values_callable=lambda e: [m.value for m in e]), nullable=False, default=TicketPriority.medium)
    title = Column(String(500), nullable=False, default="")
    description = Column(Text, nullable=False, default="")
    internal_notes = Column(Text, nullable=False, default="")
    travel_fee = Column(SAEnum(TravelFee, values_callable=lambda e: [m.value for m in e]), nullable=False, default=TravelFee.none)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class CannedResponse(Base):
    __tablename__ = "canned_responses"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    body = Column(Text, nullable=False, default="")
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class Material(Base):
    """Frequently-used material/parts catalog — searched from quote line items
    to autofill a description and unit price."""
    __tablename__ = "materials"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    category = Column(String(120), nullable=False, default="")
    description = Column(String(500), nullable=False, default="")
    unit_price = Column(Numeric(12, 2), nullable=False, default=0)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class IdCounter(Base):
    """Per-(type, year) counter behind app/ids.py — e.g. key "TKT-2026". Claimed with an atomic
    UPDATE … RETURNING so concurrent requests can never be handed the same document number."""
    __tablename__ = "id_counters"

    key = Column(String(32), primary_key=True)
    value = Column(Integer, nullable=False, default=0)


class BackupRun(Base):
    """History of backup attempts (scheduled or manually triggered), so the
    Settings UI can show recent status without re-listing the NAS share."""
    __tablename__ = "backup_runs"

    id = Column(Integer, primary_key=True, index=True)
    started_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    finished_at = Column(DateTime, nullable=True)
    status = Column(String(20), nullable=False, default="running")  # running | success | failed
    filename = Column(String(255), nullable=True)
    size_bytes = Column(BigInteger, nullable=True)
    error = Column(Text, nullable=False, default="")
    triggered_by = Column(String(20), nullable=False)  # schedule | manual


class Branding(Base):
    """Company-wide appearance settings — a single row (id=1), admin-managed.
    Replaces what used to live only in browser localStorage."""
    __tablename__ = "branding"

    id = Column(Integer, primary_key=True, default=1)
    company_name = Column(String(255), nullable=False, default="Your Company")
    tagline = Column(String(255), nullable=False, default="")
    primary_color = Column(String(20), nullable=False, default="#2563EB")
    accent_color = Column(String(20), nullable=False, default="#F59E0B")
    text_color = Column(String(20), nullable=False, default="#0D1B2A")
    muted_color = Column(String(20), nullable=False, default="#5B6D82")
    on_color_text = Column(String(20), nullable=False, default="#FFFFFF")
    logo_url = Column(Text, nullable=False, default="")      # may hold a data: URL from file upload
    favicon_url = Column(Text, nullable=False, default="")   # same reasoning
    sidebar_dark = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)


class LoginPageBranding(Base):
    """Staff Login page appearance — a single row (id=1), admin-managed, and
    publicly readable (unauthenticated) since the login page renders before
    any staff JWT exists. Independent of the staff-app Branding table above —
    two separately edited surfaces, not one shared config."""
    __tablename__ = "login_branding"

    id = Column(Integer, primary_key=True, default=1)
    company_name = Column(String(255), nullable=False, default="Your Company")
    subtitle = Column(String(255), nullable=False, default="internal use only")
    primary_color = Column(String(20), nullable=False, default="#2563EB")
    accent_color = Column(String(20), nullable=False, default="#F59E0B")
    text_color = Column(String(20), nullable=False, default="#0D1B2A")
    muted_color = Column(String(20), nullable=False, default="#5B6D82")
    on_color_text = Column(String(20), nullable=False, default="#FFFFFF")
    logo_url = Column(Text, nullable=False, default="")
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)


class PortalBranding(Base):
    """Client Portal appearance — a single row (id=1), admin-managed, and
    publicly readable (unauthenticated) since the portal login screen renders
    before any portal session exists. Independent of Branding/LoginPageBranding."""
    __tablename__ = "portal_branding"

    id = Column(Integer, primary_key=True, default=1)
    company_name = Column(String(255), nullable=False, default="Your Company")
    primary_color = Column(String(20), nullable=False, default="#2563EB")
    accent_color = Column(String(20), nullable=False, default="#F59E0B")
    text_color = Column(String(20), nullable=False, default="#0D1B2A")
    muted_color = Column(String(20), nullable=False, default="#5B6D82")
    on_color_text = Column(String(20), nullable=False, default="#FFFFFF")
    logo_url = Column(Text, nullable=False, default="")
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)


class DocumentBranding(Base):
    """Quote/Invoice PDF + email appearance — a single row (id=1), admin-managed.
    Applies to both quote and invoice documents (one company, one look), unlike
    Branding/LoginPageBranding/PortalBranding which each cover a distinct screen.
    Never publicly readable — PDFs/emails are always generated by an authenticated
    staff request, never rendered client-side before a session exists.

    Two layers of customization: structured font-size options (always applied
    to the built-in layout) and an optional raw-HTML custom template per
    document type, which — when enabled — completely replaces the built-in
    layout for that document type. See app/document_branding.py."""
    __tablename__ = "document_branding"

    id = Column(Integer, primary_key=True, default=1)
    company_name = Column(String(255), nullable=False, default="Your Company")
    website = Column(String(255), nullable=False, default="example.com")
    primary_color = Column(String(20), nullable=False, default="#2563EB")
    accent_color = Column(String(20), nullable=False, default="#F59E0B")
    text_color = Column(String(20), nullable=False, default="#0F172A")
    muted_color = Column(String(20), nullable=False, default="#64748B")
    on_color_text = Column(String(20), nullable=False, default="#FFFFFF")
    logo_url = Column(Text, nullable=False, default="")
    footer_text = Column(String(500), nullable=False, default="Thank you for your business")

    # Structured font-size controls (px), applied to the built-in layout.
    font_size_header = Column(Integer, nullable=False, default=22)
    font_size_body = Column(Integer, nullable=False, default=14)
    font_size_table = Column(Integer, nullable=False, default=13)
    font_size_totals = Column(Integer, nullable=False, default=15)

    # Custom raw-HTML templates (nullable — empty means "use the built-in
    # layout"). Independently toggleable per document type.
    use_custom_invoice_template = Column(Boolean, nullable=False, default=False)
    custom_invoice_template = Column(Text, nullable=False, default="")
    use_custom_quote_template = Column(Boolean, nullable=False, default=False)
    custom_quote_template = Column(Text, nullable=False, default="")

    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_by = Column(Integer, ForeignKey("users.id"), nullable=True)


class LeadStage(str, enum.Enum):
    new = "new"
    contacted = "contacted"
    qualified = "qualified"
    proposal = "proposal"
    won = "won"
    lost = "lost"


class LeadSource(str, enum.Enum):
    referral = "referral"
    website = "website"
    outbound = "outbound"
    event = "event"
    other = "other"


class LeadPriority(str, enum.Enum):
    high = "high"
    medium = "medium"
    low = "low"


class OutreachChannel(str, enum.Enum):
    email = "email"
    phone = "phone"
    in_person = "in_person"
    other = "other"


class LeadActivityType(str, enum.Enum):
    call = "call"
    email = "email"
    note = "note"
    meeting = "meeting"
    stage_change = "stage_change"


class Lead(Base):
    """A sales prospect, tracked independently (business + contact info
    flattened onto the row, no separate Company/Contact tables) through a
    pipeline from New to Won/Lost. A Won lead can be converted into a real
    Client via `converted_client_id`."""
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    business_name = Column(String(255), nullable=False, index=True)
    title = Column(String(255), nullable=False, default="")
    industry = Column(String(120), nullable=False, default="")
    address = Column(String(500), nullable=False, default="")
    area = Column(String(120), nullable=False, default="")
    phone = Column(String(50), nullable=False, default="")
    website = Column(String(500), nullable=False, default="")
    contact_name = Column(String(255), nullable=False, default="")
    contact_email = Column(String(255), nullable=False, default="", index=True)
    contact_phone = Column(String(50), nullable=False, default="")
    stage = Column(SAEnum(LeadStage, values_callable=lambda e: [m.value for m in e]), nullable=False, default=LeadStage.new)
    source = Column(SAEnum(LeadSource, values_callable=lambda e: [m.value for m in e]), nullable=False, default=LeadSource.other)
    priority = Column(SAEnum(LeadPriority, values_callable=lambda e: [m.value for m in e]), nullable=False, default=LeadPriority.medium)
    outreach_channel = Column(SAEnum(OutreachChannel, values_callable=lambda e: [m.value for m in e]), nullable=True)
    value_estimate = Column(Numeric(12, 2), nullable=True)
    lost_reason = Column(Text, nullable=False, default="")
    date_contacted = Column(Date, nullable=True)
    follow_up_date = Column(Date, nullable=True)
    # When set (alongside follow_up_date), this lead is draggable onto the
    # Schedule tab's calendar grid as a follow-up reminder, distinct from
    # ticket appointments.
    follow_up_scheduled = Column(Boolean, nullable=False, default=False)
    notes = Column(Text, nullable=False, default="")
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    converted_client_id = Column(Integer, ForeignKey("clients.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    owner = relationship("User", foreign_keys=[owner_id])
    converted_client = relationship("Client", foreign_keys=[converted_client_id])
    activities = relationship("LeadActivity", back_populates="lead", cascade="all, delete-orphan", order_by="LeadActivity.occurred_at.desc()")


class LeadActivity(Base):
    """Timeline entry for a Lead — manually logged calls/emails/notes/meetings,
    plus system-generated stage_change entries. Doubles as the audit trail for
    leads (a separate concept from the ticket/invoice-only AuditLog table)."""
    __tablename__ = "lead_activities"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    type = Column(SAEnum(LeadActivityType, values_callable=lambda e: [m.value for m in e]), nullable=False)
    body = Column(Text, nullable=False, default="")
    occurred_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    lead = relationship("Lead", back_populates="activities")


class ApiKey(Base):
    """Personal API key for scripts and AI agents (Settings > API Keys).

    A key acts as its owner, with the owner's role, narrowed by `scope`:
      read  — GET/HEAD only
      write — everything except deletes (DELETE requests and bulk-delete routes)
      full  — everything the owner can do
    Only the SHA-256 of the key is stored; the key itself is shown once, at creation.
    Some routes refuse keys whatever the scope (see app/apikeys.py BLOCKED_ROUTES).
    """
    __tablename__ = "api_keys"
    __table_args__ = (CheckConstraint("scope IN ('read', 'write', 'full')", name="ck_api_keys_scope"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    prefix = Column(String(16), nullable=False)  # first characters of the key, shown so it can be recognised
    key_hash = Column(String(64), unique=True, nullable=False, index=True)
    scope = Column(String(10), nullable=False, default="read")
    allowed_ips = Column(Text, nullable=True)  # comma-separated IPs/CIDRs; null = any address
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    last_used_at = Column(DateTime, nullable=True)
    last_used_ip = Column(String(45), nullable=True)
    revoked_at = Column(DateTime, nullable=True)

    user = relationship("User")


class HiddenDuplicate(Base):
    """A duplicate warning on the dashboard that an admin marked as "Not a duplicate"."""
    __tablename__ = "hidden_duplicates"

    key = Column(String(64), primary_key=True)  # duplicates.group_key
    hidden_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
