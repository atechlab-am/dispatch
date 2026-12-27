from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Optional
from pydantic import AfterValidator, BaseModel, EmailStr, Field
from .timeutil import UtcDatetime
from .models.models import TicketType, TicketStatus, TicketPriority, ClientType, TravelFee, WorkLocation, ServiceLineType, UserRole, RecurringInterval


def _two_decimals(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# The database keeps two decimals. Rounding on the way in means totals are computed from what is stored,
# so saving the same document again never changes an amount.
Amount = Annotated[float, Field(ge=-99_999_999.99, le=99_999_999.99, allow_inf_nan=False), AfterValidator(_two_decimals)]
Hours = Annotated[float, Field(ge=-9_999.99, le=9_999.99, allow_inf_nan=False), AfterValidator(_two_decimals)]


# ─── Auth ─────────────────────────────────────────────────────────────────────

class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class LoginResultOut(BaseModel):
    """Returned by POST /auth/login. Either `access_token`/`refresh_token` are
    set (2FA not required or not enabled for this user), or `requires_2fa` is
    true and `login_token` must be exchanged via /auth/login/2fa."""
    requires_2fa: bool = False
    login_token: Optional[str] = None
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    token_type: str = "bearer"


class Verify2FAIn(BaseModel):
    login_token: str
    code: str = Field(..., max_length=20)


class RefreshIn(BaseModel):
    refresh_token: str


class LogoutIn(BaseModel):
    # Signs out this session only. Without it every session of the account is signed out.
    refresh_token: Optional[str] = Field(None, max_length=256)


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: str
    active: bool
    totp_enabled: bool = False
    backup_codes_remaining: Optional[int] = None   # only filled in by /auth/me, and only with 2FA on

    model_config = {"from_attributes": True}


# ─── Service lines ────────────────────────────────────────────────────────────

class ServiceLineIn(BaseModel):
    service_id: str
    name: str
    type: ServiceLineType
    rate: Amount = 0
    base: Amount = 0
    per_unit: Amount = 0
    per_unit_label: str = ""
    unit_label: str = "unit"
    qty: int = 1
    extra_qty: int = 0


class ServiceLineOut(ServiceLineIn):
    id: int

    model_config = {"from_attributes": True}


# ─── Hour logs ────────────────────────────────────────────────────────────────

class HourLogIn(BaseModel):
    date: date
    hours: Hours
    rate: Amount
    description: str = ""


class HourLogOut(HourLogIn):
    id: int
    started_at: Optional[UtcDatetime] = None
    ended_at: Optional[UtcDatetime] = None
    is_running: bool = False

    model_config = {"from_attributes": True}


# ─── Materials used on a ticket ───────────────────────────────────────────────

class TicketMaterialIn(BaseModel):
    material_id: Optional[int] = None
    name: str = Field(..., max_length=255)
    unit_price: Amount = 0
    qty: int = Field(1, ge=1, le=1_000_000)


class TicketMaterialOut(TicketMaterialIn):
    id: int

    model_config = {"from_attributes": True}


# ─── Tickets ──────────────────────────────────────────────────────────────────

class TicketIn(BaseModel):
    client_id: Optional[int] = None
    assigned_to: Optional[int] = None
    ticket_type: TicketType = TicketType.incident
    status: TicketStatus = TicketStatus.open
    priority: TicketPriority = TicketPriority.medium
    client_type: ClientType = ClientType.business
    client_name: str = Field("", max_length=255)
    client_email: str = Field("", max_length=255)
    client_phone: str = Field("", max_length=50)
    client_address: str = Field("", max_length=500)
    title: str = Field("", max_length=500)
    description: str = Field("", max_length=20000)
    internal_notes: str = Field("", max_length=20000)
    travel_fee: TravelFee = TravelFee.none
    work_location: WorkLocation = WorkLocation.on_site
    needs_scheduling: bool = True
    service_lines: list[ServiceLineIn] = Field(default=[], max_length=100)
    hour_logs: list[HourLogIn] = Field(default=[], max_length=500)
    materials_used: list[TicketMaterialIn] = Field(default=[], max_length=200)


class TicketUpdate(TicketIn):
    # The `revision` this edit started from. When it no longer matches, the update is refused with
    # 409 instead of undoing someone else's change. Leave it out to overwrite without checking.
    expected_revision: Optional[str] = Field(None, max_length=64)


class TicketOut(BaseModel):
    id: str
    revision: str
    client_id: Optional[int] = None
    assigned_to: Optional[int] = None
    ticket_type: TicketType
    status: TicketStatus
    priority: TicketPriority
    client_type: ClientType
    client_name: str
    client_email: str
    client_phone: str
    client_address: str
    title: str
    description: str
    internal_notes: str
    travel_fee: TravelFee
    work_location: WorkLocation
    needs_scheduling: bool
    billing_status: Optional[str] = "unbilled"
    created_at: UtcDatetime
    updated_at: UtcDatetime
    created_by: Optional[int] = None
    sla_response_due: Optional[UtcDatetime] = None
    sla_resolution_due: Optional[UtcDatetime] = None
    first_response_at: Optional[UtcDatetime] = None
    sla_paused_at: Optional[UtcDatetime] = None
    service_lines: list[ServiceLineOut] = []
    hour_logs: list[HourLogOut] = []
    materials_used: list[TicketMaterialOut] = []

    model_config = {"from_attributes": True}


class TicketListItem(BaseModel):
    id: str
    ticket_type: TicketType
    status: TicketStatus
    priority: TicketPriority
    client_type: ClientType
    client_name: str
    title: str
    billing_status: Optional[str] = "unbilled"
    created_at: UtcDatetime
    updated_at: UtcDatetime
    created_by: Optional[int] = None
    assigned_to: Optional[int] = None
    sla_response_due: Optional[UtcDatetime] = None
    sla_resolution_due: Optional[UtcDatetime] = None
    sla_paused_at: Optional[UtcDatetime] = None
    first_response_at: Optional[UtcDatetime] = None
    grand_total: float = 0
    work_location: WorkLocation
    needs_scheduling: bool

    model_config = {"from_attributes": True}


class TicketsPage(BaseModel):
    items: list[TicketListItem]
    total: int
    page: int
    page_size: int


# ─── Comments ─────────────────────────────────────────────────────────────────

class CommentIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=10000)
    is_internal: bool = False


