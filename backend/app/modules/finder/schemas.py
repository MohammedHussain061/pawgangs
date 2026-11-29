"""Pydantic schemas for public finder queries and scan records."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class FinderPublicProfileResponse(BaseModel):
    """Public pet recovery profile returned to an anonymous finder.

    Privacy boundary:
    - Never exposes owner internal ID, email, or unapproved private fields.
    - Uses strict allow-list projection based on owner's pet_field_visibility.
    - Sensitive fields (medical, care, feeding) are omitted unless owner made them public.
    - Mandatory recovery contacts (phone, WhatsApp) are provided for direct recovery.
    - Returns scan_id of the immediate scan event created on valid serial lookup.
    """

    valid: bool
    serial: str
    scan_id: uuid.UUID | None = None
    message: str | None = None

    # Pet identity
    pet_name: str | None = None
    species: str | None = None
    breed: str | None = None
    photo_url: str | None = None
    status: str | None = None  # normal, lost, found
    lost_message: str | None = None

    # Mandatory public recovery contacts
    primary_phone: str | None = None
    tel_url: str | None = None
    whatsapp_url: str | None = None

    # Allow-listed optional public details (e.g. collar_colour, distinguishing_features)
    public_details: dict[str, Any] = Field(default_factory=dict)


class FinderScanRecordRequest(BaseModel):
    """Input from finder web page when a tag is validated or location is shared."""

    scan_id: uuid.UUID | None = Field(
        default=None,
        description="ID of the scan event created during tag serial resolution to update with location consent",
    )
    location_consent: Literal["granted", "denied", "not_requested"] = "not_requested"
    latitude: float | None = Field(
        default=None,
        ge=-90.0,
        le=90.0,
        description="Raw GPS latitude from browser Geolocation API; generalized server-side immediately and discarded",
    )
    longitude: float | None = Field(
        default=None,
        ge=-180.0,
        le=180.0,
        description="Raw GPS longitude from browser Geolocation API; generalized server-side immediately and discarded",
    )
    accuracy_meters: float | None = Field(
        default=None,
        ge=0.0,
        description="Browser Geolocation accuracy in meters",
    )
    approximate_area: str | None = Field(
        default=None,
        max_length=255,
        description="Coarse geographic area only (>= 5 km radius, e.g. 'Seattle, WA - Capitol Hill area'). Never raw GPS.",
    )
    idempotency_key: str | None = Field(default=None, max_length=64)


class FinderScanRecordResponse(BaseModel):
    recorded: bool
    message: str


class OwnerScanEventResponse(BaseModel):
    """Scan history entry visible to the verified pet owner."""

    id: uuid.UUID
    tag_id: uuid.UUID
    pet_id: uuid.UUID
    pet_name: str
    location_provenance: str
    coarse_area: str | None
    generalized_latitude: float | None = None
    generalized_longitude: float | None = None
    uncertainty_radius_meters: int | None = None
    location_consent_status: str
    created_at: datetime
