"""SQLAlchemy models for public finder scans and location events."""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db import Base


class ScanEvent(Base):
    """Audit log of tag scans by finders.

    Privacy constraints:
    - Never stores raw GPS coordinates (minimum 5 km coarse area description only).
    - Never stores raw IP addresses (keyed HMAC hash only for abuse correlation).
    - Location is strictly opt-in and consent is explicitly tracked.
    - Owner notification/audit record is created even if location is declined.
    """

    __tablename__ = "scan_events"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pet_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("pets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    location_provenance: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="none"
    )  # 'gps', 'none' (IP-fallback disabled at MVP)
    coarse_area: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )  # e.g., "Seattle, WA (approx. 5 km area)"
    generalized_latitude: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    generalized_longitude: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    uncertainty_radius_meters: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    location_consent_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="not_requested"
    )  # 'granted', 'denied', 'not_requested'
    disclosure_version: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="v1.0"
    )
    location_consent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ip_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )  # Keyed HMAC only, NEVER raw IP
    user_agent_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_scan_events_pet_created", "pet_id", "created_at"),
    )
