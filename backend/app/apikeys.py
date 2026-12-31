"""API keys for scripts and AI agents.

A key is sent like a JWT: `Authorization: Bearer dsp_...`. `security.get_current_user` hands any
token starting with `dsp_` to `authenticate_api_key`, so every route that accepts a staff login
accepts a key too. That one check also enforces, for keys only:

  * scope        read = GET/HEAD only; write = no deletes; full = everything the owner can do
  * blocked      account and security routes refuse keys whatever the scope (BLOCKED_ROUTES)
  * allowed_ips  optional per-key allow-list of IPs/CIDRs (client IP as ratelimit.client_ip sees it)
  * rate limit   API_KEY_RATE_LIMIT per key
  * expiry, revocation, owner deactivation

The key itself is never stored: only its SHA-256 (keys are 256 random bits, so a fast hash is enough).
"""
import hashlib
import ipaddress
import logging
import re
import secrets
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, Request, status
from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter
from sqlalchemy.orm import Session

from . import config
from .models.models import ApiKey, User
from .ratelimit import client_ip

logger = logging.getLogger(__name__)

KEY_PREFIX = "dsp_"
SCOPES = ("read", "write", "full")
MAX_ALLOWED_IPS = 20

_READ_METHODS = {"GET", "HEAD"}
_ANY = None  # "every method" in BLOCKED_ROUTES

# (methods, path pattern) that never accept an API key, whatever its scope. Matched against the full
# request path. Keep these to account/security surfaces: a key must not be able to mint more keys,
# change passwords or 2FA, manage user or portal accounts, or run/restore backups.
# Match on the prefix only, never with ".*": "." stops at a newline, but an id such as %0A5 still routes.
BLOCKED_ROUTES: list[tuple[Optional[set[str]], re.Pattern]] = [
    (_ANY, re.compile(r"^/api/auth/(?!me$)")),          # login/refresh/logout/2FA; GET /api/auth/me stays allowed
    (_ANY, re.compile(r"^/api/api-keys(/|$)")),          # keys are managed from a signed-in session only
    (_ANY, re.compile(r"^/api/backups(/|$)")),           # backup runs and restore
    ({"POST", "PUT", "PATCH", "DELETE"}, re.compile(r"^/api/users(/|$)")),            # staff accounts, passwords
    ({"POST", "PUT", "PATCH", "DELETE"}, re.compile(r"^/api/portal/accounts(/|$)")),  # client portal accounts
]

# Routes that delete although they are POSTs; a write key may not call them.
_BULK_DELETE = re.compile(r"/bulk[-/]delete$")

_rate_storage = MemoryStorage()
_rate_limiter = MovingWindowRateLimiter(_rate_storage)

# Per-request scratch space, created by RequestContextMiddleware. A dict (not a plain value) so that
# what a sync dependency records in its worker thread is visible to the endpoint and write_audit().
_request_ctx: ContextVar[Optional[dict]] = ContextVar("dispatch_request_ctx", default=None)


class RequestContextMiddleware:
    """Pure ASGI middleware: gives each HTTP request its own context dict."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = _request_ctx.set({})
        try:
            await self.app(scope, receive, send)
        finally:
            _request_ctx.reset(token)


def current_api_key_name() -> Optional[str]:
    """Name of the API key authenticating the current request, or None (JWT, background task)."""
    ctx = _request_ctx.get()
    return ctx.get("api_key_name") if ctx else None


def reset_rate_limits() -> None:
    _rate_storage.reset()


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_key() -> tuple[str, str, str]:
    """Return (raw key, display prefix, hash)."""
    raw = KEY_PREFIX + secrets.token_urlsafe(32)
    return raw, raw[:12], hash_key(raw)


def normalize_allowed_ips(entries: Optional[list[str]]) -> Optional[str]:
    """Validate an allow-list and return it as stored (comma-separated), or None for "any".

    Raises ValueError with a readable message for a bad entry."""
    cleaned = [e.strip() for e in (entries or []) if e and e.strip()]
    if not cleaned:
        return None
    if len(cleaned) > MAX_ALLOWED_IPS:
        raise ValueError(f"At most {MAX_ALLOWED_IPS} allowed IP entries")
    out = []
    for e in cleaned:
        try:
            out.append(str(ipaddress.ip_network(e, strict=False)))
        except ValueError:
            raise ValueError(f"Not an IP address or CIDR range: {e}")
    return ",".join(dict.fromkeys(out))


def ip_allowed(ip: str, allowed: Optional[str]) -> bool:
    if not allowed:
        return True
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in ipaddress.ip_network(n) for n in allowed.split(",") if n)


def as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def key_status(key: ApiKey, now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    if key.revoked_at is not None:
        return "revoked"
    if as_utc(key.expires_at) <= now:
        return "expired"
    return "active"


def route_blocked(method: str, path: str) -> bool:
    for methods, pattern in BLOCKED_ROUTES:
        if (methods is None or method in methods) and pattern.match(path):
            return True
    return False


def scope_allows(scope: str, method: str, path: str) -> bool:
    if scope == "full":
        return True
    if scope == "write":
        return method != "DELETE" and not _BULK_DELETE.search(path)
    return method in _READ_METHODS  # "read", and anything unexpected


def authenticate_api_key(request: Request, raw: str, db: Session) -> User:
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    if not config.FEATURE_API_KEYS:
        raise unauthorized

    key = db.query(ApiKey).filter(ApiKey.key_hash == hash_key(raw)).first()
    now = datetime.now(timezone.utc)
    if key is None or key_status(key, now) != "active":
        raise unauthorized
    user = db.query(User).filter(User.id == key.user_id, User.active == True).first()  # noqa: E712
    if user is None:
        raise unauthorized

    method = request.method.upper()
    path = request.scope["path"]   # what the router matched; request.url is partly built from the Host header
    ip = client_ip(request)

    if not ip_allowed(ip, key.allowed_ips):
        logger.warning("API key %s (id %s) refused from %s: not in its allowed IPs", key.prefix, key.id, ip)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This API key is not allowed from this address")
    if route_blocked(method, path):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This endpoint cannot be used with an API key")
    if not scope_allows(key.scope, method, path):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"This API key's scope ({key.scope}) does not allow this request")
    if not _rate_limiter.hit(parse(config.API_KEY_RATE_LIMIT), "api_key", str(key.id)):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="API key rate limit exceeded")

    # Record use at most once a minute per key, so a busy script doesn't write on every request.
    last = as_utc(key.last_used_at)
    if last is None or now - last >= timedelta(minutes=1) or key.last_used_ip != ip:
        db.query(ApiKey).filter(ApiKey.id == key.id).update(
            {"last_used_at": now, "last_used_ip": ip[:45]}, synchronize_session=False)
        db.commit()

    ctx = _request_ctx.get()
    if ctx is not None:
        ctx["api_key_name"] = key.name
    logger.info("API key %s (id %s, %s, user %s) %s %s from %s",
                key.prefix, key.id, key.scope, user.id, method, path, ip)
    return user
