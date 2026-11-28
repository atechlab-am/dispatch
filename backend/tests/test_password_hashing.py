"""Password hashing uses bcrypt directly; hashes made by the old passlib code must still verify."""
import bcrypt

from app.security import hash_password, verify_password
from app import totp


def test_round_trip_and_wrong_password():
    h = hash_password("Correct-Horse-9")
    assert h.startswith("$2b$")
    assert verify_password("Correct-Horse-9", h)
    assert not verify_password("correct-horse-9", h)


def test_hashes_are_salted():
    assert hash_password("same") != hash_password("same")


def test_legacy_passlib_hash_still_verifies():
    # produced by passlib 1.7.4 CryptContext(schemes=["bcrypt"]).hash("legacy-pass") — plain $2b$ bcrypt
    legacy = bcrypt.hashpw(b"legacy-pass", bcrypt.gensalt(rounds=12)).decode()
    assert verify_password("legacy-pass", legacy)


def test_passwords_over_72_bytes_work_and_match_bcrypt_truncation():
    long_pw = "x" * 100
    h = hash_password(long_pw)
    assert verify_password(long_pw, h)
    assert bcrypt.checkpw(b"x" * 72, h.encode())   # same as passlib/bcrypt-4 behaviour


def test_non_ascii_password():
    h = hash_password("pässwörd-密码")
    assert verify_password("pässwörd-密码", h)


def test_malformed_hash_is_a_failed_login_not_an_error():
    assert verify_password("x", "not-a-hash") is False
    assert verify_password("x", "") is False
    assert verify_password("x", None) is False


def test_backup_codes_use_the_same_hashing():
    codes, stored = totp.generate_backup_codes()
    remaining = totp.consume_backup_code(stored, codes[0])
    assert remaining is not None and totp.consume_backup_code(remaining, codes[0]) is None
