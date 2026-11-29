"""drop stale sid unique constraint from refresh_sessions

Revision ID: 005
Revises: 004
Create Date: 2026-11-16 02:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '005'
down_revision: str | Sequence[str] | None = '004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema.

    Safely drop the stale table-wide UNIQUE constraint on refresh_sessions.sid if it exists.
    During refresh token rotation, replacement tokens in the same family share the same
    stable device session ID (`sid`), so `sid` must be indexed but NOT globally unique.
    """
    op.execute("ALTER TABLE refresh_sessions DROP CONSTRAINT IF EXISTS refresh_sessions_sid_key;")


def downgrade() -> None:
    """Downgrade schema.

    NOTE on downgrade limitation:
    Re-adding a table-wide UNIQUE constraint on refresh_sessions(sid) is intentionally
    omitted here. Once refresh-token rotation occurs during normal operation, multiple
    session records (the consumed original and active replacement sessions) legitimately
    share the same stable device session ID (`sid`). Attempting to recreate the UNIQUE
    constraint on a database with rotated sessions would fail with a unique violation.
    """
