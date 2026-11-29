"""add scan location generalization and notification tables

Revision ID: 009
Revises: 008
Create Date: 2026-11-18 16:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "009"
down_revision: str | Sequence[str] | None = "008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add generalized geospatial coordinates to scan_events
    op.add_column("scan_events", sa.Column("generalized_latitude", sa.Float(), nullable=True))
    op.add_column("scan_events", sa.Column("generalized_longitude", sa.Float(), nullable=True))
    op.add_column("scan_events", sa.Column("uncertainty_radius_meters", sa.Integer(), nullable=True))

    # 2. Create in-dashboard notifications table
    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pet_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("pets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tag_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tags.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "scan_event_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scan_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("message", sa.String(512), nullable=False),
        sa.Column("coarse_location", sa.String(255), nullable=True),
        sa.Column("location_shared", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_read", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_notifications_owner_read_created",
        "notifications",
        ["owner_id", "is_read", "created_at"],
    )
    op.create_index("ix_notifications_owner_id", "notifications", ["owner_id"])
    op.create_index("ix_notifications_pet_id", "notifications", ["pet_id"])
    op.create_index("ix_notifications_tag_id", "notifications", ["tag_id"])

    # 3. Create transactional notification outbox table
    op.create_table(
        "notification_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "scan_event_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("scan_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tag_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tags.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("notification_type", sa.String(50), server_default="scan_alert_email", nullable=False),
        sa.Column("recipient", sa.String(255), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="5", nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_error", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_notification_outbox_status_next",
        "notification_outbox",
        ["status", "next_attempt_at"],
    )
    op.create_index(
        "ix_notification_outbox_tag_created",
        "notification_outbox",
        ["tag_id", "created_at"],
    )
    op.create_index("ix_notification_outbox_tag_id", "notification_outbox", ["tag_id"])
    op.create_index("ix_notification_outbox_owner_id", "notification_outbox", ["owner_id"])


def downgrade() -> None:
    op.drop_table("notification_outbox")
    op.drop_table("notifications")
    op.drop_column("scan_events", "uncertainty_radius_meters")
    op.drop_column("scan_events", "generalized_longitude")
    op.drop_column("scan_events", "generalized_latitude")
