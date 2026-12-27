"""Client-portal tenancy: a portal account sees its own company group and nothing else."""
import itertools

import pytest

from .conftest import activate_portal

_n = itertools.count(1)


def _client(client, admin_headers, name, company="", slug=None):
    r = client.post("/api/clients", json={
        "name": name, "email": f"{name.lower().replace(' ', '')}@t.com", "phone": "", "address": "",
        "client_type": "business", "company": company, "notes": "", "slug": slug,
    }, headers=admin_headers)
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _account(client, admin_headers, client_id, email):
    r = client.post("/api/portal/accounts", json={
        "client_id": client_id, "email": email, "name": "Portal User", "password": "Passw0rd!long",
    }, headers=admin_headers)
    assert r.status_code == 201, r.text
    activate_portal(email)
    return r.json()


def _login(client, email, slug=None):
    return client.post("/api/portal/auth/login", json={"email": email, "password": "Passw0rd!long", "slug": slug})


def _ticket(client, admin_headers, client_id, title):
    r = client.post("/api/tickets", json={
        "status": "Open", "priority": "Medium", "client_type": "business", "client_name": "x",
        "client_email": "x@x.com", "client_phone": "", "client_address": "", "title": title,
        "description": "", "internal_notes": "", "travel_fee": "travel_none",
        "service_lines": [], "hour_logs": [], "client_id": client_id,
    }, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture()
def world(client, admin_headers):
    k = next(_n)
    acme_a = _client(client, admin_headers, f"AcmeA{k}", company=f"Acme{k}", slug=f"acme-{k}")
    acme_b = _client(client, admin_headers, f"AcmeB{k}", company=f"Acme{k}")
    other = _client(client, admin_headers, f"Other{k}", company=f"Other{k}", slug=f"other-{k}")
    loner = _client(client, admin_headers, f"Loner{k}", company="", slug=f"loner-{k}")
    return dict(k=k, acme_a=acme_a, acme_b=acme_b, other=other, loner=loner)


def _auth(client, email, slug=None):
    r = _login(client, email, slug)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_slug_lookup_does_not_leak_group_members(client, world):
    r = client.get(f"/api/portal/slug/acme-{world['k']}")
    assert r.status_code == 200
    assert "member_ids" not in r.json()


def test_me_reports_portal_slugs(client, admin_headers, world):
    k = world["k"]
    _account(client, admin_headers, world["acme_b"], f"b{k}@acme.com")   # contact record without a slug
    h = _auth(client, f"b{k}@acme.com", f"acme-{k}")
    assert client.get("/api/portal/auth/me", headers=h).json()["portal_slugs"] == [f"acme-{k}"]


def test_login_email_is_case_insensitive_and_unknown_email_runs_bcrypt(client, admin_headers, world, monkeypatch):
    from app.routers import portal
    k = world["k"]
    _account(client, admin_headers, world["acme_a"], f"case{k}@acme.com")
    assert _login(client, f"CASE{k}@Acme.com").status_code == 200

    calls = []
    real = portal.verify_password
    monkeypatch.setattr(portal, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    assert _login(client, f"nobody{k}@acme.com").status_code == 401
    assert calls == [portal._DUMMY_HASH]   # a bcrypt check ran even though the account does not exist


def test_login_with_other_companys_slug_fails(client, admin_headers, world):
    k = world["k"]
    _account(client, admin_headers, world["acme_a"], f"a{k}@acme.com")
    assert _login(client, f"a{k}@acme.com", f"other-{k}").status_code == 401
    assert _login(client, f"a{k}@acme.com", f"acme-{k}").status_code == 200


def test_group_members_share_tickets_but_other_company_cannot_see_them(client, admin_headers, world):
    k = world["k"]
    t_b = _ticket(client, admin_headers, world["acme_b"], "Acme B ticket")
    t_o = _ticket(client, admin_headers, world["other"], "Other ticket")
    _account(client, admin_headers, world["acme_a"], f"a{k}@acme.com")
    _account(client, admin_headers, world["other"], f"o{k}@other.com")

    acme = _auth(client, f"a{k}@acme.com")
    other = _auth(client, f"o{k}@other.com")

    assert t_b in {t["id"] for t in client.get("/api/portal/tickets", headers=acme).json()}
    assert t_o not in {t["id"] for t in client.get("/api/portal/tickets", headers=acme).json()}
    assert client.get(f"/api/portal/tickets/{t_b}", headers=acme).status_code == 200
    assert client.get(f"/api/portal/tickets/{t_b}", headers=other).status_code == 404
    assert client.get(f"/api/portal/tickets/{t_o}", headers=acme).status_code == 404


def test_client_without_company_sees_only_itself(client, admin_headers, world):
    k = world["k"]
    t_l = _ticket(client, admin_headers, world["loner"], "Loner ticket")
    t_o = _ticket(client, admin_headers, world["other"], "Other ticket 2")
    _account(client, admin_headers, world["loner"], f"l{k}@loner.com")
    h = _auth(client, f"l{k}@loner.com")
    ids = {t["id"] for t in client.get("/api/portal/tickets", headers=h).json()}
    assert t_l in ids and t_o not in ids


def test_blank_companies_are_never_grouped_together(client, admin_headers):
    # Two unrelated clients that both have an empty company must not share a tenant.
    k = next(_n)
    c1 = _client(client, admin_headers, f"BlankOne{k}", company="", slug=f"blank-one-{k}")
    c2 = _client(client, admin_headers, f"BlankTwo{k}", company="   ")
    t2 = _ticket(client, admin_headers, c2, "Blank two ticket")
    _account(client, admin_headers, c1, f"bl{k}@blank.com")
    h = _auth(client, f"bl{k}@blank.com")
    assert client.get(f"/api/portal/tickets/{t2}", headers=h).status_code == 404


def test_portal_admin_reset_and_deactivation_kill_existing_access_tokens(client, admin_headers, world):
    import time
    k = world["k"]
    acct = _account(client, admin_headers, world["acme_a"], f"rev{k}@acme.com")
    old = _auth(client, f"rev{k}@acme.com")
    assert client.get("/api/portal/tickets", headers=old).status_code == 200
    time.sleep(0.01)
    r = client.patch(f"/api/portal/accounts/{acct['id']}", json={"password": "Another-pass-77"}, headers=admin_headers)
    assert r.status_code == 200
    assert client.get("/api/portal/tickets", headers=old).status_code == 401

    fresh = client.post("/api/portal/auth/login", json={"email": f"rev{k}@acme.com", "password": "Another-pass-77"})
    assert fresh.status_code == 200
    fh = {"Authorization": f"Bearer {fresh.json()['access_token']}"}
    time.sleep(0.01)
    client.patch(f"/api/portal/accounts/{acct['id']}", json={"active": False}, headers=admin_headers)
    client.patch(f"/api/portal/accounts/{acct['id']}", json={"active": True}, headers=admin_headers)
    assert client.get("/api/portal/tickets", headers=fh).status_code == 401
