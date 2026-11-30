"""Indexes on the foreign keys and filter columns the app queries by.

Postgres does not index foreign keys automatically, so every "tickets for client X",
"lines for invoice Y" or "comments on ticket Z" lookup was a sequential scan, as was the
cascade when a parent row is deleted. Index names match what SQLAlchemy generates for
`index=True` (ix_<table>_<column>), so a fresh `create_all` database and a migrated one agree.
Existing indexes are skipped.

Revision ID: 0052
Revises: 0051
"""
from alembic import op
import sqlalchemy as sa

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None

INDEXES = [
    ("refresh_tokens", "user_id"),
    ("tickets", "client_id"),
    ("tickets", "assigned_to"),
    ("tickets", "status"),
    ("tickets", "created_at"),
    ("tickets", "billing_status"),
    ("quotes", "client_id"),
    ("quotes", "ticket_id"),
    ("quotes", "project_id"),
    ("quotes", "status"),
    ("quote_lines", "quote_id"),
    ("invoices", "client_id"),
    ("invoices", "ticket_id"),
    ("invoices", "status"),
    ("invoices", "created_at"),
    ("invoice_lines", "invoice_id"),
    ("service_lines", "ticket_id"),
    ("hour_logs", "ticket_id"),
    ("ticket_materials", "ticket_id"),
    ("ticket_comments", "ticket_id"),
    ("notifications", "ticket_id"),
    ("ticket_attachments", "ticket_id"),
    ("recurring_tickets", "client_id"),
    ("recurring_tickets", "assigned_to"),
    ("recurring_invoices", "client_id"),
    ("recurring_invoice_lines", "recurring_invoice_id"),
    ("invoice_payments", "invoice_id"),
    ("ticket_documents", "ticket_id"),
    ("form_instances", "ticket_id"),
    ("client_portal_users", "client_id"),
    ("portal_refresh_tokens", "portal_user_id"),
    ("leads", "owner_id"),
]


# Created by earlier migrations (0008, 0026, 0028), which drop them in their own downgrades; this
# migration's downgrade must leave them alone.
OWNED_ELSEWHERE = {
    ("quotes", "client_id"), ("quote_lines", "quote_id"),
    ("recurring_invoice_lines", "recurring_invoice_id"), ("invoice_payments", "invoice_id"),
}


def _existing(insp, table):
    return {i["name"] for i in insp.get_indexes(table)}


def upgrade():
    insp = sa.inspect(op.get_bind())
    for table, column in INDEXES:
        if not insp.has_table(table):
            continue
        name = f"ix_{table}_{column}"
        if name not in _existing(insp, table):
            op.create_index(name, table, [column])


def downgrade():
    insp = sa.inspect(op.get_bind())
    for table, column in INDEXES:
        if (table, column) in OWNED_ELSEWHERE:
            continue
        name = f"ix_{table}_{column}"
        if insp.has_table(table) and name in _existing(insp, table):
            op.drop_index(name, table_name=table)
