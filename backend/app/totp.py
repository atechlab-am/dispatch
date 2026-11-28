"""TOTP (time-based one-time password) helpers for staff 2FA.

The base32 secret is encrypted at rest (Fernet, key derived from SECRET_KEY) in User.totp_secret —
a database leak or backup alone no longer yields working authenticator secrets. Rows written before
encryption existed hold the plain base32 string; they still work and are re-encrypted the next time
the user passes a 2FA check. Rotating SECRET_KEY makes stored secrets undecryptable, so users would
have to re-enroll 2FA (the same key already signs every session token). Backup codes are
bcrypt-hashed since, unlike a TOTP secret, they're used exactly like a password.
"""
import base64
import hashlib
import hmac
import io
import json
import logging
import secrets
import time

import pyotp
import qrcode
from cryptography.fernet import Fernet, InvalidToken
from passlib.context import CryptContext

from . import config

logger = logging.getLogger(__name__)

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

BACKUP_CODE_COUNT = 10
_ENC_PREFIX = "enc1:"


def _fernet() -> Fernet:
    key = hashlib.sha256(b"dispatch-totp-secret-v1:" + config.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(plain: str) -> str:
    return _ENC_PREFIX + _fernet().encrypt(plain.encode()).decode()


def is_encrypted(stored: str | None) -> bool:
    return bool(stored) and stored.startswith(_ENC_PREFIX)


def decrypt_secret(stored: str | None) -> str | None:
    """Plain base32 secret for a stored value (encrypted or legacy plaintext); None if unreadable."""
    if not stored:
        return None
    if not is_encrypted(stored):
        return stored
    try:
        return _fernet().decrypt(stored[len(_ENC_PREFIX):].encode()).decode()
    except InvalidToken:
        logger.error("Could not decrypt a stored TOTP secret — SECRET_KEY changed since it was enrolled?")
        return None


def generate_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, email: str, issuer: str = "Dispatch") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def qr_code_data_uri(uri: str) -> str:
    """Render the otpauth:// URI as a PNG data URI for inline <img src=...>."""
    img = qrcode.make(uri)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def verify_code_step(secret: str | None, code: str, last_step: int | None = None) -> int | None:
    """Return the 30-second time step `code` is valid for (current step ±1 for clock drift), or None.

    A step at or before `last_step` is rejected: each code works once, so a code seen over the
    shoulder or in a log can't be replayed inside its validity window."""
    if not secret or not code:
        return None
    code = code.strip().replace(" ", "")
    totp = pyotp.TOTP(secret)
    now_step = int(time.time()) // totp.interval
    for step in (now_step, now_step - 1, now_step + 1):
        if hmac.compare_digest(totp.at(step * totp.interval), code):
            if last_step is not None and step <= last_step:
                return None
            return step
    return None


def verify_code(secret: str | None, code: str) -> bool:
    return verify_code_step(secret, code) is not None


def generate_backup_codes() -> tuple[list[str], str]:
    """Return (plaintext codes to show the user once, JSON of their bcrypt hashes to store)."""
    codes = [secrets.token_hex(4) for _ in range(BACKUP_CODE_COUNT)]
    hashed = [_pwd_context.hash(c) for c in codes]
    return codes, json.dumps(hashed)


def consume_backup_code(stored_json: str, code: str) -> str | None:
    """Return the updated stored_json with the matched code removed, or None if no match."""
    if not stored_json or not code:
        return None
    hashes = json.loads(stored_json)
    for h in hashes:
        if _pwd_context.verify(code, h):
            remaining = [x for x in hashes if x != h]
            return json.dumps(remaining)
    return None
