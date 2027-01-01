"""Company names are unique; only admins delete clients and void invoices; the dashboard lists duplicates."""
from app import config, database
from app.models.models import Client, ClientPortalUser


def _add(client, headers, name, company, **extra):
    return client.post("/api/clients", json={"name": name, "company": company, "client_type": "business", **extra}, headers=headers)


def test_company_name_can_be_used_once(client, admin_headers):
    first = _add(client, admin_headers, "Rule Bakery", "Rule Bakery").json()
    for name in ("Rule Bakery", "  rule BAKERY "):
        r = _add(client, admin_headers, name, name)
        assert r.status_code == 409 and "already taken" in r.json()["detail"]
    assert _add(client, admin_headers, "Rule Bakery", "").status_code == 409
    assert _add(client, admin_headers, "Rita Rule", "Rule Bakery").status_code == 201      # a contact of that company
    # people may share a name
    for _ in range(2):
        assert client.post("/api/clients", json={"name": "Jo Same", "client_type": "residential"}, headers=admin_headers).status_code == 201

    other = _add(client, admin_headers, "Rule Cafe", "Rule Cafe").json()
    rename = lambda c, to: client.put(f"/api/clients/{c['id']}", json={"name": to, "company": to, "rename_company": True}, headers=admin_headers)
    assert rename(other, "RULE bakery").status_code == 409
    assert rename(first, "RULE Bakery").status_code == 200                                 # its own name, other capitals
    people = [c["company"] for c in client.get("/api/clients", headers=admin_headers).json() if c["name"] == "Rita Rule"]
    assert people == ["RULE Bakery"]


def test_older_company_without_company_field_counts(client, admin_headers):
    # A contact form can still leave the company empty; that record is a company by its name.
    old = _add(client, admin_headers, "Rule Plumbing", "").json()
    assert _add(client, admin_headers, "Rule Plumbing", "Rule Plumbing").status_code == 409
    r = client.put(f"/api/clients/{old['id']}", json={"name": "Rule Plumbing", "company": "Rule Plumbing", "rename_company": True}, headers=admin_headers)
    assert r.status_code == 200


def test_lead_with_a_taken_name_is_not_converted(client, admin_headers):
    _add(client, admin_headers, "Rule Garage", "Rule Garage")
    lead = client.post("/api/leads", json={"business_name": "Rule Garage"}, headers=admin_headers).json()
    client.post(f"/api/leads/{lead['id']}/stage", json={"stage": "won"}, headers=admin_headers)
    r = client.post(f"/api/leads/{lead['id']}/convert", headers=admin_headers)
    assert r.status_code == 409 and "already taken" in r.json()["detail"]
    assert client.get(f"/api/leads/{lead['id']}", headers=admin_headers).json()["converted_client_id"] is None


def test_technician_cannot_delete_a_client(client, admin_headers, tech_headers):
    cid = _add(client, tech_headers, "Rule Florist", "Rule Florist").json()["id"]
    assert client.delete(f"/api/clients/{cid}", headers=tech_headers).status_code == 403
    assert client.get(f"/api/clients/{cid}", headers=tech_headers).status_code == 200
    assert client.delete(f"/api/clients/{cid}", headers=admin_headers).status_code == 204


def test_technician_cannot_void_an_invoice(client, admin_headers, tech_headers):
    body = {"client_name": "Rule Client", "status": "Sent", "issue_date": "2027-01-01", "tax_rate": 0,
            "lines": [{"description": "Work", "qty": 1, "unit_price": 50}]}
    r = client.post("/api/invoices", json=body, headers=tech_headers)
    assert r.status_code == 201, r.text
    url = f"/api/invoices/{r.json()['id']}"
    assert client.put(url, json={**body, "status": "Void"}, headers=tech_headers).status_code == 403
    assert client.get(url, headers=admin_headers).json()["status"] == "Sent"
    assert client.put(url, json={**body, "notes": "changed"}, headers=tech_headers).status_code == 200   # other edits still work
    assert client.put(url, json={**body, "status": "Void"}, headers=admin_headers).status_code == 200


def _dups(client, headers, word):
    """Groups with a record whose name contains word (the test database is shared)."""
    groups = client.get("/api/dashboard", headers=headers).json()["duplicates"]
    return [(g["matched_on"], [(r["type"], r["name"]) for r in g["records"]]) for g in groups
            if any(word in r["name"] for r in g["records"])]


def _lead(client, headers, name, **extra):
    r = client.post("/api/leads", json={"business_name": name, **extra}, headers=headers)
    assert r.status_code == 201
    return r.json()


