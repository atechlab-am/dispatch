"""Tests for Stripe online payments: portal checkout session creation and the
webhook receiver. Stripe's SDK is always mocked — these tests never call the
real Stripe API."""
import itertools
import pytest
from unittest.mock import patch, MagicMock

from app import config
from .conftest import activate_portal

_email_counter = itertools.count()


@pytest.fixture()
def paid_client_setup(client, admin_headers):
    """A client with a portal account and an invoice with an outstanding balance."""
    n = next(_email_counter)
    r = client.post("/api/clients", json={
        "name": "Payer Co", "email": "payer@example.com", "phone": "", "address": "",
        "client_type": "business", "company": f"Payer Co {n}", "notes": "",
    }, headers=admin_headers)
    client_id = r.json()["id"]

    r = client.post("/api/portal/accounts", json={
        "client_id": client_id, "email": f"portaluser{n}@payer.com", "name": "Portal User", "password": "portalpass123",
    }, headers=admin_headers)
    assert r.status_code == 201
    activate_portal(f"portaluser{n}@payer.com")

    r = client.post("/api/invoices", json={
        "client_id": client_id, "client_name": "Payer Co", "client_email": "payer@example.com",
        "client_address": "", "status": "Sent", "issue_date": "2026-06-01", "due_date": "2026-06-30",
        "notes": "", "tax_rate": 0, "lines": [{"description": "Work", "qty": 1, "unit_price": 100, "amount": 100}],
    }, headers=admin_headers)
    invoice_id = r.json()["id"]

    r = client.post("/api/portal/auth/login", json={"email": f"portaluser{n}@payer.com", "password": "portalpass123"})
    assert r.status_code == 200
    portal_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    return {"client_id": client_id, "invoice_id": invoice_id, "portal_headers": portal_headers}


def _mock_stripe_session(url="https://checkout.stripe.com/test-session"):
    session = MagicMock()
    session.id = "cs_test_123"
    session.url = url
    return session


