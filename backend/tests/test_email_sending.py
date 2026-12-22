"""Sending an invoice or quote must say so when the email did not go out."""
import smtplib
import ssl
from datetime import datetime

import pytest

from app import config
from app import database as _db
from app import email as mail
from app.models.models import Notification, RecurringInvoice

DOC = {"client_name": "Mail Co", "client_email": "c@example.com", "lines": [{"description": "x", "qty": 1, "unit_price": 10}]}


class FakeSMTP:
    """Stands in for smtplib.SMTP; `fail` maps a method name to the exception it raises."""
    fail = {}
    calls = []

    def __init__(self, host, port, timeout=None):
        self._do("connect", timeout)

    def _do(self, name, *args):
        if name in self.fail:
            raise self.fail[name]
        type(self).calls.append((name, *args))

    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self, context=None): self._do("starttls", context)
    def login(self, user, password): self._do("login")
    def sendmail(self, sender, to, msg): self._do("sendmail", sender, to)


@pytest.fixture()
def smtp(monkeypatch):
    FakeSMTP.fail, FakeSMTP.calls = {}, []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(config, "SMTP_HOST", "mail.example.com")
    monkeypatch.setattr(config, "SMTP_USER", "u")
    monkeypatch.setattr(config, "SMTP_TLS", True)
    return FakeSMTP


@pytest.mark.parametrize("path", ["invoices", "quotes"])
@pytest.mark.parametrize("step,error,expected", [
    ("connect", TimeoutError("timed out"), "could not be reached"),
    ("starttls", ssl.SSLCertVerificationError("self-signed"), "certificate"),
    ("login", smtplib.SMTPAuthenticationError(535, b"secret-server-banner"), "username or password"),
    ("sendmail", smtplib.SMTPRecipientsRefused({}), "recipient"),
    ("sendmail", smtplib.SMTPDataError(554, b"spam"), "did not accept"),
])
def test_failed_send_is_reported_and_stays_draft(client, admin_headers, smtp, path, step, error, expected):
    smtp.fail = {step: error}
    doc = client.post(f"/api/{path}", json=DOC, headers=admin_headers).json()
    r = client.post(f"/api/{path}/{doc['id']}/send", json={"to": "c@example.com", "message": ""}, headers=admin_headers)
    assert r.status_code == 502
    assert expected in r.json()["detail"] and "secret-server-banner" not in r.json()["detail"]
    assert client.get(f"/api/{path}/{doc['id']}", headers=admin_headers).json()["status"] == "Draft"


@pytest.mark.parametrize("path", ["invoices", "quotes"])
def test_successful_send_marks_sent(client, admin_headers, smtp, path):
    doc = client.post(f"/api/{path}", json=DOC, headers=admin_headers).json()
    r = client.post(f"/api/{path}/{doc['id']}/send", json={"to": "c@example.com", "message": ""}, headers=admin_headers)
    assert r.status_code == 204
    assert client.get(f"/api/{path}/{doc['id']}", headers=admin_headers).json()["status"] == "Sent"
    calls = dict((c[0], c[1:]) for c in smtp.calls)
    assert calls["connect"][0] == mail.SMTP_TIMEOUT_SECONDS
    assert calls["starttls"][0].verify_mode == ssl.CERT_REQUIRED


def test_quote_without_smtp_says_so(client, admin_headers, monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "")
    q = client.post("/api/quotes", json=DOC, headers=admin_headers).json()
    r = client.post(f"/api/quotes/{q['id']}/send", json={"to": "c@example.com", "message": ""}, headers=admin_headers)
    assert r.status_code == 503
    assert client.get(f"/api/quotes/{q['id']}", headers=admin_headers).json()["status"] == "Draft"


def test_ticket_still_saves_when_the_mail_server_is_down(client, admin_headers, smtp):
    smtp.fail = {"connect": ConnectionRefusedError()}
    r = client.post("/api/tickets", json={"client_name": "x", "client_email": "c@example.com", "title": "t"}, headers=admin_headers)
    assert r.status_code == 201


def test_recurring_invoice_that_could_not_be_emailed_is_kept_as_draft_and_reported(client, admin_headers, monkeypatch):
    from app.tasks import _fire_due_recurring_invoices
    monkeypatch.setattr(config, "SMTP_HOST", "")
    r = client.post("/api/recurring-invoices", json={
        "name": "Retainer (no mail)", "interval": "monthly", "client_name": "Mail Co", "client_email": "c@example.com",
        "auto_send": True, "lines": [{"description": "Retainer", "qty": 1, "unit_price": 10}]}, headers=admin_headers)
    rid = r.json()["id"]
    with _db.SessionLocal() as db:
        db.query(RecurringInvoice).filter(RecurringInvoice.id == rid).update({"next_run": datetime(2020, 1, 1)})
        db.commit()
    _fire_due_recurring_invoices()
    with _db.SessionLocal() as db:
        row = db.query(RecurringInvoice).filter(RecurringInvoice.id == rid).first()
        invoice_id = row.last_invoice_id
        assert row.consecutive_failures == 0 and row.active   # the run worked; only the email didn't
        note = db.query(Notification).filter(Notification.kind == "invoice_not_sent").order_by(Notification.id.desc()).first()
        assert invoice_id in note.message
    assert client.get(f"/api/invoices/{invoice_id}", headers=admin_headers).json()["status"] == "Draft"
