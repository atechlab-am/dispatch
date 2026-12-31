"""One shared rate limiter, keyed on the real client IP.

Behind a reverse proxy the socket peer is the proxy, so keying on it puts every user in one
bucket (one noisy client locks everyone out, and a single attacker is never throttled apart from
everyone else). The deployment's nginx appends the address it saw to X-Forwarded-For, so with
TRUSTED_PROXY_COUNT hops in front of the app the real client is the Nth entry from the *right*.
Entries further left are whatever the client chose to send and are never trusted.
"""
from fastapi import Request
from slowapi import Limiter

from . import config


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    hops = config.TRUSTED_PROXY_COUNT
    if hops <= 0:
        return peer
    forwarded = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    if len(forwarded) >= hops:
        return forwarded[-hops]
    return peer  # header missing/short: the request didn't come through the expected proxy chain


# Count per endpoint, not per URL (slowapi's default): otherwise every new slug in /portal/slug/{slug}
# starts a fresh count and guessing is never limited.
limiter = Limiter(key_func=client_ip, key_style="endpoint")
