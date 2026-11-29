"""Add user deletion lifecycle timestamps and account_deletion_audits table.

Revision ID: 016
Revises: 015
Create Date: 2026-11-27 14:15:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "016"
down_revision: str | Sequence[str] | None = "015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("scheduled_purge_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "account_deletion_audits",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "scheduled_purge_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="account_deletion_audits_user_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('pending', 'cancelled', 'finalized')",
            name="ck_account_deletion_audits_status",
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND cancelled_at IS NULL AND finalized_at IS NULL) OR "
            "(status = 'cancelled' AND cancelled_at IS NOT NULL AND finalized_at IS NULL) OR "
            "(status = 'finalized' AND finalized_at IS NOT NULL AND cancelled_at IS NULL)",
            name="ck_account_deletion_audits_lifecycle_timestamps",
        ),
        sa.CheckConstraint(
            "scheduled_purge_at >= requested_at",
            name="ck_account_deletion_audits_schedule_after_request",
        ),
    )

    op.create_index(
        "ix_account_deletion_audits_user_id",
        "account_deletion_audits",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_account_deletion_audits_pending_purge",
        "account_deletion_audits",
        ["scheduled_purge_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "uq_account_deletion_audits_one_pending_per_user",
        "account_deletion_audits",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_account_deletion_audits_one_pending_per_user",
        table_name="account_deletion_audits",
    )
    op.drop_index(
        "ix_account_deletion_audits_pending_purge",
        table_name="account_deletion_audits",
    )
    op.drop_index(
        "ix_account_deletion_audits_user_id",
        table_name="account_deletion_audits",
    )
    op.drop_table("account_deletion_audits")
    op.drop_column("users", "deleted_at")
    op.drop_column("users", "scheduled_purge_at")
    op.drop_column("users", "deletion_requested_at")
