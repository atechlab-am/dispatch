"""Personal API keys: creation, scopes, blocked routes, IP allow-list, rate limit, expiry/revocation,
audit labelling and the OpenAPI spec endpoint."""
from datetime import datetime, timedelta, timezone

import pytest

from app import config
from app.apikeys import hash_key
from app.models.models import ApiKey, User, UserRole
from app.security import hash_password
import app.database as _db

from tests.test_tickets import TICKET_BASE


@pytest.fixture(autouse=True)
def _enable_api_keys(monkeypatch):
    monkeypatch.setattr(config, "FEATURE_API_KEYS", True)
    # These tests create many keys for the shared admin; the limit itself is tested on its own user.
    monkeypatch.setattr(config, "API_KEY_MAX_PER_USER", 1000)


def _create(client, headers, **body):
    body.setdefault("name", "test key")
    r = client.post("/api/api-keys", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _bearer(key):
    return {"Authorization": f"Bearer {key}"}


def _ticket(client, headers):
    r = client.post("/api/tickets", json=TICKET_BASE, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ─── Feature toggle ──────────────────────────────────────────────────────────

def test_feature_flag_exposed(client, admin_headers):
    r = client.get("/api/config", headers=admin_headers)
    assert r.json()["api_keys"] is True


def test_disabled_feature_blocks_management_and_keys(client, admin_headers):
    k = _create(client, admin_headers)
    config.FEATURE_API_KEYS = False
    assert client.post("/api/api-keys", json={"name": "x"}, headers=admin_headers).status_code == 503
    assert client.get("/api/api-keys", headers=admin_headers).status_code == 503
    assert client.get("/api/tickets", headers=_bearer(k["key"])).status_code == 401
    config.FEATURE_API_KEYS = True
    assert client.get("/api/tickets", headers=_bearer(k["key"])).status_code == 200


# ─── Creation and listing ────────────────────────────────────────────────────

def test_create_returns_key_once_and_stores_only_hash(client, admin_headers):
    k = _create(client, admin_headers, name="backup script")
    assert k["key"].startswith("dsp_") and len(k["key"]) > 40
    assert k["prefix"] == k["key"][:12]
    assert k["scope"] == "read"          # default
    assert k["status"] == "active"
    exp = datetime.fromisoformat(k["expires_at"].replace("Z", "+00:00"))
    assert timedelta(days=89) < exp - datetime.now(timezone.utc) <= timedelta(days=90)

    listed = client.get("/api/api-keys", headers=admin_headers).json()
    row = next(x for x in listed if x["id"] == k["id"])
    assert "key" not in row and "key_hash" not in row

    with _db.SessionLocal() as db:
        stored = db.get(ApiKey, k["id"])
        assert stored.key_hash == hash_key(k["key"])
        assert k["key"] not in (stored.key_hash, stored.prefix)


def test_create_validation(client, admin_headers):
    assert client.post("/api/api-keys", json={"name": "x", "scope": "admin"}, headers=admin_headers).status_code == 422
    assert client.post("/api/api-keys", json={"name": ""}, headers=admin_headers).status_code == 422
    assert client.post("/api/api-keys", json={"name": "x", "expires_in_days": 0}, headers=admin_headers).status_code == 422
    r = client.post("/api/api-keys", json={"name": "x", "expires_in_days": config.API_KEY_MAX_DAYS + 1}, headers=admin_headers)
    assert r.status_code == 422
    r = client.post("/api/api-keys", json={"name": "x", "allowed_ips": ["not-an-ip"]}, headers=admin_headers)
    assert r.status_code == 422 and "not-an-ip" in r.json()["detail"]


def test_allowed_ips_are_normalised(client, admin_headers):
    k = _create(client, admin_headers, allowed_ips=["192.0.2.21", "192.0.2.0/24", " 192.0.2.21 "])
    assert k["allowed_ips"] == ["192.0.2.21/32", "192.0.2.0/24"]


def test_active_key_limit(client, monkeypatch):
    with _db.SessionLocal() as db:
        db.add(User(email="limit@test.com", name="Limit", password_hash=hash_password("limitpass1"),
                    role=UserRole.technician))
        db.commit()
    h = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": "limit@test.com", "password": "limitpass1"}).json()["access_token"]}
    monkeypatch.setattr(config, "API_KEY_MAX_PER_USER", 2)
    a = _create(client, h)
    _create(client, h)
    assert client.post("/api/api-keys", json={"name": "third"}, headers=h).status_code == 409
    client.delete(f"/api/api-keys/{a['id']}", headers=h)   # revoked keys don't count
    _create(client, h)


def test_listing_is_per_user_unless_admin_asks_for_all(client, admin_headers, tech_headers):
    tk = _create(client, tech_headers, name="tech key")
    ak = _create(client, admin_headers, name="admin key")
    tech_all = client.get("/api/api-keys?all=true", headers=tech_headers).json()
    assert tk["id"] in {x["id"] for x in tech_all} and ak["id"] not in {x["id"] for x in tech_all}
    assert ak["id"] not in {x["id"] for x in client.get("/api/api-keys", headers=tech_headers).json()}
    admin_all = client.get("/api/api-keys?all=true", headers=admin_headers).json()
    assert {tk["id"], ak["id"]} <= {x["id"] for x in admin_all}
    assert next(x for x in admin_all if x["id"] == tk["id"])["user_name"] == "Test Tech"


# ─── Revocation, expiry, deactivation ────────────────────────────────────────

def test_revoked_key_stops_working(client, admin_headers):
    k = _create(client, admin_headers)
    assert client.get("/api/tickets", headers=_bearer(k["key"])).status_code == 200
    assert client.delete(f"/api/api-keys/{k['id']}", headers=admin_headers).status_code == 204
    assert client.get("/api/tickets", headers=_bearer(k["key"])).status_code == 401
    row = next(x for x in client.get("/api/api-keys", headers=admin_headers).json() if x["id"] == k["id"])
    assert row["status"] == "revoked"


def test_revoke_permissions(client, admin_headers, tech_headers):
    ak = _create(client, admin_headers)
    tk = _create(client, tech_headers)
    assert client.delete(f"/api/api-keys/{ak['id']}", headers=tech_headers).status_code == 404
    assert client.delete(f"/api/api-keys/{tk['id']}", headers=admin_headers).status_code == 204
    assert client.delete("/api/api-keys/999999", headers=admin_headers).status_code == 404


def test_expired_key_refused(client, admin_headers):
    k = _create(client, admin_headers)
    with _db.SessionLocal() as db:
        db.query(ApiKey).filter(ApiKey.id == k["id"]).update(
            {"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)})
        db.commit()
    assert client.get("/api/tickets", headers=_bearer(k["key"])).status_code == 401
    row = next(x for x in client.get("/api/api-keys", headers=admin_headers).json() if x["id"] == k["id"])
    assert row["status"] == "expired"


def test_deactivated_owner_key_refused(client, admin_headers):
    r = client.post("/api/users", json={"email": "gone@test.com", "name": "Gone", "password": "gonepass1",
                                        "role": "technician"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    h = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": "gone@test.com", "password": "gonepass1"}).json()["access_token"]}
    k = _create(client, h)
    assert client.get("/api/tickets", headers=_bearer(k["key"])).status_code == 200
    assert client.delete(f"/api/users/{uid}", headers=admin_headers).status_code == 204
    assert client.get("/api/tickets", headers=_bearer(k["key"])).status_code == 401


def test_unknown_key_refused(client):
    assert client.get("/api/tickets", headers=_bearer("dsp_" + "x" * 43)).status_code == 401


# ─── Scopes ──────────────────────────────────────────────────────────────────

def test_read_scope_is_get_only(client, admin_headers):
    k = _create(client, admin_headers, scope="read")
    assert client.get("/api/tickets", headers=_bearer(k["key"])).status_code == 200
    r = client.post("/api/tickets", json=TICKET_BASE, headers=_bearer(k["key"]))
    assert r.status_code == 403 and "read" in r.json()["detail"]


def test_write_scope_cannot_delete(client, admin_headers):
    k = _create(client, admin_headers, scope="write")
    tid = _ticket(client, _bearer(k["key"]))
    assert client.put(f"/api/tickets/{tid}", json={**TICKET_BASE, "title": "edited by script"},
                      headers=_bearer(k["key"])).status_code == 200
    assert client.delete(f"/api/tickets/{tid}", headers=_bearer(k["key"])).status_code == 403
    r = client.post("/api/leads/bulk-delete", json={"lead_ids": [1]}, headers=_bearer(k["key"]))
    assert r.status_code == 403
    r = client.post("/api/materials/bulk/delete", json={"ids": [1]}, headers=_bearer(k["key"]))
    assert r.status_code == 403


def test_full_scope_can_delete(client, admin_headers):
    k = _create(client, admin_headers, scope="full")
    tid = _ticket(client, admin_headers)
    assert client.delete(f"/api/tickets/{tid}", headers=_bearer(k["key"])).status_code in (200, 204)


def test_key_inherits_owner_role(client, tech_headers):
    k = _create(client, tech_headers, scope="full")
    assert client.get("/api/users", headers=_bearer(k["key"])).status_code == 403   # admin-only list


# ─── Blocked routes ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("method,path", [
    ("post", "/api/api-keys"),
    ("get", "/api/api-keys"),
    ("delete", "/api/api-keys/1"),
    ("get", "/api/backups"),
    ("post", "/api/backups/run"),
    ("post", "/api/backups/restore"),
    ("put", "/api/users/me/password"),
    ("post", "/api/users"),
    ("put", "/api/users/1"),
    ("post", "/api/auth/2fa/setup"),
    ("post", "/api/auth/2fa/disable"),
    ("post", "/api/auth/logout"),
    ("post", "/api/portal/accounts"),
    ("patch", "/api/portal/accounts/1"),
])
def test_blocked_routes_refuse_full_admin_key(client, admin_headers, method, path):
    k = _create(client, admin_headers, scope="full")
    r = getattr(client, method)(path, headers=_bearer(k["key"]), **({} if method in ("get", "delete") else {"json": {}}))
    assert r.status_code == 403, (method, path, r.status_code, r.text)
    assert "API key" in r.json()["detail"]


@pytest.mark.parametrize("host", ["x?", "x#", "x/api/tickets?", "x\\", "a@b", ""])
def test_blocked_routes_ignore_the_host_header(client, admin_headers, host):
    k = _create(client, admin_headers, scope="full")
    headers = {**_bearer(k["key"]), "Host": host}
    assert client.post("/api/users", json={}, headers=headers).status_code == 403
    assert client.get("/api/backups", headers=headers).status_code == 403


@pytest.mark.parametrize("scope", ["write", "full"])
def test_blocked_routes_cannot_be_reached_with_a_newline_in_the_path(client, admin_headers, scope):
    """%0A before an id still reaches the route (ids are read with the whitespace stripped)."""
    r = client.post("/api/users", json={"email": f"nl-{scope}@test.com", "name": "Nl", "password": "originalpw1",
                                        "role": "technician"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    other = _create(client, admin_headers)
    h = _bearer(_create(client, admin_headers, scope=scope)["key"])
    body = {"email": f"nl-{scope}@test.com", "name": "Nl", "role": "admin", "active": True, "password": "takenover1"}
    assert client.put(f"/api/users/%0A{uid}", json=body, headers=h).status_code == 403
    assert client.patch("/api/portal/accounts/%0A1", json={"password": "takenover1"}, headers=h).status_code == 403
    assert client.delete(f"/api/api-keys/%0A{other['id']}", headers=h).status_code == 403


def test_no_blocked_route_opens_up_with_a_newline_in_an_id():
    import re

    from app.apikeys import route_blocked
    from app.main import app
    missed = []
    for template, ops in app.openapi()["paths"].items():
        plain = re.sub(r"\{[^}]+\}", "7", template)
        variants = [plain + "\n"] + [re.sub(r"\{[^}]+\}", v, template) for v in ("\n7", "7\n")]
        for method in (m.upper() for m in ops):
            if route_blocked(method, plain):
                missed += [(method, p) for p in variants if not route_blocked(method, p)]
    assert missed == []


def test_every_deleting_post_route_is_closed_to_write_keys():
    from app.apikeys import scope_allows
    from app.main import app
    paths = [p for p, ops in app.openapi()["paths"].items() if "post" in ops and "delete" in p.lower()]
    assert paths
    assert [p for p in paths if scope_allows("write", "POST", p)] == []


def test_auth_me_allowed(client, admin_headers):
    k = _create(client, admin_headers)
    r = client.get("/api/auth/me", headers=_bearer(k["key"]))
    assert r.status_code == 200 and r.json()["email"] == "admin@test.com"


def test_users_list_readable_by_admin_key(client, admin_headers):
    k = _create(client, admin_headers)
    assert client.get("/api/users", headers=_bearer(k["key"])).status_code == 200


# ─── IP allow-list, rate limit, last used ────────────────────────────────────

def test_ip_allow_list(client, admin_headers, monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 1)
    k = _create(client, admin_headers, allowed_ips=["192.0.2.0/24"])
    ok = client.get("/api/tickets", headers={**_bearer(k["key"]), "X-Forwarded-For": "192.0.2.21"})
    assert ok.status_code == 200
    bad = client.get("/api/tickets", headers={**_bearer(k["key"]), "X-Forwarded-For": "198.51.100.7"})
    assert bad.status_code == 403
    with _db.SessionLocal() as db:
        assert db.get(ApiKey, k["id"]).last_used_ip == "192.0.2.21"


def test_rate_limit_per_key(client, admin_headers, monkeypatch):
    monkeypatch.setattr(config, "API_KEY_RATE_LIMIT", "3/minute")
    a = _create(client, admin_headers)
    b = _create(client, admin_headers)
    for _ in range(3):
        assert client.get("/api/tickets", headers=_bearer(a["key"])).status_code == 200
    assert client.get("/api/tickets", headers=_bearer(a["key"])).status_code == 429
    assert client.get("/api/tickets", headers=_bearer(b["key"])).status_code == 200   # separate bucket


def test_last_used_recorded(client, admin_headers):
    k = _create(client, admin_headers)
    assert k["last_used_at"] is None
    client.get("/api/tickets", headers=_bearer(k["key"]))
    row = next(x for x in client.get("/api/api-keys", headers=admin_headers).json() if x["id"] == k["id"])
    assert row["last_used_at"] is not None and row["last_used_ip"]


# ─── Audit trail ─────────────────────────────────────────────────────────────

def test_audit_entries_name_the_key(client, admin_headers):
    k = _create(client, admin_headers, name="ai-agent", scope="write")
    tid = _ticket(client, _bearer(k["key"]))
    entries = client.get(f"/api/tickets/{tid}/audit", headers=admin_headers).json()
    assert entries and all(e["actor_label"] == "Test Admin (API key: ai-agent)" for e in entries)

    tid2 = _ticket(client, admin_headers)   # the label must not leak into later JWT requests
    entries2 = client.get(f"/api/tickets/{tid2}/audit", headers=admin_headers).json()
    assert entries2 and all(e["actor_label"] == "Test Admin" for e in entries2)


# ─── OpenAPI spec ────────────────────────────────────────────────────────────

def test_openapi_spec(client, admin_headers):
    r = client.get("/api/openapi.json", headers=admin_headers)
    assert r.status_code == 200
    spec = r.json()
    assert "/api/tickets" in spec["paths"] and "/api/api-keys" in spec["paths"]
    k = _create(client, admin_headers, scope="read")
    assert client.get("/api/openapi.json", headers=_bearer(k["key"])).status_code == 200
    assert client.get("/api/openapi.json").status_code in (401, 403)
