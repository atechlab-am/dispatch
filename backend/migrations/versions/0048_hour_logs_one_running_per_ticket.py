"""Prevent two concurrent HourLog rows running on the same ticket.

Partial unique index (Postgres only) backstops the check-then-act race in
start_timer: two concurrent requests could otherwise both pass the "no
running timer" check and insert, leaving one orphaned as permanently
'running' since stop_timer only stops the first row found.

Revision ID: 0048
Revises: 0047
Create Date: 2026-08-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.create_index(
            "ux_hour_logs_one_running_per_ticket",
            "hour_logs",
            ["ticket_id"],
            unique=True,
            postgresql_where=sa.text("is_running = true"),
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_index("ux_hour_logs_one_running_per_ticket", table_name="hour_logs")
