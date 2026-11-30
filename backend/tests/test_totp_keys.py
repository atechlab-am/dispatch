"""TOTP secret encryption key (TOTP_ENCRYPTION_KEY / _OLD) and the remaining-backup-codes count."""
import subprocess
import sys
from pathlib import Path

import pytest

from app import config, totp as totp_lib
from tests.test_2fa_hardening import (  # noqa: F401  (fixtures + helpers)
    _code, _enable_2fa_feature, _pending, _second_step, _update_user, _user, enrolled,
)

K1 = "k1-" + "a" * 40
K2 = "k2-" + "b" * 40


@pytest.fixture()
def keys(monkeypatch):
    def set_(key="", old=()):
        monkeypatch.setattr(config, "TOTP_ENCRYPTION_KEY", key)
        monkeypatch.setattr(config, "TOTP_ENCRYPTION_KEY_OLD", list(old))
    set_()
    return set_


def test_without_a_dedicated_key_secrets_use_secret_key(keys):
    stored = totp_lib.encrypt_secret("JBSWY3DPEHPK3PXP")
    assert totp_lib.decrypt_secret(stored) == "JBSWY3DPEHPK3PXP"
    assert not totp_lib.needs_reencrypt(stored)


def test_a_dedicated_key_encrypts_and_old_secret_key_secrets_still_decrypt(keys):
    legacy = totp_lib.encrypt_secret("JBSWY3DPEHPK3PXP")        # under SECRET_KEY
    keys(K1)
    assert totp_lib.decrypt_secret(legacy) == "JBSWY3DPEHPK3PXP"  # no lock-out when the key is first set
    assert totp_lib.needs_reencrypt(legacy)
    fresh = totp_lib.encrypt_secret("JBSWY3DPEHPK3PXP")
    assert not totp_lib.needs_reencrypt(fresh)
    keys()                                                       # key removed again: fresh is unreadable
    assert totp_lib.decrypt_secret(fresh) is None


def test_rotation_needs_the_old_key_until_everyone_is_re_encrypted(keys):
    keys(K1)
    stored = totp_lib.encrypt_secret("JBSWY3DPEHPK3PXP")
    keys(K2)
    assert totp_lib.decrypt_secret(stored) is None               # old key forgotten too early
    keys(K2, old=[K1])
    assert totp_lib.decrypt_secret(stored) == "JBSWY3DPEHPK3PXP" and totp_lib.needs_reencrypt(stored)


def test_a_second_factor_check_re_encrypts_under_the_current_key(client, enrolled, keys):
    email, password, _h, secret, _c, uid = enrolled
    keys(K1)
    _update_user(uid, totp_last_step=None)
    assert totp_lib.needs_reencrypt(_user(uid).totp_secret)
    assert _second_step(client, _pending(client, email, password), _code(secret)).status_code == 200
    stored = _user(uid).totp_secret
    assert not totp_lib.needs_reencrypt(stored) and totp_lib.decrypt_secret(stored) == secret


def test_short_keys_are_refused_at_startup():
    backend = Path(__file__).resolve().parent.parent
    for var in ("TOTP_ENCRYPTION_KEY", "TOTP_ENCRYPTION_KEY_OLD"):
        r = subprocess.run([sys.executable, "-c", "import app.config"], cwd=backend, capture_output=True, text=True,
                           env={"PATH": "", "SECRET_KEY": "x" * 40, "DATABASE_URL": "sqlite://", var: "short"})
        assert r.returncode != 0 and "at least 32 characters" in r.stderr, r.stderr[-400:]


# ─── remaining backup codes ───────────────────────────────────────────────────

def test_me_reports_the_remaining_backup_codes(client, enrolled):
    email, password, headers, secret, codes, uid = enrolled
    assert client.get("/api/auth/me", headers=headers).json()["backup_codes_remaining"] == 10
    assert _second_step(client, _pending(client, email, password), codes[0]).status_code == 200
    assert client.get("/api/auth/me", headers=headers).json()["backup_codes_remaining"] == 9


def test_me_has_no_backup_count_without_2fa(client, admin_headers):
    assert client.get("/api/auth/me", headers=admin_headers).json()["backup_codes_remaining"] is None


def test_backup_codes_remaining_helper():
    assert totp_lib.backup_codes_remaining(None) == 0
    assert totp_lib.backup_codes_remaining("not json") == 0
    assert totp_lib.backup_codes_remaining('["a","b","c"]') == 3
