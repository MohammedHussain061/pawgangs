"""Router for tag claiming and pet assignment endpoints."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db import get_db
from app.modules.auth.security import TokenData, get_current_user
from app.modules.tags.schemas import TagAssignRequest, TagClaimRequest, TagResponse
from app.modules.tags.services import (
    assign_tag_to_pet,
    claim_tag,
    list_owner_tags,
    unassign_tag_from_pet,
)

router = APIRouter(prefix="/tags", tags=["tags"])


@router.get(
    "",
    response_model=list[TagResponse],
    summary="List all claimed tags owned by the user",
)
async def list_tags_endpoint(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TagResponse]:
    """Return all tags claimed by the authenticated owner and their pet assignment status."""
    return await list_owner_tags(db, owner_id=current_user.user_id)


@router.post(
    "/claim",
    response_model=TagResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Claim a physical tag using serial and activation PIN",
)
async def claim_tag_endpoint(
    request: TagClaimRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TagResponse:
    """Claim ownership of a physical tag.

    Validates serial format and constant-time activation PIN.
    Locks after 5 failed attempts.
    """
    tag = await claim_tag(
        db,
        owner_id=current_user.user_id,
        serial=request.serial,
        pin=request.pin,
        public_disclosure_acknowledged=request.public_disclosure_acknowledged,
    )
    return TagResponse(
        tag_id=tag.id,
        display_serial=tag.display_serial,
        state=tag.state,
        claimed_at=tag.pin_consumed_at,
        assigned_pet_id=None,
        assigned_pet_name=None,
        created_at=tag.created_at,
    )


@router.post(
    "/{tag_id}/assignments",
    status_code=status.HTTP_200_OK,
    summary="Assign a claimed tag to an owned pet",
)
async def assign_tag_endpoint(
    tag_id: uuid.UUID,
    request: TagAssignRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Assign a claimed tag to a pet. Replaces any prior assignment for this tag."""
    assignment = await assign_tag_to_pet(
        db,
        owner_id=current_user.user_id,
        tag_id=tag_id,
        pet_id=request.pet_id,
    )
    return {"message": "Tag successfully assigned to pet", "assignment_id": str(assignment.id)}


@router.delete(
    "/{tag_id}/assignments/current",
    status_code=status.HTTP_200_OK,
    summary="Unassign a pet from a tag",
)
async def unassign_tag_endpoint(
    tag_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Unassign any active pet from this tag while preserving ownership claim."""
    await unassign_tag_from_pet(db, owner_id=current_user.user_id, tag_id=tag_id)
    return {"message": "Tag unassigned"}
