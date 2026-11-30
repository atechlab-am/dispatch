"""2FA hardening: secrets encrypted at rest, single-use codes, attempt lockout, atomic backup codes,
and disabling 2FA requires a code (not just the password). Dedicated users — see test_2fa.py."""
import itertools
import time
from datetime import datetime, timedelta, timezone

import pyotp
import pytest

import app.database as _db_module
from app import config, totp as totp_lib
from app.models.models import User
from app.routers.auth import MAX_2FA_ATTEMPTS

_n = itertools.count(1)


@pytest.fixture(autouse=True)
def _enable_2fa_feature():
    original = config.FEATURE_2FA
    config.FEATURE_2FA = True
    yield
    config.FEATURE_2FA = original


def _code(secret, offset=0):
    return pyotp.TOTP(secret).at(time.time() + 30 * offset)


@pytest.fixture()
def enrolled(client, admin_headers):
    """(email, password, headers, secret, backup_codes, user_id) for a freshly enrolled user."""
    n = next(_n)
    email, password = f"hard{n}@test.com", "hardenedpass1"
    uid = client.post("/api/users", json={"email": email, "name": f"Hard {n}", "password": password,
                                          "role": "technician"}, headers=admin_headers).json()["id"]
    token = client.post("/api/auth/login", json={"email": email, "password": password}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    secret = client.post("/api/auth/2fa/setup", headers=headers).json()["secret"]
    codes = client.post("/api/auth/2fa/enable", json={"code": _code(secret)}, headers=headers).json()["backup_codes"]
    return email, password, headers, secret, codes, uid


def _pending(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200 and r.json()["requires_2fa"], r.text
    return r.json()["login_token"]


def _second_step(client, token, code):
    return client.post("/api/auth/login/2fa", json={"login_token": token, "code": code})


def _user(uid):
    db = _db_module.SessionLocal()
    try:
        u = db.query(User).filter(User.id == uid).first()
        db.expunge(u)
        return u
    finally:
        db.close()


def _update_user(uid, **fields):
    db = _db_module.SessionLocal()
    try:
        db.query(User).filter(User.id == uid).update(fields)
        db.commit()
    finally:
        db.close()


# ─── Encryption at rest ───────────────────────────────────────────────────────

def test_secret_is_stored_encrypted_not_as_the_raw_base32(enrolled):
    *_, secret, _codes, uid = enrolled
    stored = _user(uid).totp_secret
    assert stored.startswith("enc1:")
    assert secret not in stored
    assert totp_lib.decrypt_secret(stored) == secret


def test_legacy_plaintext_secret_still_works_and_is_re_encrypted(client, enrolled):
    email, password, _h, secret, _c, uid = enrolled
    _update_user(uid, totp_secret=secret, totp_last_step=None)   # simulate a pre-encryption row
    assert _user(uid).totp_secret == secret

    assert _second_step(client, _pending(client, email, password), _code(secret)).status_code == 200
    stored = _user(uid).totp_secret
    assert stored.startswith("enc1:") and totp_lib.decrypt_secret(stored) == secret


def test_unreadable_secret_fails_closed(client, enrolled):
    email, password, _h, secret, _c, uid = enrolled
    _update_user(uid, totp_secret="enc1:not-a-valid-token", totp_last_step=None)
    assert _second_step(client, _pending(client, email, password), _code(secret)).status_code == 401


# ─── Single-use codes ─────────────────────────────────────────────────────────

def test_the_code_used_to_enable_cannot_log_in(client, enrolled):
    email, password, _h, secret, _c, uid = enrolled
    # Enrollment recorded the step of the code it accepted. Rebuild that exact code from the stored
    # step rather than from the clock, which could have rolled into the next 30 s window by now.
    used_step = _user(uid).totp_last_step
    assert used_step is not None
    used_code = pyotp.TOTP(secret).at(used_step * 30)
    assert _second_step(client, _pending(client, email, password), used_code).status_code == 401


def test_a_totp_code_cannot_be_replayed(client, enrolled):
    email, password, _h, secret, _c, _uid = enrolled
    code = _code(secret, offset=1)
    assert _second_step(client, _pending(client, email, password), code).status_code == 200
    assert _second_step(client, _pending(client, email, password), code).status_code == 401


def test_an_older_step_than_the_last_accepted_is_rejected(client, enrolled):
    email, password, _h, secret, _c, _uid = enrolled
    assert _second_step(client, _pending(client, email, password), _code(secret, offset=1)).status_code == 200
    assert _second_step(client, _pending(client, email, password), _code(secret, offset=0)).status_code == 401


def test_verify_code_step_unit():
    secret = pyotp.random_base32()
    step = totp_lib.verify_code_step(secret, _code(secret))
    assert step is not None
    assert totp_lib.verify_code_step(secret, _code(secret), last_step=step) is None
    assert totp_lib.verify_code_step(secret, "000000" if _code(secret) != "000000" else "111111") is None
    assert totp_lib.verify_code_step(secret, "") is None and totp_lib.verify_code_step(None, "123456") is None


# ─── Attempt lockout ──────────────────────────────────────────────────────────

def test_wrong_codes_lock_the_second_step_even_for_the_right_code(client, enrolled):
    email, password, _h, secret, _c, uid = enrolled
    token = _pending(client, email, password)
    for _ in range(MAX_2FA_ATTEMPTS):
        assert _second_step(client, token, "000000").status_code == 401
    # locked: refused with 429 — even with a correct code, and even with a brand-new login token
    assert _second_step(client, token, _code(secret, offset=1)).status_code == 429
    assert _second_step(client, _pending(client, email, password), _code(secret, offset=1)).status_code == 429
    assert _user(uid).totp_locked_until is not None


def test_lock_expires(client, enrolled):
    email, password, _h, secret, _c, uid = enrolled
    _update_user(uid, totp_locked_until=datetime.now(timezone.utc) - timedelta(seconds=1), totp_failed_attempts=0)
    assert _second_step(client, _pending(client, email, password), _code(secret, offset=1)).status_code == 200


def test_success_resets_the_failed_attempt_counter(client, enrolled):
    email, password, _h, secret, _c, uid = enrolled
    token = _pending(client, email, password)
    for _ in range(MAX_2FA_ATTEMPTS - 1):
        _second_step(client, token, "000000")
    assert _user(uid).totp_failed_attempts == MAX_2FA_ATTEMPTS - 1
    assert _second_step(client, token, _code(secret, offset=1)).status_code == 200
    assert _user(uid).totp_failed_attempts == 0


# ─── Backup codes ─────────────────────────────────────────────────────────────

def test_backup_code_works_once(client, enrolled):
    email, password, _h, _s, codes, uid = enrolled
    assert _second_step(client, _pending(client, email, password), codes[0]).status_code == 200
    assert _second_step(client, _pending(client, email, password), codes[0]).status_code == 401
    assert _second_step(client, _pending(client, email, password), codes[1]).status_code == 200


def test_backup_code_compare_and_swap_blocks_a_concurrent_spend(client, enrolled, monkeypatch):
    """If another request spends the same backup code between this request's read and its write, the
    conditional UPDATE matches no row and the login is refused (no double spend)."""
    email, password, _h, _s, codes, uid = enrolled
    token = _pending(client, email, password)
    real = totp_lib.consume_backup_code

    def racing(stored_json, code):
        result = real(stored_json, code)
        if result is not None:
            _update_user(uid, backup_codes=result)   # a concurrent request already spent it
        return result

    monkeypatch.setattr(totp_lib, "consume_backup_code", racing)
    assert _second_step(client, token, codes[0]).status_code == 401


# ─── Disabling 2FA ────────────────────────────────────────────────────────────

def test_disable_needs_a_code_not_just_the_password(client, enrolled):
    _e, password, headers, secret, _c, _uid = enrolled
    r = client.post("/api/auth/2fa/disable", json={"password": password}, headers=headers)
    assert r.status_code == 422                                   # code is required
    r = client.post("/api/auth/2fa/disable", json={"password": password, "code": "000000"}, headers=headers)
    assert r.status_code == 401
    assert client.get("/api/auth/me", headers=headers).json()["totp_enabled"] is True


def test_disable_with_password_and_totp_code(client, enrolled):
    _e, password, headers, secret, _c, uid = enrolled
    r = client.post("/api/auth/2fa/disable", json={"password": password, "code": _code(secret, offset=1)}, headers=headers)
    assert r.status_code == 204
    u = _user(uid)
    assert u.totp_enabled is False and u.totp_secret is None and u.backup_codes is None


def test_disable_with_a_backup_code(client, enrolled):
    _e, password, headers, _s, codes, _uid = enrolled
    r = client.post("/api/auth/2fa/disable", json={"password": password, "code": codes[0]}, headers=headers)
    assert r.status_code == 204


def test_disable_wrong_password_is_rejected_before_the_code_is_checked(client, enrolled):
    _e, _p, headers, secret, _c, _uid = enrolled
    r = client.post("/api/auth/2fa/disable", json={"password": "nope-nope", "code": _code(secret, offset=1)}, headers=headers)
    assert r.status_code == 401


def test_disable_is_rate_limited(client, enrolled):
    _e, password, headers, _s, _c, _uid = enrolled
    codes = [client.post("/api/auth/2fa/disable", json={"password": "nope-nope", "code": "000000"},
                         headers=headers).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
