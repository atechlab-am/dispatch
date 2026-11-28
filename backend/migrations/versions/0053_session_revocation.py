"""Access-token revocation cut-off and per-account login lockout.

users / client_portal_users get `sessions_revoked_ms`: access tokens issued before it are refused
(set on password change/reset and deactivation). users also get the failed-login counter and lock
time used by the per-account lockout.

Revision ID: 0053
Revises: 0052
"""
from alembic import op
import sqlalchemy as sa

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("users", "client_portal_users"):
        op.add_column(table, sa.Column("sessions_revoked_ms", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("login_failed_attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("login_locked_until", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("users", "login_locked_until")
    op.drop_column("users", "login_failed_attempts")
    for table in ("client_portal_users", "users"):
        op.drop_column(table, "sessions_revoked_ms")
