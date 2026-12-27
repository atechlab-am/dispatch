"""Stripe webhook receiver.

Deliberately its own router: this is the only endpoint in the entire app with
zero auth dependency (Stripe's servers call it, not a logged-in user). Signature
verification via STRIPE_WEBHOOK_SECRET is the sole gate — if that secret isn't
configured, the endpoint refuses to accept anything rather than trusting an
unverified payload.

What gets credited to an invoice:
  * only sessions Stripe reports as actually *paid* (a completed Checkout session can still be
    awaiting a delayed payment method; those are credited by `checkout.session.async_payment_succeeded`),
  * only in the configured currency (STRIPE_CURRENCY),
  * each Stripe payment intent at most once — replays and concurrent deliveries are both safe.

Money going back out (`charge.refunded`, `charge.dispute.created`) is NOT written to the ledger: refunds and
credit notes are not modelled yet, so these events only notify staff (once per distinct event) that an invoice
needs a human decision. `checkout.session.expired` clears the dead session id stored on the invoice.
"""
import logging
from datetime import datetime, timezone
from decimal import Decimal

import stripe
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from .. import config
from ..timeutil import office_today
from ..database import SessionLocal
from ..models.models import Invoice, InvoicePayment, InvoiceStatus, Notification, User, UserRole
from ..notifications import create_notification
from .invoices import _apply_payment_and_maybe_mark_paid, _balance, _money

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payments", tags=["payments"])

# Events that carry a Checkout session whose money has actually arrived.
_PAYMENT_EVENTS = {"checkout.session.completed", "checkout.session.async_payment_succeeded"}
_REVERSAL_KIND = "invoice_payment_attention"


@router.post("/webhook")
async def stripe_webhook(request: Request):
    if not config.STRIPE_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Online payments are not configured")

    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig_header, config.STRIPE_WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(status_code=400, detail="Invalid signature")

    # The handlers use dict methods, which the library's own objects don't have (AttributeError on .get).
    obj = event["data"]["object"]
    if isinstance(obj, stripe.StripeObject):
        obj = obj.to_dict()

    if event["type"] in _PAYMENT_EVENTS:
        # Database work is blocking — keep it off the event loop.
        await run_in_threadpool(_handle_checkout_paid, obj)
    elif event["type"] == "checkout.session.expired":
        await run_in_threadpool(_handle_checkout_expired, obj)
    elif event["type"] == "charge.refunded":
        await run_in_threadpool(_handle_charge_refunded, obj)
    elif event["type"] == "charge.dispute.created":
        await run_in_threadpool(_handle_dispute_created, obj)

    return {"received": True}


def _handle_checkout_paid(session: dict) -> None:
    invoice_id = (session.get("metadata") or {}).get("invoice_id")
    payment_intent = session.get("payment_intent")
    if not invoice_id:
        return

    if session.get("payment_status") != "paid":
        logger.info("Stripe session for %s is not paid yet (%s); waiting for async_payment_succeeded",
                    invoice_id, session.get("payment_status"))
        return
    currency = (session.get("currency") or "").lower()
    if currency != config.STRIPE_CURRENCY:
        logger.error("Ignoring Stripe payment for %s: currency %r, expected %r", invoice_id, currency, config.STRIPE_CURRENCY)
        return

    db = SessionLocal()
    try:
        # Idempotency: Stripe retries deliveries, so a payment already recorded for this
        # payment_intent means this event was already processed.
        if payment_intent and db.query(InvoicePayment).filter(
            InvoicePayment.stripe_payment_intent_id == payment_intent
        ).first():
            return

        inv = db.query(Invoice).filter(Invoice.id == invoice_id).with_for_update(of=Invoice).first()
        if not inv:
            logger.error("Stripe payment %s references unknown invoice %s", payment_intent, invoice_id)
            return

        amount = _money(Decimal(session.get("amount_total") or 0) / 100)
        if amount <= 0:
            return

        balance = _balance(inv)
        problem = None
        if inv.status == InvoiceStatus.void:
            problem = "was paid online after it was voided"
        elif amount > balance:
            problem = f"was overpaid online (${amount} received, ${max(balance, Decimal('0'))} was due)"

        payment = InvoicePayment(
            invoice_id=inv.id,
            amount=amount,
            method="stripe",
            note="Paid online via Stripe" + (f" — {problem}" if problem else ""),
            payment_date=office_today(),
            recorded_by=None,
            stripe_payment_intent_id=payment_intent,
            created_at=datetime.now(timezone.utc),
        )
        # The money is real, so it is always recorded; the notification tells staff to refund any excess.
        _apply_payment_and_maybe_mark_paid(inv, payment, db, actor_id=None, actor_label="Stripe")
        if problem and inv.created_by:
            create_notification(db, user_id=inv.created_by, ticket_id=None, kind="invoice_payment_attention",
                                message=f"Invoice {inv.id} {problem} — review it and refund if needed")
        db.commit()
    except IntegrityError:
        # A concurrent delivery of the same event won the race on the unique payment-intent index.
        db.rollback()
        logger.info("Stripe payment %s was already recorded by a concurrent delivery", payment_intent)
    finally:
        db.close()


