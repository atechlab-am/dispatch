"""Safe handling of user-uploaded files: bounded reads, content sniffing, and sanitized names.

The browser-supplied Content-Type and filename are attacker-controlled, so they are never trusted on
their own: the file's bytes must look like the type it claims (magic numbers / OOXML structure), the
on-disk extension is derived from that verified type (never from the client's filename), and the
display name is stripped to a plain, bounded string.
"""
import io
import re
import zipfile
from pathlib import PurePosixPath

from fastapi import HTTPException, UploadFile

_CHUNK = 64 * 1024
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"   # legacy .doc / .xls / .ppt (compound file)

_WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_POWERPOINT = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

# OOXML files are zips; the member that identifies each flavour
_OOXML_MARKER = {_WORD: "word/document.xml", _EXCEL: "xl/workbook.xml", _POWERPOINT: "ppt/presentation.xml"}
_OLE_TYPES = {"application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint"}

EXTENSION_FOR_MIME = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp",
    "application/pdf": ".pdf", "text/plain": ".txt", "application/zip": ".zip",
    "application/msword": ".doc", _WORD: ".docx",
    "application/vnd.ms-excel": ".xls", _EXCEL: ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt", _POWERPOINT: ".pptx",
}


async def read_limited(file: UploadFile, max_bytes: int, label: str) -> bytes:
    """Read an upload, giving up the moment it passes `max_bytes` instead of buffering all of it first."""
    buf = bytearray()
    while True:
        chunk = await file.read(_CHUNK)
        if not chunk:
            break
        buf += chunk
        if len(buf) > max_bytes:
            raise HTTPException(status_code=413, detail=f"File exceeds {label} limit")
    return bytes(buf)


def _is_zip(data: bytes) -> bool:
    return data[:2] == b"PK" and zipfile.is_zipfile(io.BytesIO(data))


def content_matches(mime: str, data: bytes) -> bool:
    """Do the bytes look like the type the client claimed? (Cheap structural checks, not a scanner.)"""
    if mime == "image/jpeg":
        return data[:3] == b"\xff\xd8\xff"
    if mime == "image/png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    if mime == "image/gif":
        return data[:6] in (b"GIF87a", b"GIF89a")
    if mime == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if mime == "application/pdf":
        return b"%PDF-" in data[:1024]
    if mime in _OLE_TYPES:
        return data[:8] == _OLE
    if mime in _OOXML_MARKER:
        if not _is_zip(data):
            return False
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return _OOXML_MARKER[mime] in z.namelist()
    if mime == "application/zip":
        return _is_zip(data)
    if mime == "text/plain":
        return b"\x00" not in data[:8192]
    return False


def check_upload(mime: str, data: bytes) -> str:
    """Return the extension to store the file under, or raise 415 if the content isn't what it claims."""
    if not content_matches(mime, data):
        raise HTTPException(status_code=415, detail="File content does not match its declared type")
    return EXTENSION_FOR_MIME[mime]


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def safe_display_name(name: str | None, fallback: str) -> str:
    """The client's filename reduced to a plain, bounded display string (no path parts, no control chars)."""
    base = PurePosixPath((name or "").replace("\\", "/")).name
    base = _CONTROL.sub("", base).strip()
    if base in ("", ".", ".."):
        return fallback
    return base[:255]
