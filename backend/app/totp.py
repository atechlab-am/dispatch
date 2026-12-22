"""TOTP (time-based one-time password) helpers for staff 2FA.

The base32 secret is encrypted at rest (Fernet) in User.totp_secret — a database leak or backup alone no
longer yields working authenticator secrets. The key is TOTP_ENCRYPTION_KEY when set, otherwise derived from
SECRET_KEY (the original behaviour). Decryption also tries the SECRET_KEY-derived key and every
TOTP_ENCRYPTION_KEY_OLD value, so setting or rotating the key does not lock anyone out: a secret held under
any key other than the current one is re-encrypted the next time the user passes a 2FA check
(`needs_reencrypt`). Rows written before encryption existed hold the plain base32 string and are upgraded
the same way. Backup codes are bcrypt-hashed since, unlike a TOTP secret, they're used exactly like a
password.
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
import qrcode.image.svg
from cryptography.fernet import Fernet, InvalidToken

from . import config
from .security import hash_password, verify_password

logger = logging.getLogger(__name__)

BACKUP_CODE_COUNT = 10
_ENC_PREFIX = "enc1:"


def _fernet_for(material: str) -> Fernet:
    key = hashlib.sha256(b"dispatch-totp-secret-v1:" + material.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _primary_material() -> str:
    return config.TOTP_ENCRYPTION_KEY or config.SECRET_KEY


def _all_materials() -> list[str]:
    """Current key first, then every key an existing secret might still be encrypted under."""
    out = []
    for m in [_primary_material(), config.SECRET_KEY, *config.TOTP_ENCRYPTION_KEY_OLD]:
        if m not in out:
            out.append(m)
    return out


def encrypt_secret(plain: str) -> str:
    return _ENC_PREFIX + _fernet_for(_primary_material()).encrypt(plain.encode()).decode()


def is_encrypted(stored: str | None) -> bool:
    return bool(stored) and stored.startswith(_ENC_PREFIX)


def _decrypt_with(stored: str, material: str) -> str | None:
    try:
        return _fernet_for(material).decrypt(stored[len(_ENC_PREFIX):].encode()).decode()
    except InvalidToken:
        return None


def decrypt_secret(stored: str | None) -> str | None:
    """Plain base32 secret for a stored value (encrypted or legacy plaintext); None if unreadable."""
    if not stored:
        return None
    if not is_encrypted(stored):
        return stored
    for material in _all_materials():
        plain = _decrypt_with(stored, material)
        if plain is not None:
            return plain
    logger.error("Could not decrypt a stored TOTP secret — was TOTP_ENCRYPTION_KEY (or SECRET_KEY) changed "
                 "without keeping the old value in TOTP_ENCRYPTION_KEY_OLD?")
    return None


def needs_reencrypt(stored: str | None) -> bool:
    """True when the stored secret is plaintext or encrypted under anything but the current key."""
    if not stored:
        return False
    if not is_encrypted(stored):
        return True
    return _decrypt_with(stored, _primary_material()) is None


def generate_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, email: str, issuer: str = "Dispatch") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def qr_code_data_uri(uri: str) -> str:
    """Render the otpauth:// URI as an SVG data URI for inline <img src=...>.

    SVG because it needs no imaging library. The "Fill" variant draws a white background, so the code
    still scans on a dark page."""
    buf = io.BytesIO()
    qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathFillImage).save(buf)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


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
    hashed = [hash_password(c) for c in codes]
    return codes, json.dumps(hashed)


def backup_codes_remaining(stored_json: str | None) -> int:
    """How many unused backup codes are left (the stored value is a JSON list of hashes)."""
    if not stored_json:
        return 0
    try:
        return len(json.loads(stored_json))
    except ValueError:
        return 0


def consume_backup_code(stored_json: str, code: str) -> str | None:
    """Return the updated stored_json with the matched code removed, or None if no match."""
    if not stored_json or not code:
        return None
    hashes = json.loads(stored_json)
    for h in hashes:
        if verify_password(code, h):
            remaining = [x for x in hashes if x != h]
            return json.dumps(remaining)
    return None
