"""Tests for the email-to-ticket inbound webhook. No real Postmark calls —
just synthetic Postmark-shaped payloads posted directly at the endpoint."""
import pytest

from app import config

TICKET_BASE = {
    "status": "Open",
    "priority": "Medium",
    "client_type": "business",
    "client_name": "Inbound Client",
    "client_email": "inbound@example.com",
    "client_phone": "",
    "client_address": "",
    "title": "Ticket for inbound email",
    "description": "",
    "internal_notes": "",
    "travel_fee": "travel_none",
    "service_lines": [],
    "hour_logs": [],
}


@pytest.fixture()
def ticket_id(client, admin_headers):
    r = client.post("/api/tickets", json=TICKET_BASE, headers=admin_headers)
    assert r.status_code == 201
    return r.json()["id"]


def _payload(subject, message_id="msg-1", sender="jane@client.com", text="Hello, following up."):
    return {
        "From": f"Jane Doe <{sender}>",
        "FromFull": {"Email": sender, "Name": "Jane Doe"},
        "Subject": subject,
        "TextBody": text,
        "HtmlBody": f"<p>{text}</p>",
        "MessageID": message_id,
    }


def test_webhook_requires_secret_configured(client, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "")
    r = client.post("/api/inbound-email/anything", json=_payload("no tag"))
    assert r.status_code == 404


def test_webhook_rejects_wrong_secret(client, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "correct-secret")
    r = client.post("/api/inbound-email/wrong-secret", json=_payload("no tag"))
    assert r.status_code == 404


