"""Recurring schedules: consecutive failure counter and last error.

A schedule that keeps failing is paused after MAX_RECURRING_FAILURES in a row instead of being retried
(and logged) every 5 minutes forever.

Revision ID: 0054
Revises: 0053
"""
from alembic import op
import sqlalchemy as sa

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None

TABLES = ("recurring_tickets", "recurring_invoices")


def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"))
        op.add_column(table, sa.Column("last_error", sa.String(500), nullable=True))


def downgrade():
    for table in reversed(TABLES):
        op.drop_column(table, "last_error")
        op.drop_column(table, "consecutive_failures")
