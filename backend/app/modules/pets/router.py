"""Router for pet management endpoints."""

import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db import get_db
from app.modules.auth.security import TokenData, get_current_user
from app.modules.pets.models import Pet
from app.modules.pets.schemas import (
    PetCreateRequest,
    PetLastScanDetailResponse,
    PetLostModeRequest,
    PetResponse,
    PetUpdateRequest,
    PetVisibilityResponse,
    PetVisibilityUpdateRequest,
)
from app.modules.pets.services import (
    create_pet,
    delete_pet,
    get_pet,
    get_pet_last_scan,
    get_pet_last_scan_detail,
    get_pet_visibility,
    list_pets,
    set_pet_visibility,
    update_lost_mode,
    update_pet,
)
from app.modules.storage.provider import get_storage_provider, validate_image_file

router = APIRouter(prefix="/pets", tags=["pets"])


async def build_pet_response(db: AsyncSession, pet: Pet) -> PetResponse:
    """Construct PetResponse populated with accurate latest scan location & timestamp."""
    last_scan_at, last_scan_loc = await get_pet_last_scan(db, pet.id)
    resp = PetResponse.model_validate(pet, from_attributes=True)
    resp.last_scanned_at = last_scan_at
    resp.last_scanned_location = last_scan_loc
    return resp


@router.post(
    "",
    response_model=PetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new pet profile",
)
async def create_pet_endpoint(
    request: PetCreateRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PetResponse:
    """Create a new pet profile bound to the authenticated owner."""
    pet = await create_pet(db, owner_id=current_user.user_id, data=request)
    return await build_pet_response(db, pet)


@router.get(
    "",
    response_model=list[PetResponse],
    summary="List all pets owned by the authenticated user",
)
async def list_pets_endpoint(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PetResponse]:
    """Return all pet profiles owned by the calling user with pagination support."""
    pets = await list_pets(db, owner_id=current_user.user_id, limit=limit, offset=offset)
    return [await build_pet_response(db, p) for p in pets]


@router.post(
    "/{pet_id}/photo/presigned-url",
    summary="Generate presigned upload URL for pet photo",
)
async def get_pet_photo_presigned_url(
    pet_id: uuid.UUID,
    content_type: str = Query(..., description="Target image MIME type (image/jpeg, image/png, image/webp)"),
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Generate a presigned upload URL for direct pet photo upload."""
    pet = await get_pet(db, pet_id=pet_id, owner_id=current_user.user_id)
    storage = get_storage_provider()
    ext = content_type.split("/")[-1].replace("jpeg", "jpg")
    file_key = f"pets/{pet.id}/{uuid.uuid4().hex[:8]}.{ext}"
    return await storage.generate_presigned_upload_url(file_key=file_key, content_type=content_type)


@router.post(
    "/{pet_id}/photo",
    response_model=PetResponse,
    summary="Upload and attach photo to pet profile",
)
async def upload_pet_photo(
    pet_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PetResponse:
    """Upload a pet photo, validate image content & magic bytes, store in asset storage, and update pet profile."""
    pet = await get_pet(db, pet_id=pet_id, owner_id=current_user.user_id)
    content = await file.read()
    content_type = file.content_type or "image/jpeg"
    validate_image_file(content, content_type)

    storage = get_storage_provider()
    ext = content_type.split("/")[-1].replace("jpeg", "jpg")
    file_key = f"pets/{pet.id}/{uuid.uuid4().hex[:8]}.{ext}"
    photo_url = await storage.upload_file(content=content, file_key=file_key, content_type=content_type)

    updated_pet = await update_pet(
        db, pet_id=pet.id, owner_id=current_user.user_id, data=PetUpdateRequest(photo_url=photo_url)
    )
    return await build_pet_response(db, updated_pet)


@router.get(
    "/{pet_id}",
    response_model=PetResponse,
    summary="Get an individual pet profile",
)
async def get_pet_endpoint(
    pet_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PetResponse:
    """Retrieve full details of an owned pet. Strictly enforces owner isolation."""
    pet = await get_pet(db, pet_id=pet_id, owner_id=current_user.user_id)
    return await build_pet_response(db, pet)


@router.patch(
    "/{pet_id}",
    response_model=PetResponse,
    summary="Update pet profile information",
)
async def update_pet_endpoint(
    pet_id: uuid.UUID,
    request: PetUpdateRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PetResponse:
    """Update profile fields on an owned pet."""
    pet = await update_pet(db, pet_id=pet_id, owner_id=current_user.user_id, data=request)
    return await build_pet_response(db, pet)


@router.delete(
    "/{pet_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned pet profile",
    responses={
        204: {"description": "Pet deleted successfully."},
        401: {"description": "Authentication required."},
        404: {"description": "Pet not found."},
        409: {"description": "Pet has an active smart tag assignment; unassign the tag first."},
    },
)
async def delete_pet_endpoint(
    pet_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Soft-delete an owned pet profile while preserving historical scan and notification records.

    Requires that no smart tag is currently actively assigned to the pet.
    """
    await delete_pet(db, pet_id=pet_id, owner_id=current_user.user_id)


@router.patch(
    "/{pet_id}/lost-mode",
    response_model=PetResponse,
    summary="Update pet lost/found status and message",
)
async def update_lost_mode_endpoint(
    pet_id: uuid.UUID,
    request: PetLostModeRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PetResponse:
    """Toggle lost mode status (normal/lost/found) and set recovery instructions."""
    pet = await update_lost_mode(
        db,
        pet_id=pet_id,
        owner_id=current_user.user_id,
        pet_status=request.status,
        lost_message=request.lost_message,
    )
    return await build_pet_response(db, pet)


@router.get(
    "/{pet_id}/visibility",
    response_model=PetVisibilityResponse,
    summary="Get field visibility settings for a pet",
)
async def get_visibility_endpoint(
    pet_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PetVisibilityResponse:
    """Retrieve the public field visibility map for an owned pet."""
    vis = await get_pet_visibility(db, pet_id=pet_id, owner_id=current_user.user_id)
    return PetVisibilityResponse(pet_id=pet_id, visibility=vis)


@router.put(
    "/{pet_id}/visibility",
    response_model=PetVisibilityResponse,
    summary="Update field visibility settings for a pet",
)
async def update_visibility_endpoint(
    pet_id: uuid.UUID,
    request: PetVisibilityUpdateRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PetVisibilityResponse:
    """Update public visibility flags for allow-listed fields."""
    updated = await set_pet_visibility(
        db, pet_id=pet_id, owner_id=current_user.user_id, visibility_updates=request.visibility
    )
    return PetVisibilityResponse(pet_id=pet_id, visibility=updated)


@router.get(
    "/{pet_id}/last-scan",
    response_model=PetLastScanDetailResponse,
    summary="Get detailed last-scan geospatial data for map rendering",
)
async def get_pet_last_scan_endpoint(
    pet_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PetLastScanDetailResponse:
    """Retrieve the latest scan event for map rendering on the owner dashboard.

    Returns generalized coordinates, uncertainty radius, and coarse label.
    Enforces strict object-level isolation (returns 404 for pets not owned by the user).
    """
    return await get_pet_last_scan_detail(
        db,
        pet_id=pet_id,
        owner_id=current_user.user_id,
    )

