"""SQLAlchemy models for tag inventory, claiming, and pet assignment."""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db import Base


class Tag(Base):
    """Physical QR/NFC Tag entity.

    Separates physical display_serial and keyed HMAC from internal UUID id.
    Lifecycle states: in_stock, sold, claimed, disabled, revoked (terminal).
    """

    __tablename__ = "tags"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    serial_lookup_hmac: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True
    )
    display_serial: Mapped[str] = mapped_column(
        String(16), nullable=False, unique=True, index=True
    )
    hmac_key_version: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="v1"
    )
    activation_pin_hash: Mapped[str | None] = mapped_column(
        String(128), nullable=True
    )
    state: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="in_stock"
    )
    failed_pin_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    pin_locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pin_consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    claims: Mapped[list["TagClaim"]] = relationship(
        back_populates="tag", cascade="all, delete-orphan", lazy="selectin"
    )
    assignments: Mapped[list["TagAssignment"]] = relationship(
        back_populates="tag", cascade="all, delete-orphan", lazy="selectin"
    )


class TagClaim(Base):
    """Records an owner's claim over a physical tag.

    Tag claiming is logically separate from pet assignment.
    A claimed tag may be unassigned.
    """

    __tablename__ = "tag_claims"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    claimed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    claim_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="current"
    )  # current, released

    tag: Mapped["Tag"] = relationship(back_populates="claims")

    __table_args__ = (
        Index("ix_tag_claims_owner_status", "owner_user_id", "claim_status"),
        Index(
            "uq_tag_claims_one_current_per_tag",
            "tag_id",
            unique=True,
            postgresql_where=text("claim_status = 'current'"),
        ),
    )


class TagAssignment(Base):
    """Historical and active assignment of a tag to a pet."""

    __tablename__ = "tag_assignments"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pet_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("pets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    unassigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assigned_by_user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    tag: Mapped["Tag"] = relationship(back_populates="assignments")

    __table_args__ = (
        Index("ix_tag_assignments_active", "tag_id", "unassigned_at"),
        Index(
            "uq_tag_assignments_one_active_per_tag",
            "tag_id",
            unique=True,
            postgresql_where=text("unassigned_at IS NULL"),
        ),
    )
