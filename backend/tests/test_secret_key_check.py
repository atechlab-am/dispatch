"""SECRET_KEY check: the values once published in .env.example / .env.demo are refused."""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from app import config, main, secret_key_check as check, totp as totp_lib

BACKEND = Path(__file__).resolve().parent.parent
FAKE = "f" * 64                       # stands in for a published key: the real ones must not be in the code
FAKE_SHA = hashlib.sha256(FAKE.encode()).hexdigest()


def test_the_published_values_are_listed_as_hashes():
    assert {h[:12] for h in check.PUBLISHED_SHA256} == {"09d9e3ac116e", "b7560d2c677f", "e3a585830240"}
    assert all(re.fullmatch("[0-9a-f]{64}", h) for h in check.PUBLISHED_SHA256)


@pytest.mark.parametrize("key", [FAKE, f" {FAKE}\n"])
def test_a_published_key_is_refused_and_the_error_says_what_to_do(monkeypatch, key):
    monkeypatch.setattr(check, "PUBLISHED_SHA256", {FAKE_SHA})
    monkeypatch.setattr(config, "SECRET_KEY", key)
    with pytest.raises(RuntimeError) as e:
        main._validate_secret_key()
    assert "openssl rand -hex 32" in str(e.value) and "TOTP_ENCRYPTION_KEY_OLD" in str(e.value)
    assert FAKE not in str(e.value)


@pytest.mark.parametrize("key", [None, "", "   ", "short", "changeme", "x" * 31, " " * 40])
def test_a_missing_or_weak_key_is_refused(key):
    with pytest.raises(RuntimeError, match="openssl rand -hex 32"):
        check.validate_secret_key(key)


def test_a_random_key_is_accepted():
    check.validate_secret_key(os.urandom(32).hex())


def test_run_on_its_own_it_exits_with_an_error():
    def run(key):
        return subprocess.run([sys.executable, "-m", "app.secret_key_check"], cwd=BACKEND, capture_output=True,
                              text=True, env={"PATH": "", "SECRET_KEY": key})
    bad = run("changeme")
    assert bad.returncode == 1 and bad.stderr.startswith("ERROR: SECRET_KEY")
    assert run(os.urandom(32).hex()).returncode == 0


@pytest.mark.parametrize("dedicated", ["", "d" * 64])
def test_2fa_secrets_survive_a_replaced_secret_key(monkeypatch, dedicated):
    old, new = "a" * 64, "b" * 64
    monkeypatch.setattr(config, "TOTP_ENCRYPTION_KEY", "")
    monkeypatch.setattr(config, "TOTP_ENCRYPTION_KEY_OLD", [])
    monkeypatch.setattr(config, "SECRET_KEY", old)
    stored = totp_lib.encrypt_secret("JBSWY3DPEHPK3PXP")
    monkeypatch.setattr(config, "SECRET_KEY", new)
    monkeypatch.setattr(config, "TOTP_ENCRYPTION_KEY", dedicated)
    assert totp_lib.decrypt_secret(stored) is None                      # the step was forgotten
    monkeypatch.setattr(config, "TOTP_ENCRYPTION_KEY_OLD", [old])
    assert totp_lib.decrypt_secret(stored) == "JBSWY3DPEHPK3PXP"
    assert totp_lib.needs_reencrypt(stored)                             # so the next 2FA sign-in moves it over
    fresh = totp_lib.encrypt_secret("JBSWY3DPEHPK3PXP")
    monkeypatch.setattr(config, "TOTP_ENCRYPTION_KEY_OLD", [])
    assert totp_lib.decrypt_secret(fresh) == "JBSWY3DPEHPK3PXP"


@pytest.mark.parametrize("name", [".env.example", ".env.demo"])
def test_the_example_files_contain_no_usable_secret(name):
    path = BACKEND.parent / name
    if not path.exists():
        pytest.skip("not in this checkout")
    text = path.read_text(encoding="utf-8")
    for var in ("SECRET_KEY", "POSTGRES_PASSWORD"):
        assert re.findall(rf"(?m)^{var}=(.*)$", text) == [""]
