"""Refresh tokens are the long-lived credential, so they must die when credentials change, and
rotation must be single-use even under a race. Uses throwaway users — the shared admin/tech
fixtures are session-scoped, so changing their passwords would break other tests."""
import itertools

import pytest
from sqlalchemy.orm import Query

import app.database as _db_module
from app.models.models import RefreshToken, PortalRefreshToken
from app.routers.auth import _limiter as _auth_limiter
from app.routers.portal import _limiter as _portal_limiter

_n = itertools.count(1)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """These tests log in / refresh many times; the in-memory login limiters (10/min per IP) would
    ration them. This file doesn't test rate limiting itself."""
    _auth_limiter.reset()
    _portal_limiter.reset()
    yield


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["refresh_token"], {"Authorization": f"Bearer {r.json()['access_token']}"}


def _refresh(client, token):
    return client.post("/api/auth/refresh", json={"refresh_token": token})


@pytest.fixture()
def staff_user(client, admin_headers):
    """A fresh technician with a known password: (id, email, password)."""
    n = next(_n)
    email, password = f"revoke{n}@test.com", "originalpass1"
    r = client.post("/api/users", json={"email": email, "name": f"Revoke {n}", "password": password,
                                        "role": "technician"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()["id"], email, password


def _token_count(user_id):
    db = _db_module.SessionLocal()
    try:
        return db.query(RefreshToken).filter(RefreshToken.user_id == user_id).count()
    finally:
        db.close()


# ─── Own password change ──────────────────────────────────────────────────────

def test_password_change_keeps_this_session_and_signs_out_the_others(client, staff_user):
    _, email, password = staff_user
    keep_rt, headers = _login(client, email, password)
    other_rt, _ = _login(client, email, password)

    r = client.put("/api/users/me/password", headers=headers, json={
        "current_password": password, "new_password": "brandnewpass1", "refresh_token": keep_rt})
    assert r.status_code == 204

    assert _refresh(client, other_rt).status_code == 401
    assert _refresh(client, keep_rt).status_code == 200


def test_password_change_without_a_refresh_token_signs_out_everywhere(client, staff_user):
    _, email, password = staff_user
    rt1, headers = _login(client, email, password)
    rt2, _ = _login(client, email, password)

    r = client.put("/api/users/me/password", headers=headers, json={
        "current_password": password, "new_password": "brandnewpass1"})
    assert r.status_code == 204

    assert _refresh(client, rt1).status_code == 401
    assert _refresh(client, rt2).status_code == 401


def test_failed_password_change_revokes_nothing(client, staff_user):
    _, email, password = staff_user
    rt, headers = _login(client, email, password)
    r = client.put("/api/users/me/password", headers=headers, json={
        "current_password": "wrong-password", "new_password": "brandnewpass1"})
    assert r.status_code == 400
    assert _refresh(client, rt).status_code == 200


# ─── Admin actions on someone else's account ──────────────────────────────────

def test_admin_password_reset_signs_the_user_out(client, admin_headers, staff_user):
    uid, email, password = staff_user
    rt, _ = _login(client, email, password)
    r = client.put(f"/api/users/{uid}", headers=admin_headers, json={
        "name": "Revoked", "email": email, "role": "technician", "active": True, "password": "resetbyadmin1"})
    assert r.status_code == 200
    assert _token_count(uid) == 0
    assert _refresh(client, rt).status_code == 401


def test_admin_edit_without_password_change_keeps_sessions(client, admin_headers, staff_user):
    uid, email, password = staff_user
    rt, _ = _login(client, email, password)
    r = client.put(f"/api/users/{uid}", headers=admin_headers, json={
        "name": "Renamed Only", "email": email, "role": "technician", "active": True, "password": ""})
    assert r.status_code == 200
    assert _token_count(uid) == 1
    assert _refresh(client, rt).status_code == 200


def test_deactivating_via_edit_deletes_refresh_tokens(client, admin_headers, staff_user):
    uid, email, password = staff_user
    _login(client, email, password)
    assert _token_count(uid) == 1
    r = client.put(f"/api/users/{uid}", headers=admin_headers, json={
        "name": "Gone", "email": email, "role": "technician", "active": False, "password": ""})
    assert r.status_code == 200
    assert _token_count(uid) == 0


def test_deactivating_via_delete_deletes_refresh_tokens(client, admin_headers, staff_user):
    uid, email, password = staff_user
    _login(client, email, password)
    assert client.delete(f"/api/users/{uid}", headers=admin_headers).status_code == 204
    assert _token_count(uid) == 0


# ─── Rotation is single-use, including under a race ───────────────────────────

def test_refresh_token_is_single_use(client, staff_user):
    _, email, password = staff_user
    rt, _ = _login(client, email, password)
    first = _refresh(client, rt)
    assert first.status_code == 200
    assert _refresh(client, rt).status_code == 401
    assert _refresh(client, first.json()["refresh_token"]).status_code == 200


def test_concurrent_refresh_only_one_request_wins(client, staff_user, monkeypatch):
    """Simulate the race: another request rotates the same token between this request's lookup and
    its delete. The atomic DELETE must claim zero rows and the request must be refused — before the
    fix both requests minted a fresh refresh token from the one old token."""
    uid, email, password = staff_user
    rt, _ = _login(client, email, password)

    real_first = Query.first
    raced = {"done": False}

    def racing_first(self):
        rec = real_first(self)
        if isinstance(rec, RefreshToken) and not raced["done"]:
            raced["done"] = True
            other = _db_module.SessionLocal()
            try:
                other.query(RefreshToken).filter(RefreshToken.id == rec.id).delete()
                other.commit()
            finally:
                other.close()
        return rec

    monkeypatch.setattr(Query, "first", racing_first)
    assert _refresh(client, rt).status_code == 401
    assert raced["done"]
    monkeypatch.undo()
    assert _token_count(uid) == 0  # the losing request must not have minted a replacement


# ─── Portal accounts ──────────────────────────────────────────────────────────

@pytest.fixture()
def portal_account(client, admin_headers):
    n = next(_n)
    cid = client.post("/api/clients", json={
        "name": f"Portal Revoke Co {n}", "email": f"prc{n}@example.com", "phone": "", "address": "",
        "client_type": "business", "company": f"Portal Revoke Co {n}", "notes": ""},
        headers=admin_headers).json()["id"]
    email, password = f"portalrevoke{n}@example.com", "portalpass123"
    r = client.post("/api/portal/accounts", headers=admin_headers, json={
        "client_id": cid, "email": email, "name": "Portal Person", "password": password})
    assert r.status_code == 201, r.text
    return r.json()["id"], email, password


def _portal_login(client, email, password):
    r = client.post("/api/portal/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["refresh_token"], {"Authorization": f"Bearer {r.json()['access_token']}"}


def _portal_refresh(client, token):
    return client.post("/api/portal/auth/refresh", json={"refresh_token": token})


def _portal_token_count(pid):
    db = _db_module.SessionLocal()
    try:
        return db.query(PortalRefreshToken).filter(PortalRefreshToken.portal_user_id == pid).count()
    finally:
        db.close()


def test_portal_password_change_keeps_this_session_and_signs_out_the_others(client, portal_account):
    _, email, password = portal_account
    keep_rt, headers = _portal_login(client, email, password)
    other_rt, _ = _portal_login(client, email, password)
    r = client.post("/api/portal/auth/change-password", headers=headers, json={
        "current_password": password, "new_password": "portalnewpass1", "refresh_token": keep_rt})
    assert r.status_code == 200
    assert _portal_refresh(client, other_rt).status_code == 401
    assert _portal_refresh(client, keep_rt).status_code == 200


def test_portal_admin_password_reset_signs_the_account_out(client, admin_headers, portal_account):
    pid, email, password = portal_account
    rt, _ = _portal_login(client, email, password)
    r = client.patch(f"/api/portal/accounts/{pid}", headers=admin_headers, json={"password": "resetbyadmin1"})
    assert r.status_code == 200
    assert _portal_token_count(pid) == 0
    assert _portal_refresh(client, rt).status_code == 401


def test_portal_refresh_token_is_single_use(client, portal_account):
    _, email, password = portal_account
    rt, _ = _portal_login(client, email, password)
    assert _portal_refresh(client, rt).status_code == 200
    assert _portal_refresh(client, rt).status_code == 401
