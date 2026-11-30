"""Access tokens die on password change/deactivation; accounts lock after repeated bad passwords."""
import itertools
import time

import pytest

_n = itertools.count(1)


def _user(client, admin_headers, password="Initial-pass-1"):
    k = next(_n)
    email = f"sess{k}@t.com"
    r = client.post("/api/users", json={"name": f"Sess {k}", "email": email, "password": password,
                                        "role": "technician"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()["id"], email


def _login(client, email, password="Initial-pass-1"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _hdr(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_admin_password_reset_kills_existing_access_token(client, admin_headers):
    uid, email = _user(client, admin_headers)
    old = _login(client, email).json()["access_token"]
    assert client.get("/api/notifications", headers=_hdr(old)).status_code == 200
    time.sleep(0.01)
    r = client.put(f"/api/users/{uid}", json={"name": "Sess", "email": email, "role": "technician",
                                              "active": True, "password": "Brand-new-pass-2"}, headers=admin_headers)
    assert r.status_code == 200, r.text
    assert client.get("/api/notifications", headers=_hdr(old)).status_code == 401
    new = _login(client, email, "Brand-new-pass-2").json()["access_token"]
    assert client.get("/api/notifications", headers=_hdr(new)).status_code == 200


def test_deactivation_kills_token_and_reactivation_does_not_revive_it(client, admin_headers):
    uid, email = _user(client, admin_headers)
    old = _login(client, email).json()["access_token"]
    time.sleep(0.01)
    assert client.delete(f"/api/users/{uid}", headers=admin_headers).status_code == 204
    r = client.put(f"/api/users/{uid}", json={"name": "Sess", "email": email, "role": "technician",
                                              "active": True}, headers=admin_headers)
    assert r.status_code == 200
    assert client.get("/api/notifications", headers=_hdr(old)).status_code == 401


def test_own_password_change_keeps_this_session_via_refresh(client, admin_headers):
    uid, email = _user(client, admin_headers)
    toks = _login(client, email).json()
    other = _login(client, email).json()
    time.sleep(0.01)
    r = client.put("/api/users/me/password", json={
        "current_password": "Initial-pass-1", "new_password": "Changed-pass-3",
        "refresh_token": toks["refresh_token"]}, headers=_hdr(toks["access_token"]))
    assert r.status_code in (200, 204), r.text
    # both access tokens are cut off immediately ...
    assert client.get("/api/notifications", headers=_hdr(toks["access_token"])).status_code == 401
    assert client.get("/api/notifications", headers=_hdr(other["access_token"])).status_code == 401
    # ... the caller's kept refresh token still works, the other session's does not
    time.sleep(0.01)
    kept = client.post("/api/auth/refresh", json={"refresh_token": toks["refresh_token"]})
    assert kept.status_code == 200
    assert client.get("/api/notifications", headers=_hdr(kept.json()["access_token"])).status_code == 200
    assert client.post("/api/auth/refresh", json={"refresh_token": other["refresh_token"]}).status_code == 401


def test_token_without_ia_claim_still_valid_when_never_revoked(client, admin_headers):
    import jwt
    from app.config import SECRET_KEY, ALGORITHM
    from datetime import datetime, timedelta, timezone
    uid, email = _user(client, admin_headers)
    legacy = jwt.encode({"sub": str(uid), "type": "access",
                         "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}, SECRET_KEY, algorithm=ALGORITHM)
    assert client.get("/api/notifications", headers=_hdr(legacy)).status_code == 200


# ── per-account lockout ───────────────────────────────────────────────────────

def test_account_locks_after_repeated_failures_even_with_correct_password(client, admin_headers, monkeypatch):
    from app.routers import auth
    monkeypatch.setattr(auth, "MAX_LOGIN_ATTEMPTS", 3)
    uid, email = _user(client, admin_headers)
    for _ in range(3):
        assert _login(client, email, "wrong").status_code == 401
    locked = _login(client, email)            # correct password, but locked
    assert locked.status_code == 401
    assert locked.json()["detail"] == "Incorrect email or password"


def test_locked_account_is_indistinguishable_from_unknown_email_and_wrong_password(client, admin_headers, monkeypatch):
    """No account enumeration: locked, unknown and wrong-password all answer with the same status and body."""
    from app.routers import auth
    monkeypatch.setattr(auth, "MAX_LOGIN_ATTEMPTS", 3)
    uid, email = _user(client, admin_headers)
    for _ in range(3):
        _login(client, email, "wrong")
    locked = _login(client, email)
    unknown = _login(client, "nobody-here@t.com", "x")
    _uid2, other = _user(client, admin_headers)
    wrong = _login(client, other, "wrong")
    assert (locked.status_code, locked.json()) == (unknown.status_code, unknown.json()) == (wrong.status_code, wrong.json())


def test_locked_account_does_not_accept_the_correct_password_and_never_leaks_tokens(client, admin_headers, monkeypatch):
    from app.routers import auth
    monkeypatch.setattr(auth, "MAX_LOGIN_ATTEMPTS", 2)
    uid, email = _user(client, admin_headers)
    for _ in range(2):
        _login(client, email, "wrong")
    r = _login(client, email)
    assert r.status_code == 401 and "access_token" not in r.json()


def test_lock_expires(client, admin_headers, monkeypatch):
    from app import database
    from app.models.models import User
    from app.routers import auth
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(auth, "MAX_LOGIN_ATTEMPTS", 2)
    uid, email = _user(client, admin_headers)
    for _ in range(2):
        _login(client, email, "wrong")
    assert _login(client, email).status_code == 401
    db = database.SessionLocal()
    try:
        db.query(User).filter(User.id == uid).update({"login_locked_until": datetime.now(timezone.utc) - timedelta(seconds=1)})
        db.commit()
    finally:
        db.close()
    assert _login(client, email).status_code == 200


def test_successful_login_resets_the_counter(client, admin_headers, monkeypatch):
    from app.routers import auth
    monkeypatch.setattr(auth, "MAX_LOGIN_ATTEMPTS", 3)
    uid, email = _user(client, admin_headers)
    for _ in range(2):
        _login(client, email, "wrong")
    assert _login(client, email).status_code == 200
    for _ in range(2):
        assert _login(client, email, "wrong").status_code == 401   # counter restarted, not at 3
    assert _login(client, email).status_code == 200


def test_unknown_email_is_a_plain_401(client):
    assert _login(client, "nobody@t.com", "x").status_code == 401


def test_2fa_enable_is_rate_limited(client, admin_headers):
    uid, email = _user(client, admin_headers)
    h = _hdr(_login(client, email).json()["access_token"])
    codes = [client.post("/api/auth/2fa/enable", json={"code": "000000"}, headers=h).status_code for _ in range(12)]
    assert 429 in codes
