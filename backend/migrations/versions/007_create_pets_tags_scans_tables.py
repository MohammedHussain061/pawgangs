"""create pets, tags, assignments, and scan_events tables

Revision ID: 007
Revises: 006
Create Date: 2026-11-18 14:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "007"
down_revision: str | Sequence[str] | None = "006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. pets
    op.create_table(
        "pets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("species", sa.String(50), nullable=False),
        sa.Column("breed", sa.String(100), nullable=True),
        sa.Column("age_display", sa.String(50), nullable=True),
        sa.Column("gender", sa.String(20), nullable=True),
        sa.Column("coat_colour", sa.String(50), nullable=True),
        sa.Column("medical_information", sa.Text(), nullable=True),
        sa.Column("care_instructions", sa.Text(), nullable=True),
        sa.Column("temperament", sa.String(255), nullable=True),
        sa.Column("feeding_warnings", sa.Text(), nullable=True),
        sa.Column("collar_colour", sa.String(50), nullable=True),
        sa.Column("distinguishing_features", sa.Text(), nullable=True),
        sa.Column("responds_to_names", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="normal", nullable=False),
        sa.Column("lost_message", sa.Text(), nullable=True),
        sa.Column("photo_url", sa.String(500), nullable=True),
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
    op.create_index("ix_pets_owner_status", "pets", ["owner_id", "status"])
    op.create_index("ix_pets_owner_id", "pets", ["owner_id"])

    # 2. pet_field_visibility
    op.create_table(
        "pet_field_visibility",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "pet_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("pets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("field_key", sa.String(50), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False, default=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("pet_id", "field_key", name="uq_pet_field_visibility_pet_field"),
    )
    op.create_index("ix_pet_field_visibility_pet_id", "pet_field_visibility", ["pet_id"])

    # 3. tags
    op.create_table(
        "tags",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("serial_lookup_hmac", sa.String(64), nullable=False),
        sa.Column("display_serial", sa.String(16), nullable=False),
        sa.Column("hmac_key_version", sa.String(10), server_default="v1", nullable=False),
        sa.Column("activation_pin_hash", sa.String(128), nullable=True),
        sa.Column("state", sa.String(20), server_default="in_stock", nullable=False),
        sa.Column("failed_pin_attempts", sa.Integer(), nullable=False, default=0),
        sa.Column("pin_locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pin_consumed_at", sa.DateTime(timezone=True), nullable=True),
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
    op.create_index("ix_tags_serial_lookup_hmac", "tags", ["serial_lookup_hmac"], unique=True)
    op.create_index("ix_tags_display_serial", "tags", ["display_serial"], unique=True)

    # 4. tag_claims
    op.create_table(
        "tag_claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tag_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tags.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "claimed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claim_status", sa.String(20), server_default="current", nullable=False),
    )
    op.create_index("ix_tag_claims_owner_status", "tag_claims", ["owner_user_id", "claim_status"])
    op.create_index("ix_tag_claims_owner_user_id", "tag_claims", ["owner_user_id"])
    op.create_index("ix_tag_claims_tag_id", "tag_claims", ["tag_id"])

    # 5. tag_assignments
    op.create_table(
        "tag_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tag_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tags.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pet_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("pets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("unassigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "assigned_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
    )
    op.create_index("ix_tag_assignments_active", "tag_assignments", ["tag_id", "unassigned_at"])
    op.create_index("ix_tag_assignments_pet_id", "tag_assignments", ["pet_id"])
    op.create_index("ix_tag_assignments_tag_id", "tag_assignments", ["tag_id"])

    # 6. scan_events
    op.create_table(
        "scan_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tag_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tags.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pet_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("pets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("location_provenance", sa.String(20), server_default="none", nullable=False),
        sa.Column("coarse_area", sa.String(255), nullable=True),
        sa.Column(
            "location_consent_status",
            sa.String(20),
            server_default="not_requested",
            nullable=False,
        ),
        sa.Column("disclosure_version", sa.String(20), server_default="v1.0", nullable=False),
        sa.Column("location_consent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_hash", sa.String(64), nullable=True),
        sa.Column("user_agent_hash", sa.String(64), nullable=True),
        sa.Column("idempotency_key", sa.String(64), nullable=True, unique=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_scan_events_pet_created", "scan_events", ["pet_id", "created_at"])
    op.create_index("ix_scan_events_pet_id", "scan_events", ["pet_id"])
    op.create_index("ix_scan_events_tag_id", "scan_events", ["tag_id"])


def downgrade() -> None:
    op.drop_table("scan_events")
    op.drop_table("tag_assignments")
    op.drop_table("tag_claims")
    op.drop_table("tags")
    op.drop_table("pet_field_visibility")
    op.drop_table("pets")
