"""Per-(type, year) counters for race-free document IDs (TKT / INV / QUO / PRJ).

Counters are created lazily by app/ids.py the first time a type/year is used, seeded from the highest
ID already in the table, so this migration only creates the (empty) table and needs no data copy.

Revision ID: 0050
Revises: 0049
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "id_counters",
        sa.Column("key", sa.String(32), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_table("id_counters")
