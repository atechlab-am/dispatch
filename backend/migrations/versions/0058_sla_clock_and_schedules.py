"""SLA clock, first answer, schedule day, inbound message id, portal lockout.

- tickets.first_response_at: when staff first answered; separate warnings for a late answer and a late solution.
- tickets.sla_paused_seconds: how long the clock has stood still, so a new priority keeps earlier pauses.
- tickets.external_message_id: a repeated delivery of the same email no longer creates a second ticket.
- recurring_*.anchor_day: the 31st stays the 31st after a short month.
- client_portal_users: lock an account after repeated wrong passwords, like staff accounts.

Revision ID: 0058
Revises: 0057
"""
from datetime import datetime

from alembic import op
import sqlalchemy as sa

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None

PAUSED = ("Awaiting Client", "On Hold")
FINISHED = ("Resolved", "Closed")

FIRST_RESPONSE = """
UPDATE tickets SET first_response_at = (
    SELECT MIN(x.at) FROM (
        SELECT c.ticket_id AS tid, c.created_at AS at FROM ticket_comments c
         WHERE c.author_id IS NOT NULL AND c.is_internal = false
        UNION ALL
        SELECT a.ticket_id AS tid, a.created_at AS at FROM audit_logs a
         WHERE a.action = 'status_changed' AND a.old_value = 'Open'
    ) x WHERE x.tid = tickets.id)
"""


def _fill_paused_seconds(conn):
    """Add up the finished pauses in each ticket's history."""
    rows = conn.execute(sa.text(
        "SELECT ticket_id, old_value, new_value, created_at FROM audit_logs "
        "WHERE action = 'status_changed' AND ticket_id IS NOT NULL ORDER BY ticket_id, created_at, id")).all()
    since, total = {}, {}
    for tid, old, new, at in rows:
        at = datetime.fromisoformat(at) if isinstance(at, str) else at
        if new in PAUSED:
            since.setdefault(tid, at)
        else:
            start = since.pop(tid, None)
            # Before this version, going from a pause to Resolved did not move the deadlines.
            if start is not None and new not in FINISHED:
                total[tid] = total.get(tid, 0) + int((at - start).total_seconds())
    for tid, seconds in total.items():
        conn.execute(sa.text("UPDATE tickets SET sla_paused_seconds = :s WHERE id = :t"), {"s": seconds, "t": tid})


def upgrade():
    op.add_column("tickets", sa.Column("first_response_at", sa.DateTime(), nullable=True))
    op.add_column("tickets", sa.Column("sla_response_notified_at", sa.DateTime(), nullable=True))
    op.add_column("tickets", sa.Column("sla_paused_seconds", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tickets", sa.Column("external_message_id", sa.String(255), nullable=True))
    op.create_index("ix_tickets_external_message_id", "tickets", ["external_message_id"], unique=True)
    for table in ("recurring_tickets", "recurring_invoices"):
        op.add_column(table, sa.Column("anchor_day", sa.Integer(), nullable=True))
    op.add_column("client_portal_users", sa.Column("login_failed_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("client_portal_users", sa.Column("login_locked_until", sa.DateTime(), nullable=True))

    op.execute(FIRST_RESPONSE)
    # One warning used to cover both deadlines. Don't repeat it, but do warn when the solution gets late later on.
    op.execute("UPDATE tickets SET sla_response_notified_at = sla_breach_notified_at WHERE sla_breach_notified_at IS NOT NULL")
    op.execute("UPDATE tickets SET sla_breach_notified_at = NULL WHERE sla_breach_notified_at < sla_resolution_due")
    # The casts: on a new database 'On Hold' was added earlier in this same transaction, and PostgreSQL
    # refuses to use a new enum value before it is committed.
    # Paused, then resolved, then reopened: these stayed paused for good.
    op.execute("UPDATE tickets SET sla_paused_at = NULL WHERE CAST(status AS VARCHAR(30)) NOT IN ('Awaiting Client', 'On Hold')")
    # Created as waiting: the clock was never stopped.
    op.execute("UPDATE tickets SET sla_paused_at = created_at WHERE CAST(status AS VARCHAR(30)) IN ('Awaiting Client', 'On Hold') AND sla_paused_at IS NULL")
    _fill_paused_seconds(op.get_bind())


def downgrade():
    op.drop_column("client_portal_users", "login_locked_until")
    op.drop_column("client_portal_users", "login_failed_attempts")
    for table in ("recurring_invoices", "recurring_tickets"):
        op.drop_column(table, "anchor_day")
    op.drop_index("ix_tickets_external_message_id", table_name="tickets")
    for column in ("external_message_id", "sla_paused_seconds", "sla_response_notified_at", "first_response_at"):
        op.drop_column("tickets", column)
