"""Pydantic schemas for pet management."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class PetCreateRequest(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    species: Annotated[str, Field(min_length=1, max_length=50)]  # dog, cat, etc.
    breed: str | None = Field(default=None, max_length=100)
    age_display: str | None = Field(default=None, max_length=50)  # e.g. "3 years"
    gender: Literal["male", "female", "unknown"] | None = None
    coat_colour: str | None = Field(default=None, max_length=50)

    # Sensitive medical/care fields (private by default in public views)
    medical_information: str | None = None
    care_instructions: str | None = None
    temperament: str | None = Field(default=None, max_length=255)
    feeding_warnings: str | None = None

    # Visual identification
    collar_colour: str | None = Field(default=None, max_length=50)
    distinguishing_features: str | None = None
    responds_to_names: str | None = None
    photo_url: str | None = Field(default=None, max_length=500)


class PetUpdateRequest(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    species: Annotated[str, Field(min_length=1, max_length=50)] | None = None
    breed: str | None = Field(default=None, max_length=100)
    age_display: str | None = Field(default=None, max_length=50)
    gender: Literal["male", "female", "unknown"] | None = None
    coat_colour: str | None = Field(default=None, max_length=50)

    # Sensitive medical/care fields
    medical_information: str | None = None
    care_instructions: str | None = None
    temperament: str | None = Field(default=None, max_length=255)
    feeding_warnings: str | None = None

    # Visual identification
    collar_colour: str | None = Field(default=None, max_length=50)
    distinguishing_features: str | None = None
    responds_to_names: str | None = None
    photo_url: str | None = Field(default=None, max_length=500)


class PetLostModeRequest(BaseModel):
    status: Literal["normal", "lost", "found"]
    lost_message: str | None = Field(default=None, max_length=1000)


class PetResponse(BaseModel):
    id: uuid.UUID
    owner_id: uuid.UUID
    name: str
    species: str
    breed: str | None = None
    age_display: str | None = None
    gender: str | None = None
    coat_colour: str | None = None

    # Sensitive medical/care fields
    medical_information: str | None = None
    care_instructions: str | None = None
    temperament: str | None = None
    feeding_warnings: str | None = None

    # Visual identification
    collar_colour: str | None = None
    distinguishing_features: str | None = None
    responds_to_names: str | None = None

    status: str
    lost_message: str | None = None
    photo_url: str | None = None
    last_scanned_at: datetime | None = None
    last_scanned_location: str | None = None
    created_at: datetime
    updated_at: datetime


class PetVisibilityUpdateRequest(BaseModel):
    # Mapping of field_key to boolean is_public
    # e.g. {"breed": true, "medical_information": false}
    visibility: dict[str, bool]


class PetVisibilityResponse(BaseModel):
    pet_id: uuid.UUID
    visibility: dict[str, bool]


class PetLastScanDetailResponse(BaseModel):
    """Detailed response for owner dashboard map rendering with Circle overlay."""

    pet_id: uuid.UUID
    scan_id: uuid.UUID | None = None
    tag_id: uuid.UUID | None = None
    scanned_at: datetime | None = None
    location_shared: bool = False
    location_unavailable: bool = True
    coarse_area: str | None = None
    generalized_latitude: float | None = None
    generalized_longitude: float | None = None
    uncertainty_radius_meters: int | None = None
    location_provenance: str = "none"

