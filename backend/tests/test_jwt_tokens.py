"""JWT handling regression tests (the JWT library was swapped from python-jose to PyJWT).

Everything goes through GET /api/auth/me so it exercises the real get_current_user path.
"""
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app import config
from app.security import create_access_token, create_2fa_pending_token, create_portal_access_token


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _claims(user_id, **overrides):
    base = {"sub": str(user_id), "type": "access", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}
    base.update(overrides)
    return base


@pytest.fixture()
def admin_id(client, admin_headers):
    return client.get("/api/auth/me", headers=admin_headers).json()["id"]


def test_valid_access_token_is_accepted(client, admin_id):
    r = client.get("/api/auth/me", headers=_bearer(create_access_token(admin_id)))
    assert r.status_code == 200
    assert r.json()["id"] == admin_id


def test_expired_token_rejected(client, admin_id):
    token = jwt.encode(_claims(admin_id, exp=datetime.now(timezone.utc) - timedelta(minutes=1)),
                       config.SECRET_KEY, algorithm=config.ALGORITHM)
    assert client.get("/api/auth/me", headers=_bearer(token)).status_code == 401


def test_token_signed_with_another_key_rejected(client, admin_id):
    token = jwt.encode(_claims(admin_id), "x" * 64, algorithm=config.ALGORITHM)
    assert client.get("/api/auth/me", headers=_bearer(token)).status_code == 401


def test_tampered_payload_rejected(client, admin_id):
    good = create_access_token(admin_id)
    header, _payload, sig = good.split(".")
    forged = jwt.encode(_claims(admin_id + 999), "y" * 64, algorithm=config.ALGORITHM).split(".")[1]
    assert client.get("/api/auth/me", headers=_bearer(f"{header}.{forged}.{sig}")).status_code == 401


def test_unsigned_alg_none_token_rejected(client, admin_id):
    token = jwt.encode(_claims(admin_id), key=None, algorithm="none")
    assert client.get("/api/auth/me", headers=_bearer(token)).status_code == 401


def test_other_token_types_cannot_be_used_as_access_tokens(client, admin_id):
    assert client.get("/api/auth/me", headers=_bearer(create_2fa_pending_token(admin_id))).status_code == 401
    assert client.get("/api/auth/me", headers=_bearer(create_portal_access_token(admin_id))).status_code == 401


def test_garbage_and_non_numeric_sub_rejected(client):
    assert client.get("/api/auth/me", headers=_bearer("not-a-jwt")).status_code == 401
    token = jwt.encode(_claims("abc"), config.SECRET_KEY, algorithm=config.ALGORITHM)
    assert client.get("/api/auth/me", headers=_bearer(token)).status_code == 401
