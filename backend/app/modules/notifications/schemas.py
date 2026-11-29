"""Pydantic schemas for owner notifications."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class DeliveryChannelStatus(BaseModel):
    """External notification channel delivery status."""

    channel: str  # "email", "sms", "whatsapp"
    status: str  # "pending", "processing", "queued", "accepted", "sending", "sent", "delivered", "undelivered", "failed", "cancelled", "read"
    last_error: str | None = None
    sent_at: datetime | None = None
    delivered_at: datetime | None = None
    provider_message_id: str | None = None


class NotificationResponse(BaseModel):
    """Notification item visible on owner dashboard."""

    id: uuid.UUID
    pet_id: uuid.UUID
    tag_id: uuid.UUID
    scan_event_id: uuid.UUID
    title: str
    message: str
    coarse_location: str | None = None
    location_shared: bool
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime
    delivery_channels: list[DeliveryChannelStatus] = Field(default_factory=list)


class NotificationUnreadCountResponse(BaseModel):
    """Unread notification count badge for owner dashboard polling."""

    unread_count: int


class NotificationReadResponse(BaseModel):
    """Acknowledgement after marking a notification as read."""

    id: uuid.UUID
    is_read: bool
    read_at: datetime | None = None
