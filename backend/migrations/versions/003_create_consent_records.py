"""consent_records table

Revision ID: 003
Revises: 002
Create Date: 2026-11-15 20:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '003'
down_revision: str | Sequence[str] | None = '002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""

    # Create consent_records table (append-only, never UPDATE/DELETE)
    op.create_table(
        "consent_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("purpose", sa.String(100), nullable=False),
        sa.Column("policy_version", sa.String(20), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),  # 'granted', 'withdrawn'
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("metadata", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint (
            ["user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "decision IN ('granted', 'withdrawn')",
            name="ck_consent_decision",
        ),
        sa.CheckConstraint(
            "policy_version IS NOT NULL",
            name="ck_consent_policy_version",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""

    op.drop_table("consent_records")