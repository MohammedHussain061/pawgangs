"""Service layer for tag claiming, PIN verification, and pet assignment."""

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.security import require_active_owner
from app.modules.pets.models import Pet
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.schemas import TagResponse
from app.modules.tags.security import (
    compute_tag_lookup_hmac,
    verify_activation_pin,
)


async def claim_tag(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    serial: str,
    pin: str,
    public_disclosure_acknowledged: bool = False,
) -> Tag:
    """Claim a physical tag using serial and activation PIN.

    Lock order: users FOR SHARE -> tags FOR UPDATE -> tag_claims FOR UPDATE.
    """
    # 1. Enforce active owner under users FOR SHARE FIRST
    owner = await require_active_owner(db, owner_id)

    if not owner.phone_verified_at or not owner.phone_number:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You must verify a primary phone number before activating a tag. Please verify your phone in account settings.",
        )

    if not public_disclosure_acknowledged:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You must acknowledge that your verified primary phone and WhatsApp contact will be publicly visible to finders upon scan.",
        )

    lookup_hmac = compute_tag_lookup_hmac(serial)

    # 2. Lock tag row FOR UPDATE
    stmt = (
        select(Tag)
        .where(Tag.serial_lookup_hmac == lookup_hmac)
        .with_for_update()
    )
    result = await db.execute(stmt)
    tag = result.scalar_one_or_none()

    if not tag or tag.state in ("disabled", "revoked"):
        # Neutral error to prevent serial enumeration
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid tag serial or activation PIN",
        )

    if tag.state == "claimed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tag has already been claimed",
        )

    # Check 5-attempt PIN lockout
    if tag.failed_pin_attempts >= 5:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tag activation locked due to excessive failed PIN attempts",
        )

    if not tag.activation_pin_hash or not verify_activation_pin(pin, tag.activation_pin_hash):
        tag.failed_pin_attempts += 1
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid tag serial or activation PIN",
        )

    # 3. Lock any current claims for this tag and verify none exist
    existing_claims_stmt = (
        select(TagClaim)
        .where(TagClaim.tag_id == tag.id, TagClaim.claim_status == "current")
        .with_for_update()
    )
    if (await db.execute(existing_claims_stmt)).scalars().all():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tag has already been claimed",
        )

    # Successfully claim the tag atomically
    now = datetime.now(UTC)
    tag.state = "claimed"
    tag.pin_consumed_at = now
    tag.failed_pin_attempts = 0
    owner.public_disclosure_acknowledged_at = now

    claim = TagClaim(
        tag_id=tag.id,
        owner_user_id=owner_id,
        claim_status="current",
    )
    db.add(claim)

    try:
        await db.commit()
        await db.refresh(tag)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tag has already been claimed",
        ) from exc
    except Exception:
        await db.rollback()
        raise
    return tag


async def verify_tag_ownership(
    db: AsyncSession,
    *,
    tag_id: uuid.UUID,
    owner_id: uuid.UUID,
    lock_rows: bool = False,
) -> Tag:
    """Verify that the tag exists and has a current claim owned by owner_id."""
    tag_stmt = select(Tag).where(Tag.id == tag_id)
    if lock_rows:
        tag_stmt = tag_stmt.with_for_update()
    tag = (await db.execute(tag_stmt)).scalar_one_or_none()
    if not tag:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not owned by authenticated user",
        )

    claim_stmt = select(TagClaim).where(
        TagClaim.tag_id == tag_id,
        TagClaim.owner_user_id == owner_id,
        TagClaim.claim_status == "current",
    )
    if lock_rows:
        claim_stmt = claim_stmt.with_for_update(read=True)
    claim = (await db.execute(claim_stmt)).scalar_one_or_none()
    if not claim:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not owned by authenticated user",
        )
    return tag


