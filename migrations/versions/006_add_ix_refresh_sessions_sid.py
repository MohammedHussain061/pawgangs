"""add ix_refresh_sessions_sid index

Revision ID: 006
Revises: 005
Create Date: 2026-11-16 02:30:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '006'
down_revision: str | Sequence[str] | None = '005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Safely ensure ix_refresh_sessions_sid index exists on refresh_sessions(sid).

    Uses CREATE INDEX IF NOT EXISTS to guarantee idempotent application across environments
    where historical migrations may or may not have created the non-unique index.
    """
    op.execute("CREATE INDEX IF NOT EXISTS ix_refresh_sessions_sid ON refresh_sessions (sid);")


def downgrade() -> None:
    """Drop ix_refresh_sessions_sid index."""
    op.execute("DROP INDEX IF EXISTS ix_refresh_sessions_sid;")
