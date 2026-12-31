"""Refuse to run with a missing, weak or publicly known SECRET_KEY.

SECRET_KEY signs every sign-in token, so anyone who knows it can sign in as any user. Older versions of
.env.example and .env.demo contained a ready-to-use value, which anybody can read on GitHub. Those values are
listed here as SHA-256 hashes only, so this file doesn't publish them once more.

entrypoint.sh and the update scripts run this file on its own (`python3 -m app.secret_key_check`): before the
database is upgraded, and before the running version is stopped.
"""
import hashlib
import sys

PLACEHOLDERS = {"changeme", "secret", "your-secret-key", "change-this"}

# SHA-256 of every SECRET_KEY value that was ever in .env.example or .env.demo
PUBLISHED_SHA256 = {
    "09d9e3ac116e79556c0855929dc1400db7ecae4ccc52608523aaa5cb6e028909",
    "b7560d2c677febc1adc2dff1b81f068e4411ff02bd143ff8061ea7945a2f8375",
    "e3a5858302407e37ee23e1f78369808472a7f013de078713551d671ee8ffb2f9",
}


def is_published(key: str) -> bool:
    return hashlib.sha256(key.strip().encode()).hexdigest() in PUBLISHED_SHA256


def validate_secret_key(key: str | None) -> None:
    key = (key or "").strip()
    if is_published(key):
        raise RuntimeError(
            "SECRET_KEY is an example value from the public Dispatch repository, so anyone could sign in as any "
            "user. Make a new one with: openssl rand -hex 32 and put it in .env as SECRET_KEY. If anyone uses "
            "two-factor sign-in (2FA), also add the old value to TOTP_ENCRYPTION_KEY_OLD in .env, or they have to "
            "set up 2FA again. Steps: docs/operations.md, \"Replacing SECRET_KEY\"."
        )
    if len(key) < 32 or key.lower() in PLACEHOLDERS:
        raise RuntimeError(
            "SECRET_KEY is missing, too short, or is a placeholder. "
            "Generate one with: openssl rand -hex 32"
        )


if __name__ == "__main__":
    import os

    from dotenv import load_dotenv

    load_dotenv()
    try:
        validate_secret_key(os.environ.get("SECRET_KEY"))
    except RuntimeError as e:
        sys.exit(f"ERROR: {e}")
