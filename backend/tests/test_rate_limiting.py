"""Rate limiting is keyed on the real client IP (not the proxy's) and covers the sensitive routes."""
import pytest
from starlette.requests import Request

from app import config
from app.ratelimit import client_ip, limiter


def _request(peer="10.0.0.2", xff=None):
    headers = [(b"x-forwarded-for", xff.encode())] if xff is not None else []
    return Request({"type": "http", "headers": headers, "client": (peer, 5555), "method": "GET", "path": "/"})


@pytest.fixture()
def proxies(monkeypatch):
    def _set(n):
        monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", n)
    return _set


# ─── client_ip ────────────────────────────────────────────────────────────────

def test_without_trusted_proxies_the_socket_peer_is_used_and_xff_ignored(proxies):
    proxies(0)
    assert client_ip(_request(xff="203.0.113.7")) == "10.0.0.2"


def test_one_proxy_uses_the_entry_that_proxy_appended(proxies):
    proxies(1)
    assert client_ip(_request(xff="203.0.113.7")) == "203.0.113.7"


def test_client_supplied_leading_entries_are_never_trusted(proxies):
    """A client can prepend anything; only the entry the trusted proxy appended (rightmost) counts."""
    proxies(1)
    assert client_ip(_request(xff="6.6.6.6, 203.0.113.7")) == "203.0.113.7"
    assert client_ip(_request(xff="9.9.9.9, 8.8.8.8, 203.0.113.7")) == "203.0.113.7"


def test_two_proxies_use_the_second_from_the_right(proxies):
    proxies(2)
    assert client_ip(_request(xff="203.0.113.7, 198.51.100.1")) == "203.0.113.7"
    assert client_ip(_request(xff="6.6.6.6, 203.0.113.7, 198.51.100.1")) == "203.0.113.7"


def test_missing_or_short_header_falls_back_to_the_peer(proxies):
    proxies(1)
    assert client_ip(_request()) == "10.0.0.2"
    proxies(2)
    assert client_ip(_request(xff="203.0.113.7")) == "10.0.0.2"


def test_blank_entries_are_skipped(proxies):
    proxies(1)
    assert client_ip(_request(xff="203.0.113.7, ")) == "203.0.113.7"


# ─── Buckets are per client IP ────────────────────────────────────────────────

def _bad_login(client, ip):
    return client.post("/api/auth/login", json={"email": "nobody@test.com", "password": "wrong-password"},
                       headers={"X-Forwarded-For": ip})


def test_each_client_ip_gets_its_own_login_bucket_behind_a_proxy(client, proxies):
    proxies(1)
    limiter.reset()
    statuses = [_bad_login(client, "203.0.113.10").status_code for _ in range(11)]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429                       # 11th from this IP is throttled …
    assert _bad_login(client, "203.0.113.11").status_code == 401   # … but another client isn't


def test_spoofing_a_leading_xff_entry_does_not_dodge_the_limit(client, proxies):
    proxies(1)
    limiter.reset()
    last = None
    for i in range(11):
        last = _bad_login(client, f"10.9.9.{i}, 203.0.113.50").status_code  # fresh fake each time
    assert last == 429


def test_without_a_proxy_everyone_shares_the_peer_bucket(client, proxies):
    """TRUSTED_PROXY_COUNT=0: X-Forwarded-For is ignored, so rotating it doesn't help (or hurt)."""
    proxies(0)
    limiter.reset()
    statuses = [_bad_login(client, f"203.0.113.{i}").status_code for i in range(11)]
    assert statuses[-1] == 429


# ─── Newly limited routes ─────────────────────────────────────────────────────

def test_restore_is_limited_to_three_per_minute(client, admin_headers, monkeypatch):
    monkeypatch.setattr("app.routers.backups.backup_module.restore_backup", lambda filename: None)
    monkeypatch.setattr("app.routers.backups.os._exit", lambda code: None)
    limiter.reset()
    codes = [client.post("/api/backups/restore",
                         json={"filename": "dispatch-backup-20260101-000000.tar.gz", "password": "wrong"},
                         headers=admin_headers).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]


def test_setup_complete_is_limited(client_no_seed):
    body = {"name": "A", "email": "a@test.com", "password": "short"}  # 422 each time, but still counted
    codes = [client_no_seed.post("/api/setup/complete", json=body).status_code for _ in range(11)]
    assert codes[-1] == 429


def test_portal_slug_lookup_is_limited(client):
    codes = [client.get("/api/portal/slug/does-not-exist").status_code for _ in range(61)]
    assert codes[0] == 404 and codes[-1] == 429


def test_guessing_different_portal_slugs_shares_one_limit(client):
    limiter.reset()
    codes = [client.get(f"/api/portal/slug/guess-{i}").status_code for i in range(61)]
    assert codes[0] == 404 and codes[-1] == 429
