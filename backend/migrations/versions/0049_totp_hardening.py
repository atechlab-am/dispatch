"""2FA hardening: replay guard, attempt lockout, room for the encrypted secret.

- users.totp_last_step         last accepted TOTP time step (a code is single-use)
- users.totp_failed_attempts   consecutive wrong 2FA codes
- users.totp_locked_until      2FA step locked until this time after too many wrong codes
- users.totp_secret            String(64) -> String(255): the stored value is now a Fernet token
                               ("enc1:…"). Existing plaintext secrets keep working and are
                               re-encrypted the next time their owner passes a 2FA check.

Revision ID: 0049
Revises: 0048
Create Date: 2026-11-27
"""
from alembic import op
import sqlalchemy as sa

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("totp_last_step", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("totp_failed_attempts", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("totp_locked_until", sa.DateTime(), nullable=True))
        batch.alter_column("totp_secret", existing_type=sa.String(64), type_=sa.String(255), existing_nullable=True)


def downgrade():
    # Encrypted secrets don't fit String(64): drop them (affected users must re-enroll 2FA) rather
    # than fail the type change. Plaintext secrets (<= 64 chars) are left untouched.
    op.execute("UPDATE users SET totp_secret = NULL, totp_enabled = false, backup_codes = NULL "
               "WHERE totp_secret LIKE 'enc1:%'")
    with op.batch_alter_table("users") as batch:
        batch.alter_column("totp_secret", existing_type=sa.String(255), type_=sa.String(64), existing_nullable=True)
        batch.drop_column("totp_locked_until")
        batch.drop_column("totp_failed_attempts")
        batch.drop_column("totp_last_step")
