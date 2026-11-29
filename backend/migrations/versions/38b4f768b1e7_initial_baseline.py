"""initial_baseline

Revision ID: 38b4f768b1e7
Revises:
Create Date: 2026-11-15 19:28:42.973497

"""
from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = '38b4f768b1e7'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""


def downgrade() -> None:
    """Downgrade schema."""
