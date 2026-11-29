"""Service layer for pet management and ownership isolation."""

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.security import require_active_owner
from app.modules.pets.models import Pet, PetFieldVisibility
from app.modules.pets.schemas import (
    PetCreateRequest,
    PetLastScanDetailResponse,
    PetUpdateRequest,
)

# Standard allow-listed field keys that can have public visibility toggled
ALLOW_LISTED_VISIBILITY_FIELDS = {
    "breed",
    "age_display",
    "gender",
    "coat_colour",
    "medical_information",
    "care_instructions",
    "temperament",
    "feeding_warnings",
    "collar_colour",
    "distinguishing_features",
    "responds_to_names",
}

# Sensitive fields that MUST default to private (is_public = False)
SENSITIVE_DEFAULT_PRIVATE_FIELDS = {
    "medical_information",
    "care_instructions",
    "feeding_warnings",
}


async def create_pet(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    data: PetCreateRequest,
) -> Pet:
    """Create a new pet owned by the active verified user under users FOR SHARE."""
    await require_active_owner(db, owner_id)

    pet = Pet(
        id=uuid.uuid4(),
        owner_id=owner_id,
        name=data.name.strip(),
        species=data.species.strip().lower(),
        breed=data.breed.strip() if data.breed else None,
        age_display=data.age_display.strip() if data.age_display else None,
        gender=data.gender,
        coat_colour=data.coat_colour.strip() if data.coat_colour else None,
        medical_information=data.medical_information,
        care_instructions=data.care_instructions,
        temperament=data.temperament,
        feeding_warnings=data.feeding_warnings,
        collar_colour=data.collar_colour,
        distinguishing_features=data.distinguishing_features,
        responds_to_names=data.responds_to_names,
        photo_url=data.photo_url,
        status="normal",
    )
    db.add(pet)

    # Initialize default visibility records
    for field_key in ALLOW_LISTED_VISIBILITY_FIELDS:
        is_public = field_key not in SENSITIVE_DEFAULT_PRIVATE_FIELDS
        vis = PetFieldVisibility(
            pet_id=pet.id,
            field_key=field_key,
            is_public=is_public,
        )
        db.add(vis)

    await db.commit()
    await db.refresh(pet)
    return pet


async def list_pets(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> list[Pet]:
    """List all pets owned by the authenticated user with pagination support."""
    stmt = (
        select(Pet)
        .where(Pet.owner_id == owner_id, Pet.deleted_at.is_(None))
        .order_by(Pet.created_at.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 100)))
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_pet(
    db: AsyncSession,
    *,
    pet_id: uuid.UUID,
    owner_id: uuid.UUID,
    for_update: bool = False,
) -> Pet:
    """Get a specific pet by ID, strictly enforcing owner isolation (IDOR defense)."""
    stmt = select(Pet).where(
        Pet.id == pet_id,
        Pet.owner_id == owner_id,
        Pet.deleted_at.is_(None),
    )
    if for_update:
        stmt = stmt.with_for_update()
    result = await db.execute(stmt)
    pet = result.scalar_one_or_none()
    if not pet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pet not found",
        )
    return pet


async def update_pet(
    db: AsyncSession,
    *,
    pet_id: uuid.UUID,
    owner_id: uuid.UUID,
    data: PetUpdateRequest,
) -> Pet:
    """Update editable profile fields on an owned pet under users FOR SHARE -> pets FOR UPDATE."""
    await require_active_owner(db, owner_id)
    pet = await get_pet(db, pet_id=pet_id, owner_id=owner_id, for_update=True)

    update_dict = data.model_dump(exclude_unset=True)
    # Never allow updating id or owner_id
    update_dict.pop("id", None)
    update_dict.pop("owner_id", None)

    for field, val in update_dict.items():
        setattr(pet, field, val)

    await db.commit()
    await db.refresh(pet)
    return pet


async def update_lost_mode(
    db: AsyncSession,
    *,
    pet_id: uuid.UUID,
    owner_id: uuid.UUID,
    pet_status: str,
    lost_message: str | None,
) -> Pet:
    """Toggle lost/found/normal mode on an owned pet under users FOR SHARE -> pets FOR UPDATE."""
    await require_active_owner(db, owner_id)
    pet = await get_pet(db, pet_id=pet_id, owner_id=owner_id, for_update=True)
    pet.status = pet_status
    pet.lost_message = lost_message if pet_status == "lost" else None

    await db.commit()
    await db.refresh(pet)
    return pet


