"""Enforce partial unique indexes for active tag assignments and current tag claims.

Revision ID: 017
Revises: 016
Create Date: 2026-11-27 15:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "017"
down_revision: str | Sequence[str] | None = "016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_tag_assignments_one_active_per_tag",
        "tag_assignments",
        ["tag_id"],
        unique=True,
        postgresql_where=sa.text("unassigned_at IS NULL"),
    )
    op.create_index(
        "uq_tag_claims_one_current_per_tag",
        "tag_claims",
        ["tag_id"],
        unique=True,
        postgresql_where=sa.text("claim_status = 'current'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_tag_claims_one_current_per_tag",
        table_name="tag_claims",
    )
    op.drop_index(
        "uq_tag_assignments_one_active_per_tag",
        table_name="tag_assignments",
    )
