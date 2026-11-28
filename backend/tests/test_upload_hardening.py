"""Uploads: content must match the declared type, the stored extension comes from that verified type,
names are sanitised, size limits bite early, and files don't outlive their ticket."""
import io
import os
import zipfile
from pathlib import Path

import pytest

from app import config, uploads

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
GIF = b"GIF89a" + b"\x00" * 32
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 16
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64


def _zip(*members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in members:
            z.writestr(name, "<x/>")
    return buf.getvalue()


DOCX = _zip("[Content_Types].xml", "word/document.xml")
XLSX = _zip("[Content_Types].xml", "xl/workbook.xml")
PPTX = _zip("[Content_Types].xml", "ppt/presentation.xml")
PLAIN_ZIP = _zip("hello.txt")

WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
POWERPOINT = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


# ─── Content sniffing ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("mime,data", [
    ("image/png", PNG), ("image/jpeg", JPEG), ("image/gif", GIF), ("image/webp", WEBP),
    ("application/pdf", PDF), ("text/plain", b"just some notes\n"),
    ("application/msword", OLE), ("application/vnd.ms-excel", OLE), ("application/vnd.ms-powerpoint", OLE),
    (WORD, DOCX), (EXCEL, XLSX), (POWERPOINT, PPTX), ("application/zip", PLAIN_ZIP),
])
def test_genuine_files_are_accepted(mime, data):
    assert uploads.check_upload(mime, data) == uploads.EXTENSION_FOR_MIME[mime]


@pytest.mark.parametrize("mime,data", [
    ("image/png", JPEG), ("image/jpeg", PNG), ("image/gif", b"<html><script>alert(1)</script></html>"),
    ("image/png", b"<svg onload=alert(1)></svg>"), ("application/pdf", b"MZ\x90\x00 an executable"),
    ("application/pdf", b"%PDF-"[::-1] + b"x" * 10), ("text/plain", b"binary\x00data"),
    ("application/msword", PDF), (WORD, XLSX), (EXCEL, DOCX), (WORD, b"PK\x03\x04 not really a zip"),
    ("application/zip", PNG), ("application/octet-stream", b"anything"), ("image/webp", b"RIFF0000WAVEfmt "),
])
def test_content_that_does_not_match_the_declared_type_is_rejected(mime, data):
    assert uploads.content_matches(mime, data) is False


def test_check_upload_raises_415_on_mismatch():
    with pytest.raises(Exception) as e:
        uploads.check_upload("image/png", b"<html>")
    assert getattr(e.value, "status_code", None) == 415


# ─── Display names ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ("report.pdf", "report.pdf"),
    ("../../etc/passwd", "passwd"),
    ("C:\\Users\\bob\\evil.exe", "evil.exe"),
    ("a/b/c.txt", "c.txt"),
    ("nul\x00byte.txt", "nulbyte.txt"),
    ("line\nbreak\r.txt", "linebreak.txt"),
    ("   spaced.txt  ", "spaced.txt"),
    ("", "FALLBACK"), (None, "FALLBACK"), ("..", "FALLBACK"), ("///", "FALLBACK"),
])
def test_safe_display_name(raw, expected):
    assert uploads.safe_display_name(raw, "FALLBACK") == expected


def test_display_names_are_length_bounded():
    assert len(uploads.safe_display_name("x" * 1000 + ".pdf", "f")) == 255


# ─── Through the API ──────────────────────────────────────────────────────────

