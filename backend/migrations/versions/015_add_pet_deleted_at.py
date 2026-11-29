"""Add deleted_at soft-delete column to pets table.

Revision ID: 015
Revises: 014
Create Date: 2026-11-26 23:22:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "015"
down_revision: str | Sequence[str] | None = "014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pets",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_pets_owner_deleted", "pets", ["owner_id", "deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_pets_owner_deleted", table_name="pets")
    op.drop_column("pets", "deleted_at")
