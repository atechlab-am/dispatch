"""Remember when a ticket was resolved.

The SLA and technician reports used `updated_at`, which moves again when the ticket is invoiced or
paid, so work finished on time counted as late, and in the wrong month.

Existing tickets: the first change to Resolved/Closed after the last time the ticket was open, from
the audit trail; `updated_at` (what the reports used so far) when the trail doesn't say.

Revision ID: 0057
Revises: 0056
"""
from alembic import op
import sqlalchemy as sa

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None

BACKFILL = """
UPDATE tickets SET resolved_at = COALESCE(
    (SELECT MIN(a.created_at) FROM audit_logs a
     WHERE a.ticket_id = tickets.id AND a.action = 'status_changed' AND a.new_value IN ('Resolved', 'Closed')
       AND a.created_at > COALESCE(
           (SELECT MAX(b.created_at) FROM audit_logs b
            WHERE b.ticket_id = tickets.id AND b.action = 'status_changed'
              AND b.new_value NOT IN ('Resolved', 'Closed')),
           tickets.created_at)),
    updated_at)
WHERE status IN ('Resolved', 'Closed')
"""


def upgrade():
    op.add_column("tickets", sa.Column("resolved_at", sa.DateTime(), nullable=True))
    op.create_index("ix_tickets_resolved_at", "tickets", ["resolved_at"])
    op.execute(BACKFILL)


def downgrade():
    op.drop_index("ix_tickets_resolved_at", table_name="tickets")
    op.drop_column("tickets", "resolved_at")