async def assign_tag_to_pet(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    tag_id: uuid.UUID,
    pet_id: uuid.UUID,
) -> TagAssignment:
    """Assign a claimed tag to an owned pet.

    Lock order: users FOR SHARE -> pets FOR SHARE -> tags FOR UPDATE -> tag_claims FOR SHARE -> tag_assignments FOR UPDATE.
    """
    # 1. Active owner lock FIRST
    await require_active_owner(db, owner_id)

    # 2. Lock owned, non-deleted Pet SECOND (serializes cleanly against delete_pet)
    locked_pet = (
        await db.execute(
            select(Pet)
            .where(Pet.id == pet_id, Pet.owner_id == owner_id, Pet.deleted_at.is_(None))
            .with_for_update(read=True)
        )
    ).scalar_one_or_none()
    if not locked_pet:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pet not found",
        )

    # 3 & 4. Lock Tag FOR UPDATE and verify current TagClaim
    tag = await verify_tag_ownership(db, tag_id=tag_id, owner_id=owner_id, lock_rows=True)
    if tag.state != "claimed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tag must be in claimed state to assign to a pet",
        )

    now = datetime.now(UTC)

    # 5. Lock and close any previous active assignment for this tag, flushing before insert
    # so the partial unique index uq_tag_assignments_one_active_per_tag is satisfied cleanly.
    active_assign_stmt = (
        select(TagAssignment)
        .where(
            TagAssignment.tag_id == tag.id,
            TagAssignment.unassigned_at.is_(None),
        )
        .with_for_update()
    )
    active_result = await db.execute(active_assign_stmt)
    active_assignments = active_result.scalars().all()
    for a in active_assignments:
        a.unassigned_at = now
    if active_assignments:
        await db.flush()

    new_assignment = TagAssignment(
        tag_id=tag.id,
        pet_id=locked_pet.id,
        assigned_at=now,
        assigned_by_user_id=owner_id,
    )
    db.add(new_assignment)

    try:
        await db.commit()
        await db.refresh(new_assignment)
    except Exception:
        await db.rollback()
        raise
    return new_assignment


async def unassign_tag_from_pet(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    tag_id: uuid.UUID,
) -> None:
    """Unassign any pet currently attached to this tag while preserving ownership claim.

    Lock order: users FOR SHARE -> tags FOR UPDATE -> tag_claims FOR SHARE -> tag_assignments FOR UPDATE.
    """
    await require_active_owner(db, owner_id)
    tag = await verify_tag_ownership(db, tag_id=tag_id, owner_id=owner_id, lock_rows=True)
    now = datetime.now(UTC)

    active_assign_stmt = (
        select(TagAssignment)
        .where(
            TagAssignment.tag_id == tag.id,
            TagAssignment.unassigned_at.is_(None),
        )
        .with_for_update()
    )
    active_result = await db.execute(active_assign_stmt)
    active_assignments = active_result.scalars().all()
    for a in active_assignments:
        a.unassigned_at = now

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def list_owner_tags(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
) -> list[TagResponse]:
    """List all claimed tags owned by the user with their active pet assignment."""
    stmt = (
        select(Tag, TagClaim)
        .join(TagClaim, TagClaim.tag_id == Tag.id)
        .where(
            TagClaim.owner_user_id == owner_id,
            TagClaim.claim_status == "current",
        )
        .order_by(TagClaim.claimed_at.desc())
    )
    result = await db.execute(stmt)
    tag_rows = result.all()

    responses: list[TagResponse] = []
    for tag, claim in tag_rows:
        # Find active assignment
        assign_stmt = (
            select(TagAssignment, Pet.name)
            .join(Pet, Pet.id == TagAssignment.pet_id)
            .where(
                TagAssignment.tag_id == tag.id,
                TagAssignment.unassigned_at.is_(None),
            )
        )
        assign_res = await db.execute(assign_stmt)
        assignment_row = assign_res.first()

        assigned_pet_id = assignment_row[0].pet_id if assignment_row else None
        assigned_pet_name = assignment_row[1] if assignment_row else None

        responses.append(
            TagResponse(
                tag_id=tag.id,
                display_serial=tag.display_serial,
                state=tag.state,
                claimed_at=claim.claimed_at,
                assigned_pet_id=assigned_pet_id,
                assigned_pet_name=assigned_pet_name,
                created_at=tag.created_at,
            )
        )

    return responses
