"""Reset appearance values that would not pass the new validation.

Colours and logo/favicon URLs are now validated on save. Rows written before that may hold
values that are interpolated unescaped into CSS/HTML (e.g. `red; } </style><script>`), so
anything that does not match is put back to its default. Valid values are left alone.

Revision ID: 0051
Revises: 0050
"""
import re

from alembic import op
import sqlalchemy as sa

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_URL = re.compile(r"^https?://[^\s\"'<>`\\]+$", re.I)
_DATA = re.compile(r"^data:image/(?:png|jpe?g|gif|webp|svg\+xml|x-icon|vnd\.microsoft\.icon);base64,[A-Za-z0-9+/=]+$")

_DEFAULTS = {
    "primary_color": "#2563EB", "accent_color": "#F59E0B",
    "text_color": "#0D1B2A", "muted_color": "#5B6D82", "on_color_text": "#FFFFFF",
}
_DOC_DEFAULTS = {"text_color": "#0F172A", "muted_color": "#64748B"}
_TABLES = ["branding", "login_branding", "portal_branding", "document_branding"]


def _image_ok(v):
    if not v:
        return True
    if v.startswith("data:"):
        return len(v) <= 3 * 1024 * 1024 and bool(_DATA.match(v))
    return len(v) <= 2048 and bool(_URL.match(v))


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for table in _TABLES:
        if not insp.has_table(table):
            continue
        cols = {c["name"] for c in insp.get_columns(table)}
        want = [c for c in list(_DEFAULTS) + ["logo_url", "favicon_url"] if c in cols]
        rows = bind.execute(sa.text(f"SELECT id, {', '.join(want)} FROM {table}")).mappings().all()
        for row in rows:
            fixes = {}
            for c in want:
                v = row[c] or ""
                if c in _DEFAULTS:
                    if not _COLOR.match(v):
                        fixes[c] = (_DOC_DEFAULTS if table == "document_branding" else _DEFAULTS).get(c, _DEFAULTS[c])
                elif not _image_ok(v):
                    fixes[c] = ""
            if fixes:
                sets = ", ".join(f"{c} = :{c}" for c in fixes)
                bind.execute(sa.text(f"UPDATE {table} SET {sets} WHERE id = :id"), {**fixes, "id": row["id"]})


def downgrade():
    pass  # the original invalid values are not recoverable, and restoring them would be undesirable