def test_checkout_session_created_for_payable_invoice(client, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_fake")
    with patch("stripe.checkout.Session.create", return_value=_mock_stripe_session()) as mock_create:
        r = client.post(
            f"/api/portal/invoices/{paid_client_setup['invoice_id']}/checkout",
            headers=paid_client_setup["portal_headers"],
        )
    assert r.status_code == 200
    assert r.json()["checkout_url"] == "https://checkout.stripe.com/test-session"
    mock_create.assert_called_once()


def test_checkout_session_requires_stripe_configured(client, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "")
    r = client.post(
        f"/api/portal/invoices/{paid_client_setup['invoice_id']}/checkout",
        headers=paid_client_setup["portal_headers"],
    )
    assert r.status_code == 503


def test_checkout_session_rejects_other_clients_invoice(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_fake")
    # A second, unrelated client + portal account
    r = client.post("/api/clients", json={
        "name": "Other Co", "email": "other@example.com", "phone": "", "address": "",
        "client_type": "business", "company": "Other Co", "notes": "",
    }, headers=admin_headers)
    other_client_id = r.json()["id"]
    client.post("/api/portal/accounts", json={
        "client_id": other_client_id, "email": "other@portal.com", "name": "Other User", "password": "otherpass123",
    }, headers=admin_headers)
    activate_portal("other@portal.com")
    r = client.post("/api/portal/auth/login", json={"email": "other@portal.com", "password": "otherpass123"})
    other_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    with patch("stripe.checkout.Session.create", return_value=_mock_stripe_session()):
        r = client.post(
            f"/api/portal/invoices/{paid_client_setup['invoice_id']}/checkout",
            headers=other_headers,
        )
    assert r.status_code == 404


def test_checkout_session_rejects_already_paid_invoice(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_fake")
    client.post(f"/api/invoices/{paid_client_setup['invoice_id']}/payments", json={
        "amount": 100, "method": "cash", "note": "", "payment_date": "2026-06-15",
    }, headers=admin_headers)

    with patch("stripe.checkout.Session.create", return_value=_mock_stripe_session()):
        r = client.post(
            f"/api/portal/invoices/{paid_client_setup['invoice_id']}/checkout",
            headers=paid_client_setup["portal_headers"],
        )
    assert r.status_code == 400


def test_draft_invoice_hidden_from_portal_list(client, admin_headers, paid_client_setup, monkeypatch):
    # A second invoice for the same client, left in Draft (never Sent)
    r = client.post("/api/invoices", json={
        "client_id": paid_client_setup["client_id"], "client_name": "Payer Co", "client_email": "payer@example.com",
        "client_address": "", "status": "Draft", "issue_date": "2026-06-01", "notes": "", "tax_rate": 0,
        "lines": [{"description": "Draft work", "qty": 1, "unit_price": 200, "amount": 200}],
    }, headers=admin_headers)
    draft_invoice_id = r.json()["id"]

    r = client.get("/api/portal/invoices", headers=paid_client_setup["portal_headers"])
    assert r.status_code == 200
    ids = [inv["id"] for inv in r.json()]
    assert draft_invoice_id not in ids
    assert paid_client_setup["invoice_id"] in ids  # the Sent invoice still shows


def test_draft_invoice_detail_hidden_from_portal(client, admin_headers, paid_client_setup):
    r = client.post("/api/invoices", json={
        "client_id": paid_client_setup["client_id"], "client_name": "Payer Co", "client_email": "payer@example.com",
        "client_address": "", "status": "Draft", "issue_date": "2026-06-01", "notes": "", "tax_rate": 0,
        "lines": [{"description": "Draft work", "qty": 1, "unit_price": 200, "amount": 200}],
    }, headers=admin_headers)
    draft_invoice_id = r.json()["id"]

    r = client.get(f"/api/portal/invoices/{draft_invoice_id}", headers=paid_client_setup["portal_headers"])
    assert r.status_code == 404

    r = client.get(f"/api/portal/invoices/{draft_invoice_id}/pdf", headers=paid_client_setup["portal_headers"])
    assert r.status_code == 404


def test_checkout_session_rejects_draft_invoice(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_fake")
    r = client.post("/api/invoices", json={
        "client_id": paid_client_setup["client_id"], "client_name": "Payer Co", "client_email": "payer@example.com",
        "client_address": "", "status": "Draft", "issue_date": "2026-06-01", "notes": "", "tax_rate": 0,
        "lines": [{"description": "Draft work", "qty": 1, "unit_price": 200, "amount": 200}],
    }, headers=admin_headers)
    draft_invoice_id = r.json()["id"]

    with patch("stripe.checkout.Session.create", return_value=_mock_stripe_session()):
        r = client.post(
            f"/api/portal/invoices/{draft_invoice_id}/checkout",
            headers=paid_client_setup["portal_headers"],
        )
    assert r.status_code == 404


# ─── Webhook ──────────────────────────────────────────────────────────────────

def _checkout_completed_event(invoice_id, payment_intent="pi_test_123", amount_total=10000):
    return {
        "type": "checkout.session.completed",
        "data": {"object": {
            "metadata": {"invoice_id": invoice_id},
            "payment_intent": payment_intent,
            "amount_total": amount_total,
            "payment_status": "paid",
            "currency": "cad",
        }},
    }


def test_webhook_requires_secret_configured(client, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "")
    r = client.post("/api/payments/webhook", content=b"{}", headers={"stripe-signature": "sig"})
    assert r.status_code == 503


def test_webhook_rejects_invalid_signature(client, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    import stripe
    with patch("stripe.Webhook.construct_event", side_effect=stripe.SignatureVerificationError("bad sig", "sig")):
        r = client.post("/api/payments/webhook", content=b"{}", headers={"stripe-signature": "bad"})
    assert r.status_code == 400


def test_webhook_creates_payment_with_null_recorded_by(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    event = _checkout_completed_event(paid_client_setup["invoice_id"])
    with patch("stripe.Webhook.construct_event", return_value=event):
        r = client.post("/api/payments/webhook", content=b"{}", headers={"stripe-signature": "sig"})
    assert r.status_code == 200

    payments = client.get(f"/api/invoices/{paid_client_setup['invoice_id']}/payments", headers=admin_headers).json()
    stripe_payments = [p for p in payments if p["method"] == "stripe"]
    assert len(stripe_payments) == 1
    assert stripe_payments[0]["recorded_by"] is None

    inv = client.get(f"/api/invoices/{paid_client_setup['invoice_id']}", headers=admin_headers).json()
    assert inv["status"] == "Paid"


def test_webhook_is_idempotent_on_replay(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    event = _checkout_completed_event(paid_client_setup["invoice_id"], payment_intent="pi_replay_test")
    with patch("stripe.Webhook.construct_event", return_value=event):
        r1 = client.post("/api/payments/webhook", content=b"{}", headers={"stripe-signature": "sig"})
        r2 = client.post("/api/payments/webhook", content=b"{}", headers={"stripe-signature": "sig"})
    assert r1.status_code == 200
    assert r2.status_code == 200

    payments = client.get(f"/api/invoices/{paid_client_setup['invoice_id']}/payments", headers=admin_headers).json()
    matching = [p for p in payments if p.get("recorded_by") is None and p["method"] == "stripe"]
    assert len(matching) == 1


# ─── Webhook hardening ────────────────────────────────────────────────────────

def _post_event(client, event):
    with patch("stripe.Webhook.construct_event", return_value=event):
        return client.post("/api/payments/webhook", content=b"{}", headers={"stripe-signature": "sig"})


def _payments(client, admin_headers, invoice_id):
    return client.get(f"/api/invoices/{invoice_id}/payments", headers=admin_headers).json()


def _event(invoice_id, intent, **session):
    base = {"metadata": {"invoice_id": invoice_id}, "payment_intent": intent, "amount_total": 10000,
            "payment_status": "paid", "currency": "cad"}
    return {"type": session.pop("event_type", "checkout.session.completed"), "data": {"object": {**base, **session}}}


def test_an_unpaid_checkout_session_is_not_credited_until_it_actually_pays(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    # Completed but awaiting a delayed payment method (e.g. bank debit): no money yet
    assert _post_event(client, _event(iid, "pi_delayed", payment_status="unpaid")).status_code == 200
    assert _payments(client, admin_headers, iid) == []
    assert client.get(f"/api/invoices/{iid}", headers=admin_headers).json()["status"] == "Sent"

    # …and the later async confirmation credits it
    assert _post_event(client, _event(iid, "pi_delayed", event_type="checkout.session.async_payment_succeeded")).status_code == 200
    assert len(_payments(client, admin_headers, iid)) == 1
    assert client.get(f"/api/invoices/{iid}", headers=admin_headers).json()["status"] == "Paid"


def test_a_payment_in_the_wrong_currency_is_not_credited(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    assert _post_event(client, _event(iid, "pi_usd", currency="usd")).status_code == 200
    assert _payments(client, admin_headers, iid) == []


def test_currency_is_configurable(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    monkeypatch.setattr(config, "STRIPE_CURRENCY", "usd")
    iid = paid_client_setup["invoice_id"]
    assert _post_event(client, _event(iid, "pi_usd_ok", currency="USD")).status_code == 200
    assert len(_payments(client, admin_headers, iid)) == 1


def test_an_overpayment_is_recorded_and_flagged_for_a_refund(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    assert _post_event(client, _event(iid, "pi_over", amount_total=15000)).status_code == 200
    pay = _payments(client, admin_headers, iid)
    assert len(pay) == 1 and float(pay[0]["amount"]) == 150
    assert "overpaid" in pay[0]["note"]
    assert client.get(f"/api/invoices/{iid}", headers=admin_headers).json()["status"] == "Paid"
    notes = client.get("/api/notifications", headers=admin_headers).json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any("overpaid" in n["message"] and iid in n["message"] for n in items)


def test_a_payment_on_a_voided_invoice_is_recorded_without_reviving_it(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    inv = client.get(f"/api/invoices/{iid}", headers=admin_headers).json()
    payload = {k: inv[k] for k in ["client_id", "client_name", "client_email", "client_address", "issue_date",
                                    "due_date", "notes", "tax_rate"]}
    payload.update(status="Void", lines=[{"description": l["description"], "qty": l["qty"], "unit_price": l["unit_price"],
                                          "amount": l["amount"]} for l in inv["lines"]])
    assert client.put(f"/api/invoices/{iid}", headers=admin_headers, json=payload).status_code == 200

    assert _post_event(client, _event(iid, "pi_void")).status_code == 200
    pay = _payments(client, admin_headers, iid)
    assert len(pay) == 1 and "voided" in pay[0]["note"]                       # money taken is never silently dropped
    assert client.get(f"/api/invoices/{iid}", headers=admin_headers).json()["status"] == "Void"


def test_zero_amount_sessions_are_ignored(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    assert _post_event(client, _event(iid, "pi_zero", amount_total=0)).status_code == 200
    assert _payments(client, admin_headers, iid) == []


def test_a_concurrent_duplicate_delivery_is_absorbed_by_the_unique_index(client, admin_headers, paid_client_setup, monkeypatch):
    """Two deliveries of the same event can both pass the 'already recorded?' check; the unique
    payment-intent index then rejects the second insert, which must not become a 500 (Stripe would retry)."""
    from sqlalchemy.orm import Query
    from app.models.models import InvoicePayment
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    assert _post_event(client, _event(iid, "pi_race")).status_code == 200      # the "other" delivery got there first

    real_first = Query.first

    def blind_first(self):
        if any(d.get("entity") is InvoicePayment for d in self.column_descriptions):
            return None                                                         # this delivery's check misses it
        return real_first(self)

    monkeypatch.setattr(Query, "first", blind_first)
    r = _post_event(client, _event(iid, "pi_race"))
    monkeypatch.undo()
    assert r.status_code == 200
    assert len(_payments(client, admin_headers, iid)) == 1


def test_bad_signature_is_a_400_with_the_current_exception_class(client, monkeypatch):
    import stripe
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    assert hasattr(stripe, "SignatureVerificationError")
    with patch("stripe.Webhook.construct_event", side_effect=stripe.SignatureVerificationError("bad", "sig")):
        assert client.post("/api/payments/webhook", content=b"{}", headers={"stripe-signature": "x"}).status_code == 400


# ─── Checkout: exact cents, configurable currency ─────────────────────────────

def _checkout_kwargs(client, setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_fake")
    with patch("stripe.checkout.Session.create", return_value=_mock_stripe_session()) as mock_create:
        r = client.post(f"/api/portal/invoices/{setup['invoice_id']}/checkout", headers=setup["portal_headers"])
    assert r.status_code == 200, r.text
    return mock_create.call_args.kwargs["line_items"][0]["price_data"]


def test_checkout_uses_the_configured_currency(client, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_CURRENCY", "usd")
    assert _checkout_kwargs(client, paid_client_setup, monkeypatch)["currency"] == "usd"


def test_checkout_amount_is_the_exact_balance_in_cents(client, admin_headers, paid_client_setup, monkeypatch):
    iid = paid_client_setup["invoice_id"]
    inv = client.get(f"/api/invoices/{iid}", headers=admin_headers).json()
    payload = {k: inv[k] for k in ["client_id", "client_name", "client_email", "client_address", "issue_date",
                                    "due_date", "notes", "tax_rate", "status"]}
    payload["lines"] = [{"description": "Odd cents", "qty": 1, "unit_price": 0.57, "amount": 0.57}]   # 0.57*100 = 56.99999…
    assert client.put(f"/api/invoices/{iid}", headers=admin_headers, json=payload).status_code == 200
    assert _checkout_kwargs(client, paid_client_setup, monkeypatch)["unit_amount"] == 57


# ─── Refunds, disputes and expired sessions ───────────────────────────────────

def _attention(invoice_id):
    from app import database
    from app.models.models import Notification
    db = database.SessionLocal()
    try:
        return [n.message for n in db.query(Notification).filter(Notification.kind == "invoice_payment_attention").all()
                if invoice_id in n.message]
    finally:
        db.close()


def _paid_via_stripe(client, setup, intent):
    assert _post_event(client, _event(setup["invoice_id"], intent)).status_code == 200


def _charge_refunded(intent, refunded=10000, total=10000, charge="ch_1"):
    return {"type": "charge.refunded", "data": {"object": {
        "id": charge, "payment_intent": intent, "amount": total, "amount_refunded": refunded}}}


def test_a_refund_notifies_staff_once_and_leaves_the_ledger_alone(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    _paid_via_stripe(client, paid_client_setup, "pi_refund")
    assert _post_event(client, _charge_refunded("pi_refund")).status_code == 200
    assert _post_event(client, _charge_refunded("pi_refund")).status_code == 200   # Stripe retry
    msgs = _attention(iid)
    assert len(msgs) == 1 and "refunded $100.00 of $100.00" in msgs[0]
    assert len(_payments(client, admin_headers, iid)) == 1                          # accounting untouched
    assert client.get(f"/api/invoices/{iid}", headers=admin_headers).json()["status"] == "Paid"


def test_a_further_partial_refund_notifies_again(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    _paid_via_stripe(client, paid_client_setup, "pi_partial")
    _post_event(client, _charge_refunded("pi_partial", refunded=2500))
    _post_event(client, _charge_refunded("pi_partial", refunded=6000))
    assert len(_attention(iid)) == 2


def test_a_zero_refund_or_unknown_payment_intent_is_ignored(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    _paid_via_stripe(client, paid_client_setup, "pi_noop")
    assert _post_event(client, _charge_refunded("pi_noop", refunded=0)).status_code == 200
    assert _post_event(client, _charge_refunded("pi_never_seen")).status_code == 200
    assert _post_event(client, _charge_refunded(None)).status_code == 200
    assert _attention(iid) == []


def test_a_dispute_notifies_staff_with_the_reason(client, admin_headers, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    _paid_via_stripe(client, paid_client_setup, "pi_dispute")
    event = {"type": "charge.dispute.created", "data": {"object": {
        "id": "dp_1", "payment_intent": "pi_dispute", "amount": 10000, "reason": "product_not_received"}}}
    assert _post_event(client, event).status_code == 200
    assert _post_event(client, event).status_code == 200
    msgs = _attention(iid)
    assert len(msgs) == 1 and "product not received" in msgs[0] and "$100.00" in msgs[0] and "dp_1" in msgs[0]


def _set_session_id(invoice_id, value):
    from app import database
    from app.models.models import Invoice
    db = database.SessionLocal()
    try:
        db.query(Invoice).filter(Invoice.id == invoice_id).update({"stripe_checkout_session_id": value})
        db.commit()
    finally:
        db.close()


def _session_id(invoice_id):
    from app import database
    from app.models.models import Invoice
    db = database.SessionLocal()
    try:
        return db.query(Invoice).filter(Invoice.id == invoice_id).first().stripe_checkout_session_id
    finally:
        db.close()


def _expired(invoice_id, session_id):
    return {"type": "checkout.session.expired", "data": {"object": {
        "id": session_id, "metadata": {"invoice_id": invoice_id} if invoice_id else {}}}}


def test_an_expired_checkout_session_is_forgotten(client, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    _set_session_id(iid, "cs_dead")
    assert _post_event(client, _expired(iid, "cs_dead")).status_code == 200
    assert _session_id(iid) is None


def test_an_expired_old_session_does_not_wipe_a_newer_one(client, paid_client_setup, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    _set_session_id(iid, "cs_new")
    assert _post_event(client, _expired(iid, "cs_old")).status_code == 200
    assert _session_id(iid) == "cs_new"


def test_an_expired_session_without_an_invoice_is_ignored(client, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    assert _post_event(client, _expired(None, "cs_x")).status_code == 200
    assert _post_event(client, _expired("NOPE-1", "cs_x")).status_code == 200


def test_a_really_signed_webhook_records_the_payment(client, admin_headers, paid_client_setup, monkeypatch):
    """No mock: the library returns its own object type here, which is not a dict."""
    import hashlib, hmac, json, time
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    iid = paid_client_setup["invoice_id"]
    body = json.dumps({"id": "evt_1", "object": "event", **_event(iid, "pi_signed")})
    stamp = int(time.time())
    sig = hmac.new(b"whsec_test", f"{stamp}.{body}".encode(), hashlib.sha256).hexdigest()
    r = client.post("/api/payments/webhook", content=body, headers={"stripe-signature": f"t={stamp},v1={sig}"})
    assert r.status_code == 200
    assert [p["method"] for p in _payments(client, admin_headers, iid)] == ["stripe"]