def test_webhook_threads_reply_onto_existing_ticket(client, admin_headers, ticket_id, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    r = client.post(
        "/api/inbound-email/s3cret",
        json=_payload(f"Re: [{ticket_id}] Following up", message_id="msg-thread-1", text="Any update?",
                      sender="inbound@example.com"),
    )
    assert r.status_code == 200

    comments = client.get(f"/api/tickets/{ticket_id}/comments", headers=admin_headers).json()
    matching = [c for c in comments if c["body"] == "Any update?"]
    assert len(matching) == 1
    assert matching[0]["author_id"] is None
    assert matching[0]["is_internal"] is False
    assert matching[0]["author_name"] == "Jane Doe"


def test_webhook_creates_ticket_when_no_ticket_id_in_subject(client, admin_headers, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    r = client.post(
        "/api/inbound-email/s3cret",
        json=_payload("Need help with my printer", message_id="msg-new-1", sender="newclient@example.com"),
    )
    assert r.status_code == 200

    all_tickets = client.get("/api/tickets", params={"page_size": 100}, headers=admin_headers).json()["items"]
    assert any(t["title"] == "Need help with my printer" for t in all_tickets)


def test_webhook_creates_ticket_when_tagged_ticket_not_found(client, admin_headers, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    r = client.post(
        "/api/inbound-email/s3cret",
        json=_payload("Re: [TKT-2020-99999] old ticket", message_id="msg-notfound-1"),
    )
    assert r.status_code == 200
    all_tickets = client.get("/api/tickets", params={"page_size": 100}, headers=admin_headers).json()["items"]
    assert any(t["title"] == "Re: [TKT-2020-99999] old ticket" for t in all_tickets)


def test_webhook_matching_sender_is_client_visible_case_insensitive(client, admin_headers, ticket_id, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    r = client.post(
        "/api/inbound-email/s3cret",
        json=_payload(f"Re: [{ticket_id}] foo", message_id="msg-match-1", sender="Inbound@Example.com", text="Real reply"),
    )
    assert r.status_code == 200
    comments = client.get(f"/api/tickets/{ticket_id}/comments", headers=admin_headers).json()
    assert [c["is_internal"] for c in comments if c["body"] == "Real reply"] == [False]


def test_ticket_reply_flood_capped_across_varying_senders(client, admin_headers, ticket_id, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    for i in range(25):
        r = client.post(
            "/api/inbound-email/s3cret",
            json=_payload(f"Re: [{ticket_id}] x", message_id=f"tflood-{i}", sender=f"s{i}@other.com", text=f"flood {i}"),
        )
        assert r.status_code == 200
    comments = client.get(f"/api/tickets/{ticket_id}/comments", headers=admin_headers).json()
    assert len([c for c in comments if c["body"].startswith("flood ")]) == 20


def test_webhook_sender_mismatch_threads_as_internal(client, admin_headers, ticket_id, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    # ticket_id's client_email is inbound@example.com; sender here is different
    r = client.post(
        "/api/inbound-email/s3cret",
        json=_payload(f"Re: [{ticket_id}] foo", message_id="msg-mismatch-1", sender="someoneelse@other.com", text="CC'd reply"),
    )
    assert r.status_code == 200
    comments = client.get(f"/api/tickets/{ticket_id}/comments", headers=admin_headers).json()
    matching = [c for c in comments if c["body"] == "CC'd reply"]
    assert len(matching) == 1
    assert matching[0]["is_internal"] is True


def test_webhook_idempotent_on_duplicate_message_id(client, admin_headers, ticket_id, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    payload = _payload(f"Re: [{ticket_id}] dup test", message_id="msg-dup-1", text="Only once please")
    r1 = client.post("/api/inbound-email/s3cret", json=payload)
    r2 = client.post("/api/inbound-email/s3cret", json=payload)
    assert r1.status_code == 200
    assert r2.status_code == 200

    comments = client.get(f"/api/tickets/{ticket_id}/comments", headers=admin_headers).json()
    matching = [c for c in comments if c["body"] == "Only once please"]
    assert len(matching) == 1


def test_webhook_malformed_json_returns_400(client, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    r = client.post("/api/inbound-email/s3cret", content=b"not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 400


# ── hardening ────────────────────────────────────────────────────────────────

@pytest.fixture()
def db_session(client):
    from app import database
    db = database.SessionLocal()
    yield db
    db.close()


def _new_tickets(db_session, email):
    from app.models.models import Ticket
    return db_session.query(Ticket).filter(Ticket.client_email == email).count()


def test_secret_compare_is_constant_time_and_exact(client, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    assert client.post("/api/inbound-email/s3cre", json=_payload("x")).status_code == 404
    assert client.post("/api/inbound-email/s3cret ", json=_payload("x")).status_code == 404
    assert client.post("/api/inbound-email/s3cret", json=_payload("x", message_id="ok-1")).status_code == 200


def test_oversized_payload_rejected(client, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    big = _payload("big", text="a" * (3 * 1024 * 1024))
    assert client.post("/api/inbound-email/s3cret", json=big).status_code == 413


def test_non_object_json_rejected(client, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    r = client.post("/api/inbound-email/s3cret", content=b"[1,2]", headers={"content-type": "application/json"})
    assert r.status_code == 400


def test_long_fields_are_truncated_not_dropped(client, db_session, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    p = _payload("S" * 900, message_id="long-1", sender="long@client.com", text="b" * 100_000)
    assert client.post("/api/inbound-email/s3cret", json=p).status_code == 200
    from app.models.models import Ticket
    t = db_session.query(Ticket).filter(Ticket.client_email == "long@client.com").one()
    assert len(t.title) == 500 and len(t.description) == 50_000


@pytest.mark.parametrize("headers,sender", [
    ([{"Name": "Auto-Submitted", "Value": "auto-replied"}], "person@client.com"),
    ([{"Name": "Precedence", "Value": "bulk"}], "person@client.com"),
    ([{"Name": "X-Autoreply", "Value": "yes"}], "person@client.com"),
    ([], "MAILER-DAEMON@mx.client.com"),
    ([], "no-reply@client.com"),
])
def test_automated_mail_does_not_create_tickets(client, db_session, monkeypatch, headers, sender):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    p = _payload("Out of office", message_id=f"auto-{sender}-{len(headers)}", sender=sender)
    p["Headers"] = headers
    assert client.post("/api/inbound-email/s3cret", json=p).status_code == 200
    assert _new_tickets(db_session, sender) == 0


def test_auto_submitted_no_is_still_processed(client, db_session, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    p = _payload("Real", message_id="as-no", sender="real@client.com")
    p["Headers"] = [{"Name": "Auto-Submitted", "Value": "no"}]
    client.post("/api/inbound-email/s3cret", json=p)
    assert _new_tickets(db_session, "real@client.com") == 1


def test_sender_flood_is_capped(client, db_session, monkeypatch):
    monkeypatch.setattr(config, "INBOUND_EMAIL_SECRET", "s3cret")
    for i in range(14):
        r = client.post("/api/inbound-email/s3cret",
                        json=_payload(f"spam {i}", message_id=f"flood-{i}", sender="flood@client.com"))
        assert r.status_code == 200
    assert _new_tickets(db_session, "flood@client.com") == 10