def _handle_checkout_expired(session: dict) -> None:
    """An unpaid Checkout session timed out: forget it so the invoice no longer points at a dead session."""
    session_id = session.get("id")
    invoice_id = (session.get("metadata") or {}).get("invoice_id")
    if not session_id or not invoice_id:
        return
    db = SessionLocal()
    try:
        inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        # Only clear it if it is still the session that expired — a newer session must not be wiped.
        if inv and inv.stripe_checkout_session_id == session_id:
            inv.stripe_checkout_session_id = None
            db.commit()
    finally:
        db.close()


def _cents(value) -> Decimal:
    return _money(Decimal(value or 0) / 100)


def _notify_reversal(payment_intent: str | None, message: str) -> None:
    """Tell staff about money that went back out. Idempotent: an identical message already sent to a user is
    not sent again, so Stripe's retries do not spam (a further partial refund changes the amount, so it does)."""
    if not payment_intent:
        logger.warning("Stripe reversal without a payment intent: %s", message)
        return
    db = SessionLocal()
    try:
        payment = db.query(InvoicePayment).filter(InvoicePayment.stripe_payment_intent_id == payment_intent).first()
        inv = db.query(Invoice).filter(Invoice.id == payment.invoice_id).first() if payment else None
        if not inv:
            logger.warning("Stripe reversal for unknown payment intent %s: %s", payment_intent, message)
            return
        text = message.format(invoice=inv.id)[:500]
        recipients = [inv.created_by] if inv.created_by else [
            u.id for u in db.query(User.id).filter(User.role == UserRole.admin, User.active == True).all()  # noqa: E712
        ]
        for uid in recipients:
            if not db.query(Notification.id).filter(Notification.user_id == uid, Notification.kind == _REVERSAL_KIND,
                                                    Notification.message == text).first():
                create_notification(db, user_id=uid, ticket_id=None, kind=_REVERSAL_KIND, message=text)
        db.commit()
    finally:
        db.close()


def _handle_charge_refunded(charge: dict) -> None:
    refunded = _cents(charge.get("amount_refunded"))
    total = _cents(charge.get("amount"))
    if refunded <= 0:
        return
    _notify_reversal(
        charge.get("payment_intent"),
        f"Stripe refunded ${refunded} of ${total} on invoice {{invoice}} (charge {charge.get('id')}). "
        "The invoice still shows the payment — review it and adjust.",
    )


def _handle_dispute_created(dispute: dict) -> None:
    amount = _cents(dispute.get("amount"))
    reason = (dispute.get("reason") or "unknown").replace("_", " ")
    _notify_reversal(
        dispute.get("payment_intent"),
        f"Stripe dispute ({reason}) opened for ${amount} on invoice {{invoice}} (dispute {dispute.get('id')}). "
        "Respond in the Stripe dashboard before the deadline.",
    )
