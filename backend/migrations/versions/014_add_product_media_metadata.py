"""Add tagline, image_url, gallery_urls, and highlights to products table.

Revision ID: 014
Revises: 013
Create Date: 2026-11-26 22:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "014"
down_revision: str | Sequence[str] | None = "013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("products", sa.Column("tagline", sa.String(255), nullable=True))
    op.add_column("products", sa.Column("image_url", sa.String(500), nullable=True))
    op.add_column(
        "products",
        sa.Column(
            "gallery_urls",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "products",
        sa.Column(
            "highlights",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("products", "highlights")
    op.drop_column("products", "gallery_urls")
    op.drop_column("products", "image_url")
    op.drop_column("products", "tagline")
