"""Prepare guest checkout columns and unique payment provider indexes.

Revision ID: 018
Revises: 017
Create Date: 2026-11-29 00:48:00.000000

NOTE: Created for controlled review/approval. Not applied automatically to
furever_local_dev, furever_test, or furever_demo.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "018"
down_revision: str | Sequence[str] | None = "017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("orders", "user_id", existing_type=sa.UUID(), nullable=True)
    op.add_column("orders", sa.Column("guest_email", sa.String(length=320), nullable=True))
    op.add_column("orders", sa.Column("guest_phone", sa.String(length=20), nullable=True))
    op.add_column(
        "orders", sa.Column("guest_access_token_hash", sa.String(length=64), nullable=True)
    )
    op.create_index(
        "uq_payments_provider_order_id",
        "payments",
        ["provider", "provider_order_id"],
        unique=True,
        postgresql_where=sa.text("provider_order_id IS NOT NULL"),
    )
    op.create_index(
        "uq_payments_provider_payment_id",
        "payments",
        ["provider", "provider_payment_id"],
        unique=True,
        postgresql_where=sa.text("provider_payment_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_payments_provider_payment_id", table_name="payments")
    op.drop_index("uq_payments_provider_order_id", table_name="payments")
    op.drop_column("orders", "guest_access_token_hash")
    op.drop_column("orders", "guest_phone")
    op.drop_column("orders", "guest_email")
    op.alter_column("orders", "user_id", existing_type=sa.UUID(), nullable=False)
