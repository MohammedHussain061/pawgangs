"""add owner phone verification and recovery contacts

Revision ID: 008
Revises: 007
Create Date: 2026-11-18 15:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "008"
down_revision: str | Sequence[str] | None = "007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add recovery contact columns to users table
    op.add_column("users", sa.Column("phone_number", sa.String(32), nullable=True))
    op.add_column(
        "users",
        sa.Column("phone_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "is_whatsapp_enabled",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "public_disclosure_acknowledged_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # 2. Create phone_verification_challenges table
    op.create_table(
        "phone_verification_challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("phone_number", sa.String(32), nullable=False),
        sa.Column(
            "is_whatsapp_enabled",
            sa.Boolean(),
            server_default="true",
            nullable=False,
        ),
        sa.Column("otp_hash", sa.String(128), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="5", nullable=False),
        sa.Column(
            "consumer_state",
            sa.String(20),
            server_default="active",
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_sent_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "consumer_state IN ('active', 'consumed', 'revoked', 'expired')",
            name="ck_phone_challenge_state",
        ),
    )
    op.create_index(
        "ix_phone_challenges_user_state",
        "phone_verification_challenges",
        ["user_id", "consumer_state"],
    )
    op.create_index(
        "ix_phone_verification_challenges_user_id",
        "phone_verification_challenges",
        ["user_id"],
    )
    op.create_index(
        "ix_phone_challenges_phone_created",
        "phone_verification_challenges",
        ["phone_number", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("phone_verification_challenges")
    op.drop_column("users", "public_disclosure_acknowledged_at")
    op.drop_column("users", "is_whatsapp_enabled")
    op.drop_column("users", "phone_verified_at")
    op.drop_column("users", "phone_number")
