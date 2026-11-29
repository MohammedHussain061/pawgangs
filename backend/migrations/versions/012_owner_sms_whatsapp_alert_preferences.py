"""Add explicit owner SMS and WhatsApp notification preferences and outbox provider tracking.

Revision ID: 012
Revises: 011
Create Date: 2026-11-19 22:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "012"
down_revision: str | Sequence[str] | None = "011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Add explicit notification consent flags and timestamps to users
    op.add_column(
        "users",
        sa.Column(
            "sms_alerts_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "sms_alerts_enabled_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "whatsapp_alerts_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "whatsapp_alerts_enabled_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # 2. Add provider message ID and delivery timestamp to notification_outbox
    op.add_column(
        "notification_outbox",
        sa.Column(
            "provider_message_id",
            sa.String(length=64),
            nullable=True,
        ),
    )
    op.add_column(
        "notification_outbox",
        sa.Column(
            "delivered_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_notification_outbox_provider_msg_id",
        "notification_outbox",
        ["provider_message_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_outbox_provider_msg_id",
        table_name="notification_outbox",
    )
    op.drop_column("notification_outbox", "delivered_at")
    op.drop_column("notification_outbox", "provider_message_id")
    op.drop_column("users", "whatsapp_alerts_enabled_at")
    op.drop_column("users", "whatsapp_alerts_enabled")
    op.drop_column("users", "sms_alerts_enabled_at")
    op.drop_column("users", "sms_alerts_enabled")