def test_converted_lead_has_no_portal_until_it_is_switched_on(client, admin_headers):
    lead = _lead(client, admin_headers, "Portal Off Bakery", contact_email="owner@portal-off.example")
    client.post(f"/api/leads/{lead['id']}/stage", json={"stage": "won"}, headers=admin_headers)
    r = client.post(f"/api/leads/{lead['id']}/convert", headers=admin_headers)
    assert r.status_code in (200, 201)
    db = database.SessionLocal()
    try:
        made = db.query(Client).filter(Client.company == "Portal Off Bakery").one()
        assert made.slug is None
        assert db.query(ClientPortalUser).filter(ClientPortalUser.client_id == made.id).count() == 0
    finally:
        db.close()
    assert _dups(client, admin_headers, "Portal Off") == []   # the lead and the client made from it


def test_dashboard_lists_duplicates(client, admin_headers, tech_headers):
    _add(client, admin_headers, "Dupcheck Diner Inc.", "Dupcheck Diner Inc.", phone="+1 (514) 555-7001")
    _lead(client, admin_headers, "DUPCHECK  Diner")
    _lead(client, admin_headers, "Another Dupcheck", phone="514-555-7001")
    expected = [(["name", "phone"], [("client", "Dupcheck Diner Inc."), ("lead", "DUPCHECK  Diner"), ("lead", "Another Dupcheck")])]
    assert _dups(client, admin_headers, "Dupcheck") == expected
    assert _dups(client, tech_headers, "Dupcheck") == expected


def test_contacts_of_one_company_are_not_duplicates(client, admin_headers):
    for name in ("Kinfolk Ltd", "Ann Kinfolk", "Bob Kinfolk"):
        assert _add(client, admin_headers, name, "Kinfolk Ltd", phone="514-555-7002", email="info@kinfolk.example").status_code == 201
    assert _dups(client, admin_headers, "Kinfolk") == []
    _add(client, admin_headers, "ann kinfolk", "Kinfolk Ltd")
    assert _dups(client, admin_headers, "Kinfolk") == [(["name"], [("client", "Ann Kinfolk"), ("client", "ann kinfolk")])]


def test_two_people_may_share_a_name_but_not_an_email(client, admin_headers):
    for email in ("one@namesake.example", "two@namesake.example"):
        _add(client, admin_headers, "Sam Namesake", "", client_type="residential", email=email)
    assert _dups(client, admin_headers, "Namesake") == []
    _add(client, admin_headers, "S. Namesake", "", client_type="residential", email="ONE@namesake.example")
    assert _dups(client, admin_headers, "Namesake") == [(["email"], [("client", "Sam Namesake"), ("client", "S. Namesake")])]


def test_duplicate_materials_are_shown_to_admins_only(client, admin_headers, tech_headers):
    for name, category in (("Dupcable", "Cables"), ("dupcable ", "cables"), ("Dupcable", "Other")):
        r = client.post("/api/materials", json={"name": name, "category": category, "unit_price": 1}, headers=admin_headers)
        assert r.status_code == 201, r.text
    groups = _dups(client, admin_headers, "upcable")
    assert len(groups) == 1 and len(groups[0][1]) == 2
    assert _dups(client, tech_headers, "upcable") == []


def test_leads_are_left_out_when_the_feature_is_off(client, admin_headers, monkeypatch):
    _lead(client, admin_headers, "Hidden Twin")
    _lead(client, admin_headers, "Hidden Twin")
    assert len(_dups(client, admin_headers, "Hidden Twin")) == 1
    monkeypatch.setattr(config, "FEATURE_LEADS", False)
    assert _dups(client, admin_headers, "Hidden Twin") == []


def test_duplicate_warning_can_be_hidden_by_admins(client, admin_headers, tech_headers):
    def group(headers):
        return next((g for g in client.get("/api/dashboard", headers=headers).json()["duplicates"]
                     if any("Officemate" in r["name"] for r in g["records"])), None)

    _lead(client, admin_headers, "Officemate One", phone="514-555-7010")
    _lead(client, admin_headers, "Officemate Two", phone="514-555-7010")
    url = f"/api/dashboard/duplicates/hidden/{group(admin_headers)['key']}"
    assert client.put(url, headers=tech_headers).status_code == 403
    assert group(tech_headers)["hidden"] is False

    assert client.put(url, headers=admin_headers).status_code == 204
    assert client.put(url, headers=admin_headers).status_code == 204   # twice is fine
    assert group(admin_headers)["hidden"] is True
    assert group(tech_headers) is None
    assert client.delete(url, headers=tech_headers).status_code == 403

    assert client.delete(url, headers=admin_headers).status_code == 204
    assert group(admin_headers)["hidden"] is False

    client.put(url, headers=admin_headers)
    _lead(client, admin_headers, "Officemate Three", phone="514-555-7010")
    assert group(tech_headers)["hidden"] is False   # a third record joined: the warning is back
    assert client.put("/api/dashboard/duplicates/hidden/unknown", headers=admin_headers).status_code == 404