class CommentOut(BaseModel):
    id: int
    ticket_id: str
    author_id: Optional[int] = None
    author_name: str
    author_label: Optional[str] = None
    body: str
    is_internal: bool
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


# ─── Audit log ────────────────────────────────────────────────────────────────

class AuditLogOut(BaseModel):
    id: int
    ticket_id: Optional[str] = None
    actor_label: str
    action: str
    field: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


# ─── Notifications ────────────────────────────────────────────────────────────

class NotificationOut(BaseModel):
    id: int
    ticket_id: Optional[str] = None
    kind: str
    message: str
    read: bool
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


# ─── Templates ────────────────────────────────────────────────────────────────

class TemplateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    ticket_type: TicketType = TicketType.incident
    client_type: ClientType = ClientType.business
    priority: TicketPriority = TicketPriority.medium
    title: str = Field("", max_length=500)
    description: str = Field("", max_length=20000)
    internal_notes: str = Field("", max_length=20000)
    travel_fee: TravelFee = TravelFee.none


class TemplateOut(TemplateIn):
    id: int
    created_by: int
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


# ─── Attachments ──────────────────────────────────────────────────────────────

class AttachmentOut(BaseModel):
    id: int
    ticket_id: str
    filename: str
    original_name: str
    mime_type: str
    size: int
    uploaded_by: int
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


# ─── Recurring tickets ────────────────────────────────────────────────────────

class RecurringIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    active: bool = True
    interval: RecurringInterval
    ticket_type: TicketType = TicketType.incident
    client_type: ClientType = ClientType.business
    priority: TicketPriority = TicketPriority.medium
    client_id: Optional[int] = None
    client_name: str = Field("", max_length=255)
    client_email: str = Field("", max_length=255)
    client_phone: str = Field("", max_length=50)
    client_address: str = Field("", max_length=500)
    title: str = Field("", max_length=500)
    description: str = Field("", max_length=20000)
    internal_notes: str = Field("", max_length=20000)
    travel_fee: TravelFee = TravelFee.none
    assigned_to: Optional[int] = None


class RecurringOut(RecurringIn):
    id: int
    next_run: UtcDatetime
    last_ticket_id: Optional[str] = None
    consecutive_failures: int = 0
    last_error: Optional[str] = None
    created_by: int
    created_at: UtcDatetime

    model_config = {"from_attributes": True}


# ─── Recurring invoices ───────────────────────────────────────────────────────

class RecurringInvoiceLineIn(BaseModel):
    description: str = Field("", max_length=500)
    qty: Amount = 1
    unit_price: Amount = 0


class RecurringInvoiceLineOut(RecurringInvoiceLineIn):
    id: int

    model_config = {"from_attributes": True}


class RecurringInvoiceIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    active: bool = True
    interval: RecurringInterval
    client_id: Optional[int] = None
    client_name: str = Field("", max_length=255)
    client_email: str = Field("", max_length=255)
    client_address: str = Field("", max_length=1000)
    tax_rate: float = Field(0, ge=0, le=1)   # a fraction: 0.13 is 13%
    notes: str = Field("", max_length=5000)
    auto_send: bool = False
    lines: list[RecurringInvoiceLineIn] = Field(default=[], max_length=200)


class RecurringInvoiceOut(BaseModel):
    id: int
    name: str
    active: bool
    interval: RecurringInterval
    client_id: Optional[int] = None
    client_name: str
    client_email: str
    client_address: str
    tax_rate: float
    notes: str
    auto_send: bool
    next_run: UtcDatetime
    last_invoice_id: Optional[str] = None
    consecutive_failures: int = 0
    last_error: Optional[str] = None
    created_by: int
    created_at: UtcDatetime
    lines: list[RecurringInvoiceLineOut] = []

    model_config = {"from_attributes": True}


# ─── Appointments ─────────────────────────────────────────────────────────────

class AppointmentIn(BaseModel):
    # Exactly one of ticket_id/lead_id must be set — validated in the router
    # (a clearer 422 message there than a generic Pydantic model-validator).
    ticket_id: Optional[str] = None
    lead_id: Optional[int] = None
    technician_id: int
    start_at: datetime
    end_at: datetime
    notes: str = Field("", max_length=2000)


class AppointmentOut(BaseModel):
    id: int
    ticket_id: Optional[str] = None
    lead_id: Optional[int] = None
    technician_id: int
    start_at: UtcDatetime
    end_at: UtcDatetime
    notes: str
    created_by: int
    created_at: UtcDatetime
    ticket_title: str = ""
    lead_business_name: str = ""
    technician_name: str = ""

    model_config = {"from_attributes": True}
