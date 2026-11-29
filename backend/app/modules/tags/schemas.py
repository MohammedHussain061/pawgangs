"""Pydantic schemas for tag claiming and pet assignments."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class TagClaimRequest(BaseModel):
    serial: str = Field(min_length=6, max_length=20, description="Printed tag serial e.g. FUR-8K2M4P9X7")
    pin: str = Field(min_length=4, max_length=12, description="Physical box activation PIN")
    public_disclosure_acknowledged: bool = Field(
        ...,
        description="Mandatory owner acknowledgement that verified primary phone and WhatsApp contact will be publicly visible to finders upon scan.",
    )


class TagAssignRequest(BaseModel):
    pet_id: uuid.UUID = Field(description="ID of the pet to assign this tag to")


class TagResponse(BaseModel):
    tag_id: uuid.UUID
    display_serial: str
    state: str
    claimed_at: datetime | None = None
    assigned_pet_id: uuid.UUID | None = None
    assigned_pet_name: str | None = None
    created_at: datetime
