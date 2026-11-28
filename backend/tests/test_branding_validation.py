"""Appearance fields are validated on write: colours are hex, logos are http(s) or an embedded image,
custom templates carry no active content."""
import pytest

ENDPOINTS = ["/api/branding", "/api/login-branding", "/api/portal-branding", "/api/document-branding"]
PNG = "data:image/png;base64,iVBORw0KGgo="


@pytest.mark.parametrize("url", ENDPOINTS)
@pytest.mark.parametrize("bad", ["red", "#12", "#12345", "#zzzzzz", "#fff; } </style><script>alert(1)</script>", "url(x)", ""])
def test_bad_colours_rejected(client, admin_headers, url, bad):
    r = client.put(url, json={"primary_color": bad}, headers=admin_headers)
    assert r.status_code == 422


@pytest.mark.parametrize("url", ENDPOINTS)
@pytest.mark.parametrize("good", ["#fff", "#2563EB", "#2563ebcc"])
def test_good_colours_accepted(client, admin_headers, url, good):
    assert client.put(url, json={"primary_color": good}, headers=admin_headers).status_code == 200


@pytest.mark.parametrize("url", ENDPOINTS)
@pytest.mark.parametrize("bad", [
    "javascript:alert(1)", "data:text/html;base64,PHNjcmlwdD4=", 'https://x.com/a.png" onerror="alert(1)',
    "ftp://x.com/a.png", "//x.com/a.png", "https://x.com/a b.png", "data:image/png;base64,###",
])
def test_bad_logo_urls_rejected(client, admin_headers, url, bad):
    assert client.put(url, json={"logo_url": bad}, headers=admin_headers).status_code == 422


@pytest.mark.parametrize("url", ENDPOINTS)
@pytest.mark.parametrize("good", ["", "https://example.com/logo.png", "http://example.com/l.svg?x=1", PNG])
def test_good_logo_urls_accepted(client, admin_headers, url, good):
    assert client.put(url, json={"logo_url": good}, headers=admin_headers).status_code == 200


def test_favicon_validated(client, admin_headers):
    assert client.put("/api/branding", json={"favicon_url": "javascript:x"}, headers=admin_headers).status_code == 422


def test_setup_branding_validated():
    from app.routers.setup import SetupBrandingIn
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        SetupBrandingIn(primary_color="red")
    with pytest.raises(ValidationError):
        SetupBrandingIn(logo_url="javascript:1")


@pytest.mark.parametrize("tpl", [
    "<html><script>alert(1)</script></html>",
    "<p onclick='x()'>hi</p>",
    "<a href='javascript:alert(1)'>x</a>",
    "<iframe src='https://evil'></iframe>",
    "<style>@import url(https://evil/x.css);</style>",
    "<form action='https://evil'></form>",
    "<meta http-equiv='refresh' content='0;url=https://evil'>",
])
def test_templates_with_active_content_rejected(client, admin_headers, tpl):
    r = client.put("/api/document-branding", json={
        "use_custom_invoice_template": True, "custom_invoice_template": tpl}, headers=admin_headers)
    assert r.status_code == 422
    assert "Invoice template error" in r.json()["detail"]
    assert client.post("/api/document-branding/preview/invoice", json={"template": tpl}, headers=admin_headers).status_code == 422


def test_clean_template_still_accepted(client, admin_headers):
    tpl = "<html><body style='color:{{text_color}}'><h1>Invoice {{invoice_id}}</h1><p class='x'>ok</p></body></html>"
    r = client.put("/api/document-branding", json={
        "use_custom_invoice_template": True, "custom_invoice_template": tpl}, headers=admin_headers)
    assert r.status_code == 200
    client.put("/api/document-branding", json={}, headers=admin_headers)


def test_legacy_invalid_row_still_readable(client, admin_headers):
    from app import database
    from app.models.models import Branding
    db = database.SessionLocal()
    try:
        b = db.query(Branding).filter(Branding.id == 1).first()
        b.primary_color = "red"
        db.commit()
    finally:
        db.close()
    assert client.get("/api/branding", headers=admin_headers).status_code == 200
    client.put("/api/branding", json={}, headers=admin_headers)
