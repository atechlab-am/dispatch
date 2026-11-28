"""Validation for the free-text appearance fields (colours, logo/favicon URLs, custom
document templates).

These values are interpolated into HTML and CSS served to staff and portal users — in
`<img src>`, inline `style`, `<style>` blocks and emails — so they are checked on the
way in rather than trusted at render time.
"""
import re
from typing import Annotated

from pydantic import AfterValidator

_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_HTTP_URL_RE = re.compile(r"^https?://[^\s\"'<>`\\]+$", re.I)
_DATA_IMAGE_RE = re.compile(r"^data:image/(?:png|jpe?g|gif|webp|svg\+xml|x-icon|vnd\.microsoft\.icon);base64,[A-Za-z0-9+/=]+$")

MAX_URL_LEN = 2048
MAX_DATA_URL_LEN = 3 * 1024 * 1024   # a few-hundred-KB logo, base64-encoded, with headroom


def _color(v: str) -> str:
    if not _COLOR_RE.match(v or ""):
        raise ValueError("Colour must be a hex value such as #2563EB")
    return v


def _image_url(v: str) -> str:
    if not v:
        return ""
    if v.startswith("data:"):
        if len(v) > MAX_DATA_URL_LEN or not _DATA_IMAGE_RE.match(v):
            raise ValueError("Embedded image must be a base64 PNG, JPEG, GIF, WebP, SVG or ICO under 2 MB")
        return v
    if len(v) > MAX_URL_LEN or not _HTTP_URL_RE.match(v):
        raise ValueError("Image must be an http(s) URL or an uploaded image")
    return v


HexColor = Annotated[str, AfterValidator(_color)]
ImageUrl = Annotated[str, AfterValidator(_image_url)]


# ── custom invoice / quote templates ────────────────────────────────────────────
# Admin-authored HTML. The app also blocks scripts when it displays it, but a template
# should never carry active content in the first place, so reject it with a clear message.
_FORBIDDEN_TEMPLATE_PATTERNS = [
    (re.compile(r"<\s*script\b", re.I), "<script> is not allowed"),
    (re.compile(r"<\s*(iframe|frame|frameset|object|embed|applet|form|base|link|meta|svg|math)\b", re.I),
     "this tag is not allowed"),
    (re.compile(r"\son[a-z]+\s*=", re.I), "inline event handlers (onclick=…) are not allowed"),
    (re.compile(r"(?:javascript|vbscript)\s*:", re.I), "javascript: URLs are not allowed"),
    (re.compile(r"data\s*:\s*text/html", re.I), "data:text/html URLs are not allowed"),
    (re.compile(r"@import\b", re.I), "@import is not allowed; templates must be self-contained"),
    (re.compile(r"expression\s*\(|behavior\s*:|-moz-binding", re.I), "legacy scriptable CSS is not allowed"),
]


def check_template_html(template: str) -> None:
    """Raise ValueError naming the first problem found, or return None when clean."""
    for pattern, message in _FORBIDDEN_TEMPLATE_PATTERNS:
        m = pattern.search(template or "")
        if m:
            raise ValueError(f"{message} (found: {m.group(0).strip()[:40]!r})")