@pytest.fixture()
def ticket_id(client, admin_headers):
    r = client.post("/api/tickets", headers=admin_headers, json={
        "title": "upload hardening", "description": "", "priority": "Low",
        "ticket_type": "Incident", "status": "Open", "client_type": "business"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _attach(client, headers, tid, data, filename, mime):
    return client.post(f"/api/tickets/{tid}/attachments", headers=headers,
                       files={"file": (filename, io.BytesIO(data), mime)})


def test_attachment_with_spoofed_content_type_is_rejected(client, admin_headers, ticket_id):
    r = _attach(client, admin_headers, ticket_id, b"<html><script>alert(1)</script></html>", "cat.png", "image/png")
    assert r.status_code == 415
    assert "match" in r.json()["detail"]


def test_attachment_extension_comes_from_the_verified_type_not_the_filename(client, admin_headers, ticket_id):
    r = _attach(client, admin_headers, ticket_id, PNG, "evil.html", "image/png")
    assert r.status_code == 201, r.text
    assert r.json()["filename"].endswith(".png")           # on-disk name never keeps ".html"
    assert r.json()["original_name"] == "evil.html"        # what the user sees is still their name
    assert not any(c in r.json()["filename"] for c in "/\\")


def test_attachment_display_name_is_sanitised(client, admin_headers, ticket_id):
    r = _attach(client, admin_headers, ticket_id, PDF, "../../etc/passwd.pdf", "application/pdf")
    assert r.status_code == 201
    assert r.json()["original_name"] == "passwd.pdf"


def test_oversize_upload_is_cut_off_with_413(client, admin_headers, ticket_id, monkeypatch):
    from app.routers import attachments
    monkeypatch.setattr(attachments, "MAX_SIZE", 1024)
    r = _attach(client, admin_headers, ticket_id, b"a" * 4096, "big.txt", "text/plain")
    assert r.status_code == 413
    assert "limit" in r.json()["detail"]


def test_download_is_served_with_nosniff_as_an_attachment(client, admin_headers, ticket_id):
    att = _attach(client, admin_headers, ticket_id, PNG, "pic.png", "image/png").json()
    r = client.get(f"/api/attachments/{att['id']}/download", headers=admin_headers)
    assert r.status_code == 200
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"].startswith("attachment")


def test_failed_insert_does_not_leave_an_orphan_file(client, admin_headers, ticket_id, monkeypatch):
    from sqlalchemy.orm import Session
    from app.routers import attachments
    seen = []
    real_commit = Session.commit

    def failing_commit(self):
        if any(type(o).__name__ == "TicketAttachment" for o in self.new):
            seen.append(1)
            raise RuntimeError("db down")
        return real_commit(self)

    monkeypatch.setattr(Session, "commit", failing_commit)
    before = set((Path(attachments.UPLOAD_DIR) / ticket_id).glob("*")) if (Path(attachments.UPLOAD_DIR) / ticket_id).exists() else set()
    with pytest.raises(RuntimeError):
        _attach(client, admin_headers, ticket_id, PNG, "x.png", "image/png")
    monkeypatch.undo()
    after = set((Path(attachments.UPLOAD_DIR) / ticket_id).glob("*")) if (Path(attachments.UPLOAD_DIR) / ticket_id).exists() else set()
    assert seen and after == before


def test_deleting_a_ticket_removes_its_uploaded_files(client, admin_headers, ticket_id):
    from app.routers import attachments
    assert _attach(client, admin_headers, ticket_id, PNG, "a.png", "image/png").status_code == 201
    assert _attach(client, admin_headers, ticket_id, PDF, "b.pdf", "application/pdf").status_code == 201
    folder = Path(attachments.UPLOAD_DIR) / ticket_id
    assert folder.exists() and len(list(folder.iterdir())) == 2

    assert client.delete(f"/api/tickets/{ticket_id}", headers=admin_headers).status_code == 204
    assert not folder.exists()


# ─── Library documents ────────────────────────────────────────────────────────

def _doc(client, headers, data, filename, mime, name="Hardening Doc"):
    return client.post("/api/documents", headers=headers,
                       params={"name": name, "category": "on_demand_support"},
                       files={"file": (filename, io.BytesIO(data), mime)})


def test_document_content_must_match_its_declared_type(client, admin_headers):
    assert _doc(client, admin_headers, b"<html>x</html>", "x.pdf", "application/pdf").status_code == 415
    assert _doc(client, admin_headers, DOCX, "x.docx", WORD).status_code == 201
    assert _doc(client, admin_headers, XLSX, "x.docx", WORD).status_code == 415   # an xlsx dressed as a docx


def test_document_stored_name_uses_the_verified_extension(client, admin_headers):
    r = _doc(client, admin_headers, PNG, "logo.svg", "image/png", name="Extension Test")
    assert r.status_code == 201, r.text
    assert r.json()["original_name"] == "logo.svg"
    stored = sorted((Path(config.UPLOAD_DIR) / "documents").glob("*.png"))
    assert stored and not list((Path(config.UPLOAD_DIR) / "documents").glob("*.svg"))


def test_document_oversize_is_cut_off(client, admin_headers, monkeypatch):
    from app.routers import documents
    monkeypatch.setattr(documents, "MAX_SIZE", 1024)
    assert _doc(client, admin_headers, b"a" * 4096, "big.txt", "text/plain").status_code == 413
