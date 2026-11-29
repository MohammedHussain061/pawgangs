"""create password_reset_challenges table

Revision ID: 011
Revises: 010
Create Date: 2026-11-19 19:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "011"
down_revision: str | Sequence[str] | None = "010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "password_reset_challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "consumer_state",
            sa.String(length=20),
            server_default=sa.text("'active'"),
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
        sa.CheckConstraint(
            "consumer_state IN ('active', 'consumed', 'revoked', 'expired')",
            name="ck_password_reset_challenge_state",
        ),
    )

    op.create_index(
        "ix_password_reset_user_state",
        "password_reset_challenges",
        ["user_id", "consumer_state"],
    )
    op.create_unique_constraint(
        "uq_password_reset_token_hash",
        "password_reset_challenges",
        ["token_hash"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_password_reset_token_hash",
        "password_reset_challenges",
        type_="unique",
    )
    op.drop_index(
        "ix_password_reset_user_state",
        table_name="password_reset_challenges",
    )
    op.drop_table("password_reset_challenges")
