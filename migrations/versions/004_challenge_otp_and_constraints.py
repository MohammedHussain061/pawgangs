"""challenge otp_hash, state constraints, and consent immutability trigger

Revision ID: 004
Revises: 003
Create Date: 2026-11-16 01:25:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '004'
down_revision: str | Sequence[str] | None = '003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1. Add otp_hash column to email_verification_challenges
    op.add_column(
        "email_verification_challenges",
        sa.Column("otp_hash", sa.String(128), nullable=True),
    )

    # 2. Add check constraint for challenge state timestamps
    op.create_check_constraint(
        "ck_challenge_state_timestamps",
        "email_verification_challenges",
        "(consumer_state = 'active' AND consumed_at IS NULL AND revoked_at IS NULL) OR "
        "(consumer_state = 'consumed' AND consumed_at IS NOT NULL AND revoked_at IS NULL) OR "
        "(consumer_state = 'revoked' AND revoked_at IS NOT NULL AND consumed_at IS NULL)",
    )

    # 3. Create function and trigger to enforce append-only immutability on consent_records
    op.execute("""
    CREATE OR REPLACE FUNCTION prevent_consent_records_mutation()
    RETURNS TRIGGER AS $$
    BEGIN
        RAISE EXCEPTION 'consent_records is an append-only audit log; UPDATE and DELETE are prohibited';
    END;
    $$ LANGUAGE plpgsql;
    """)

    op.execute("""
    CREATE TRIGGER trg_consent_records_immutable
    BEFORE UPDATE OR DELETE ON consent_records
    FOR EACH ROW
    EXECUTE FUNCTION prevent_consent_records_mutation();
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER IF EXISTS trg_consent_records_immutable ON consent_records;")
    op.execute("DROP FUNCTION IF EXISTS prevent_consent_records_mutation();")
    op.drop_constraint(
        "ck_challenge_state_timestamps",
        "email_verification_challenges",
        type_="check",
    )
    op.drop_column("email_verification_challenges", "otp_hash")
