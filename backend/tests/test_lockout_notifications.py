"""Admins are told when an account locks (sign-in or 2FA), once per lock."""
import pytest

from app.routers import auth
from tests.test_2fa_hardening import _enable_2fa_feature, _pending, _second_step, enrolled  # noqa: F401
from tests.test_session_revocation import _login, _user


def _locks(client, headers, who):
    notes = client.get("/api/notifications", headers=headers).json()
    return [n["message"] for n in notes if n["kind"] == "account_locked" and who in n["message"]]


def test_admins_are_told_when_an_account_locks_but_not_before(client, admin_headers, tech_headers, monkeypatch):
    monkeypatch.setattr(auth, "MAX_LOGIN_ATTEMPTS", 3)
    uid, email = _user(client, admin_headers)
    for _ in range(2):
        _login(client, email, "wrong")
    assert _locks(client, admin_headers, email) == []          # still below the limit
    _login(client, email, "wrong")                              # trips the lock
    msgs = _locks(client, admin_headers, email)
    assert len(msgs) == 1
    assert f"({email}) was locked out of sign-in for {auth.LOGIN_LOCKOUT_MINUTES} minutes" in msgs[0]
    assert _locks(client, tech_headers, email) == []            # staff who are not admins are not told


def test_further_attempts_while_locked_do_not_notify_again(client, admin_headers, monkeypatch):
    monkeypatch.setattr(auth, "MAX_LOGIN_ATTEMPTS", 2)
    uid, email = _user(client, admin_headers)
    for _ in range(6):
        _login(client, email, "wrong")
    assert len(_locks(client, admin_headers, email)) == 1


def test_unknown_emails_never_notify(client, admin_headers, monkeypatch):
    monkeypatch.setattr(auth, "MAX_LOGIN_ATTEMPTS", 2)
    for _ in range(5):
        _login(client, "ghost-account@t.com", "wrong")
    assert _locks(client, admin_headers, "ghost-account@t.com") == []


def test_a_2fa_lockout_notifies_admins(client, admin_headers, enrolled):
    email, password, _h, _secret, _c, _uid = enrolled
    token = _pending(client, email, password)
    for _ in range(auth.MAX_2FA_ATTEMPTS):
        _second_step(client, token, "000000")
    msgs = _locks(client, admin_headers, email)
    assert len(msgs) == 1 and "two-factor verification" in msgs[0]
    _second_step(client, token, "000000")                       # locked: no second notice
    assert len(_locks(client, admin_headers, email)) == 1
