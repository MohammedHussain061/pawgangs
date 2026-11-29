"""create oauth_identities table and make users.hashed_password nullable

Revision ID: 010
Revises: 009
Create Date: 2026-11-19 14:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "010"
down_revision: str | Sequence[str] | None = "009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Allow nullable hashed_password for OAuth-only users
    op.alter_column(
        "users",
        "hashed_password",
        existing_type=sa.String(length=128),
        nullable=True,
    )

    # 2. Create oauth_identities table
    op.create_table(
        "oauth_identities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=30), nullable=False),
        sa.Column("provider_subject", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column(
            "email_verified",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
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
    )

    # 3. Create index and unique constraints
    op.create_index("ix_oauth_identities_user_id", "oauth_identities", ["user_id"])
    op.create_unique_constraint(
        "uq_oauth_identities_provider_subject",
        "oauth_identities",
        ["provider", "provider_subject"],
    )
    op.create_unique_constraint(
        "uq_oauth_identities_user_provider",
        "oauth_identities",
        ["user_id", "provider"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_oauth_identities_user_provider", "oauth_identities", type_="unique")
    op.drop_constraint("uq_oauth_identities_provider_subject", "oauth_identities", type_="unique")
    op.drop_index("ix_oauth_identities_user_id", table_name="oauth_identities")
    op.drop_table("oauth_identities")

    op.alter_column(
        "users",
        "hashed_password",
        existing_type=sa.String(length=128),
        nullable=False,
    )
