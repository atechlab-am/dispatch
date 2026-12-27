"""Store tax rates with 5 decimals, so Quebec's 14.975% fits.

NUMERIC(5,4) rounded 0.14975 to 0.1498. Amounts were computed from the unrounded rate when a
document was saved, but the stored rate was wrong: it was printed as 14.98%, and used whenever
totals were computed again (billing another ticket on an invoice, recurring invoices).

Rows holding 0.1498 are set to 0.14975: no tax preset ever offered 14.98%. Amounts are left alone,
because documents may already have been sent or paid.

Revision ID: 0056
Revises: 0055
"""
from alembic import op
import sqlalchemy as sa

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None

TABLES = ("quotes", "invoices", "recurring_invoices")


def upgrade():
    for table in TABLES:
        op.alter_column(table, "tax_rate", type_=sa.Numeric(6, 5), existing_type=sa.Numeric(5, 4),
                        existing_nullable=False)
        op.execute(f"UPDATE {table} SET tax_rate = 0.14975 WHERE tax_rate = 0.1498")


def downgrade():
    for table in TABLES:
        op.alter_column(table, "tax_rate", type_=sa.Numeric(5, 4), existing_type=sa.Numeric(6, 5),
                        existing_nullable=False)