async def delete_pet(
    db: AsyncSession,
    *,
    pet_id: uuid.UUID,
    owner_id: uuid.UUID,
) -> None:
    """Soft-delete an owned pet profile while preserving historical scan/notification records.

    Safeguards:
    - Enforces active owner under users FOR SHARE before locking pet.
    - Enforces strict owner isolation (returns 404 for nonexistent, deleted, or foreign pets).
    - Blocks deletion with 409 Conflict if a smart tag is currently actively assigned
      (checked under TagAssignment row lock).
    - Preserves tag claims, historical tag assignments, scan events, and notifications.
    """
    from app.modules.tags.models import TagAssignment

    await require_active_owner(db, owner_id)

    stmt = (
        select(Pet)
        .where(
            Pet.id == pet_id,
            Pet.owner_id == owner_id,
            Pet.deleted_at.is_(None),
        )
        .with_for_update()
    )
    pet = (await db.execute(stmt)).scalar_one_or_none()
    if not pet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pet not found",
        )

    active_assign_stmt = (
        select(TagAssignment.id)
        .where(
            TagAssignment.pet_id == pet.id,
            TagAssignment.unassigned_at.is_(None),
        )
        .with_for_update()
        .limit(1)
    )
    if (await db.execute(active_assign_stmt)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a pet while a smart tag is actively assigned. Unassign the tag first.",
        )

    pet.deleted_at = datetime.now(UTC)
    pet.status = "normal"
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def get_pet_visibility(
    db: AsyncSession,
    *,
    pet_id: uuid.UUID,
    owner_id: uuid.UUID,
) -> dict[str, bool]:
    """Retrieve the current field visibility map for an owned pet."""
    await get_pet(db, pet_id=pet_id, owner_id=owner_id)  # verify ownership

    stmt = select(PetFieldVisibility).where(PetFieldVisibility.pet_id == pet_id)
    result = await db.execute(stmt)
    records = result.scalars().all()

    vis_map: dict[str, bool] = {
        k: (k not in SENSITIVE_DEFAULT_PRIVATE_FIELDS) for k in ALLOW_LISTED_VISIBILITY_FIELDS
    }
    for r in records:
        vis_map[r.field_key] = r.is_public
    return vis_map


async def set_pet_visibility(
    db: AsyncSession,
    *,
    pet_id: uuid.UUID,
    owner_id: uuid.UUID,
    visibility_updates: dict[str, bool],
) -> dict[str, bool]:
    """Update visibility flags for allow-listed fields on an owned pet under users FOR SHARE -> pets FOR UPDATE."""
    await require_active_owner(db, owner_id)
    await get_pet(db, pet_id=pet_id, owner_id=owner_id, for_update=True)

    stmt = select(PetFieldVisibility).where(PetFieldVisibility.pet_id == pet_id)
    result = await db.execute(stmt)
    existing_records = {r.field_key: r for r in result.scalars().all()}

    for key, is_pub in visibility_updates.items():
        if key not in ALLOW_LISTED_VISIBILITY_FIELDS:
            continue  # Ignore non-allow-listed keys
        if key in existing_records:
            existing_records[key].is_public = is_pub
        else:
            new_vis = PetFieldVisibility(pet_id=pet_id, field_key=key, is_public=is_pub)
            db.add(new_vis)
            existing_records[key] = new_vis

    await db.commit()
    return {k: r.is_public for k, r in existing_records.items()}


async def get_pet_last_scan(
    db: AsyncSession,
    pet_id: uuid.UUID,
) -> tuple[datetime | None, str | None]:
    """Retrieve the latest scan timestamp and approximate location for an owned pet.

    Strict rules:
    - Queries the single latest scan event by created_at desc.
    - If location was shared with consent ('gps' provenance), returns coarse_area (>= 5 km).
    - If location was not shared or denied, returns 'Location not shared'.
    - Never displays an older scan's location for a newer scan.
    - If no scans exist, returns (None, None).
    """
    from app.modules.finder.models import ScanEvent

    stmt = (
        select(ScanEvent)
        .where(ScanEvent.pet_id == pet_id)
        .order_by(ScanEvent.created_at.desc())
        .limit(1)
    )
    res = await db.execute(stmt)
    latest = res.scalar_one_or_none()
    if not latest:
        return None, None

    if latest.location_provenance == "gps" and latest.coarse_area:
        location = latest.coarse_area
    else:
        location = "Location not shared"

    return latest.created_at, location


async def get_pet_last_scan_detail(
    db: AsyncSession,
    *,
    pet_id: uuid.UUID,
    owner_id: uuid.UUID,
) -> PetLastScanDetailResponse:
    """Retrieve detailed latest scan event for map rendering on the owner dashboard.

    Guarantees:
    - Strict owner isolation: verifies pet is owned by owner_id (returns 404 otherwise).
    - Queries the single latest scan event by created_at desc.
    - If no scans exist or location was not shared: returns location_unavailable = True.
    - If location was shared with consent: returns generalized coordinates and uncertainty radius.
    - Raw GPS coordinates or raw IPs are NEVER returned.
    """
    from app.modules.finder.models import ScanEvent

    # IDOR check
    await get_pet(db, pet_id=pet_id, owner_id=owner_id)

    stmt = (
        select(ScanEvent)
        .where(ScanEvent.pet_id == pet_id)
        .order_by(ScanEvent.created_at.desc())
        .limit(1)
    )
    res = await db.execute(stmt)
    latest = res.scalar_one_or_none()

    if not latest:
        return PetLastScanDetailResponse(
            pet_id=pet_id,
            location_shared=False,
            location_unavailable=True,
            coarse_area=None,
            location_provenance="none",
        )

    location_shared = (latest.location_provenance == "gps" and latest.generalized_latitude is not None)

    return PetLastScanDetailResponse(
        pet_id=pet_id,
        scan_id=latest.id,
        tag_id=latest.tag_id,
        scanned_at=latest.created_at,
        location_shared=location_shared,
        location_unavailable=not location_shared,
        coarse_area=latest.coarse_area if location_shared else "Location not shared",
        generalized_latitude=latest.generalized_latitude if location_shared else None,
        generalized_longitude=latest.generalized_longitude if location_shared else None,
        uncertainty_radius_meters=latest.uncertainty_radius_meters if location_shared else None,
        location_provenance=latest.location_provenance,
    )


