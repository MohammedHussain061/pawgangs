"""SQLAlchemy models for pet management and visibility."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db import Base


class Pet(Base):
    """Core pet profile model.

    Represents an individual pet owned by an authenticated user.
    All owner endpoints strictly enforce owner_id isolation.
    """

    __tablename__ = "pets"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    species: Mapped[str] = mapped_column(String(50), nullable=False)  # dog, cat, etc.
    breed: Mapped[str | None] = mapped_column(String(100), nullable=True)
    age_display: Mapped[str | None] = mapped_column(String(50), nullable=True)  # e.g., "3 years" (not DOB)
    gender: Mapped[str | None] = mapped_column(String(20), nullable=True)  # male, female, unknown
    coat_colour: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Sensitive medical/care fields (private by default in public finder projection)
    medical_information: Mapped[str | None] = mapped_column(Text, nullable=True)
    care_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    temperament: Mapped[str | None] = mapped_column(String(255), nullable=True)
    feeding_warnings: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Visual identification
    collar_colour: Mapped[str | None] = mapped_column(String(50), nullable=True)
    distinguishing_features: Mapped[str | None] = mapped_column(Text, nullable=True)
    responds_to_names: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Pet status & recovery
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="normal"
    )  # normal, lost, found
    lost_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    field_visibilities: Mapped[list["PetFieldVisibility"]] = relationship(
        back_populates="pet", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_pets_owner_status", "owner_id", "status"),
        Index("ix_pets_owner_deleted", "owner_id", "deleted_at"),
    )


class PetFieldVisibility(Base):
    """Per-field visibility settings for a pet profile.

    Controls which fields appear on the public finder profile.
    Sensitive fields (medical, care, feeding) are strictly private-by-default
    unless explicitly marked is_public=True by the pet owner.
    """

    __tablename__ = "pet_field_visibility"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    pet_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("pets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field_key: Mapped[str] = mapped_column(String(50), nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    pet: Mapped["Pet"] = relationship(back_populates="field_visibilities")

    __table_args__ = (
        UniqueConstraint("pet_id", "field_key", name="uq_pet_field_visibility_pet_field"),
    )
