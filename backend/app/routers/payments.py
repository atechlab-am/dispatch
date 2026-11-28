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
"""
import logging
from datetime import datetime, timezone
from decimal import Decimal

import stripe
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from .. import config
from ..database import SessionLocal
from ..models.models import Invoice, InvoicePayment, InvoiceStatus
from ..notifications import create_notification
from .invoices import _apply_payment_and_maybe_mark_paid, _balance, _money

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payments", tags=["payments"])

# Events that carry a Checkout session whose money has actually arrived.
_PAYMENT_EVENTS = {"checkout.session.completed", "checkout.session.async_payment_succeeded"}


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

    if event["type"] in _PAYMENT_EVENTS:
        # Database work is blocking — keep it off the event loop.
        await run_in_threadpool(_handle_checkout_paid, event["data"]["object"])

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

        inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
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
            payment_date=datetime.now(timezone.utc).date(),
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
