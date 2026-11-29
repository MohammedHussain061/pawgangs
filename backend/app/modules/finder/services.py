"""Service layer for public finder tag resolution, privacy projection, and scan logging."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infrastructure.rate_limiter import hmac_identifier
from app.modules.auth.models import User
from app.modules.auth.phone import generate_tel_url, generate_whatsapp_url
from app.modules.finder.geospatial import (
    generalize_coordinates,
    reverse_geocode_coarse_area,
)
from app.modules.finder.models import ScanEvent
from app.modules.finder.schemas import (
    FinderPublicProfileResponse,
    FinderScanRecordRequest,
    FinderScanRecordResponse,
    OwnerScanEventResponse,
)
from app.modules.notifications.models import Notification
from app.modules.notifications.services import create_scan_notification_and_outbox
from app.modules.pets.models import Pet, PetFieldVisibility
from app.modules.tags.models import Tag, TagAssignment
from app.modules.tags.security import compute_tag_lookup_hmac

logger = logging.getLogger(__name__)

# Fields permissible to include in public details when enabled by owner
ALLOWED_PUBLIC_PROJECTION_FIELDS = [
    "breed",
    "age_display",
    "gender",
    "coat_colour",
    "collar_colour",
    "distinguishing_features",
    "responds_to_names",
    "medical_information",
    "care_instructions",
    "temperament",
    "feeding_warnings",
]


def _extract_active_assignment(
    assign_res: object,
) -> tuple[TagAssignment | None, bool]:
    """Return (single_active_assignment, has_duplicate) without exhausting Result twice."""
    scalars_res = assign_res.scalars() if hasattr(assign_res, "scalars") else None
    all_res = (
        scalars_res.all()
        if (scalars_res is not None and hasattr(scalars_res, "all"))
        else None
    )
    if isinstance(all_res, (list, tuple)):
        active_assignments = list(all_res)
        if len(active_assignments) > 1:
            return None, True
        return (active_assignments[0] if active_assignments else None), False
    if hasattr(assign_res, "scalar_one_or_none"):
        return assign_res.scalar_one_or_none(), False
    return None, False


async def _validate_tag_pet_claim_consistency(
    tag: Tag,
    pet: Pet,
    assignment: TagAssignment,
) -> bool:
    """Return True if assignment and claims are consistent with tag and pet.owner_id."""
    if assignment.assigned_by_user_id and assignment.assigned_by_user_id != pet.owner_id:
        logger.warning(
            "Tag assignment ownership mismatch: assigned_by=%s != pet.owner_id=%s for tag %s",
            assignment.assigned_by_user_id,
            pet.owner_id,
            tag.id,
        )
        return False

    if hasattr(tag, "claims") and tag.claims is not None:
        valid_claim = any(
            c.claim_status == "current"
            and c.released_at is None
            and c.owner_user_id == pet.owner_id
            for c in tag.claims
        )
        if tag.claims and not valid_claim:
            logger.warning(
                "Tag %s has claims but none are active for pet owner %s",
                tag.id,
                pet.owner_id,
            )
            return False
    return True


async def resolve_finder_profile(
    db: AsyncSession,
    *,
    serial: str,
    client_ip: str | None = None,
    user_agent: str | None = None,
    record_scan: bool = True,
) -> FinderPublicProfileResponse:
    """Resolve a physical tag serial to an approved public recovery profile.

    Enforces strict privacy boundaries & immediate scan registration:
    - Neutral response for non-existent, unassigned, disabled or revoked tags (no scan created).
    - Acquires users FOR SHARE BEFORE revalidating pet/tag/assignment and creating
      ScanEvent/Notification/NotificationOutbox records (global order: users -> pets/tags -> outbox).
    - Holds users FOR SHARE through the final commit when recording immediate scans.
    - Explicit allow-list projection (never returns raw ORM pet or user model).
    """
    lookup_hmac = compute_tag_lookup_hmac(serial)

    # 1. Preliminary non-locking tag lookup
    stmt = select(Tag).where(Tag.serial_lookup_hmac == lookup_hmac)
    result = await db.execute(stmt)
    tag = result.scalar_one_or_none()

    if not tag or tag.state != "claimed":
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag is not active or could not be found.",
        )

    # 2. Preliminary active pet assignment lookup
    assign_stmt = select(TagAssignment).where(
        TagAssignment.tag_id == tag.id,
        TagAssignment.unassigned_at.is_(None),
    )
    assign_res = await db.execute(assign_stmt)
    assignment, has_duplicate = _extract_active_assignment(assign_res)
    if has_duplicate:
        logger.warning("Duplicate active assignments detected for tag %s", tag.id)
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag configuration is invalid or suspended.",
        )

    if not assignment:
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag has not yet been assigned to a pet profile.",
        )

    # 3. Preliminary pet lookup (exclude soft-deleted pets)
    pet_stmt = select(Pet).where(Pet.id == assignment.pet_id, Pet.deleted_at.is_(None))
    pet_res = await db.execute(pet_stmt)
    pet = pet_res.scalar_one_or_none()

    if not pet or pet.deleted_at is not None:
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag is not active or could not be found.",
        )

    # 3b. Validate ownership and assignment consistency
    if not await _validate_tag_pet_claim_consistency(tag, pet, assignment):
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag configuration is invalid or suspended.",
        )

    expected_owner_id = pet.owner_id
    expected_pet_id = pet.id
    expected_tag_id = tag.id

    # 4. Load field visibility settings (read-only)
    vis_stmt = select(PetFieldVisibility).where(PetFieldVisibility.pet_id == expected_pet_id)
    vis_res = await db.execute(vis_stmt)
    visibility_map = {r.field_key: r.is_public for r in vis_res.scalars().all()}

    # 5. Acquire owner users FOR SHARE FIRST and verify active account status
    owner_stmt = (
        select(User)
        .where(User.id == expected_owner_id)
        .with_for_update(read=True)
    )
    owner_res = await db.execute(owner_stmt)
    owner = owner_res.scalar_one_or_none()

    if not owner or owner.status != "active":
        await db.rollback()
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag is not active or could not be found.",
        )

    # 6. Post-lock revalidation in global lock order (users -> pets -> tags -> tag_assignments)
    recheck_pet_stmt = select(Pet).where(
        Pet.id == expected_pet_id,
        Pet.owner_id == owner.id,
        Pet.deleted_at.is_(None),
    )
    if record_scan:
        recheck_pet_stmt = recheck_pet_stmt.with_for_update(read=True)
    pet = (await db.execute(recheck_pet_stmt)).scalar_one_or_none()
    if not pet or pet.deleted_at is not None:
        await db.rollback()
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag is not active or could not be found.",
        )

    recheck_tag_stmt = select(Tag).where(
        Tag.id == expected_tag_id,
        Tag.state == "claimed",
    )
    if record_scan:
        recheck_tag_stmt = recheck_tag_stmt.with_for_update(read=True)
    tag = (await db.execute(recheck_tag_stmt)).scalar_one_or_none()
    if not tag or tag.state != "claimed":
        await db.rollback()
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag is not active or could not be found.",
        )

    recheck_assign_stmt = select(TagAssignment).where(
        TagAssignment.tag_id == tag.id,
        TagAssignment.unassigned_at.is_(None),
    )
    if record_scan:
        recheck_assign_stmt = recheck_assign_stmt.with_for_update(read=True)
    recheck_assign_res = await db.execute(recheck_assign_stmt)
    assignment, has_duplicate = _extract_active_assignment(recheck_assign_res)
    if (
        has_duplicate
        or not assignment
        or assignment.pet_id != pet.id
        or not await _validate_tag_pet_claim_consistency(tag, pet, assignment)
    ):
        await db.rollback()
        return FinderPublicProfileResponse(
            valid=False,
            serial=serial,
            message="This tag is not active or could not be found.",
        )

    # Project allowed public fields from post-lock pet state
    public_details: dict[str, str] = {}
    for field_name in ALLOWED_PUBLIC_PROJECTION_FIELDS:
        if visibility_map.get(field_name, False):
            val = getattr(pet, field_name, None)
            if val:
                public_details[field_name] = str(val)

    # Recovery contacts: strictly return verified owner contacts with active disclosure consent.
    primary_phone: str | None = None
    tel_url: str | None = None
    whatsapp_url: str | None = None

    if owner.phone_verified_at and owner.phone_number and owner.public_disclosure_acknowledged_at:
        primary_phone = owner.phone_number
        tel_url = generate_tel_url(owner.phone_number)
        whatsapp_url = generate_whatsapp_url(owner.phone_number, pet_name=pet.name)

    # Capture response fields from live ORM instances before commit/rollback expires attributes
    response_serial = tag.display_serial
    response_pet_name = pet.name
    response_species = pet.species
    response_breed = pet.breed if visibility_map.get("breed", True) else None
    response_photo_url = pet.photo_url
    response_status = pet.status
    response_lost_message = pet.lost_message if pet.status == "lost" else None

    # 7. IMMEDIATE SCAN EVENT & OWNER NOTIFICATION CREATION (under users FOR SHARE lock)
    scan_id: uuid.UUID | None = None
    if record_scan:
        now = datetime.now(UTC)
        ip_hash = hmac_identifier(client_ip) if client_ip else None
        ua_hash = hmac_identifier(user_agent) if user_agent else None

        try:
            scan = ScanEvent(
                id=uuid.uuid4(),
                tag_id=tag.id,
                pet_id=pet.id,
                location_provenance="none",
                coarse_area="Location not shared",
                generalized_latitude=None,
                generalized_longitude=None,
                uncertainty_radius_meters=None,
                location_consent_status="not_requested",
                disclosure_version="v1.0",
                location_consent_at=None,
                ip_hash=ip_hash,
                user_agent_hash=ua_hash,
                created_at=now,
            )
            db.add(scan)
            await db.flush()

            await create_scan_notification_and_outbox(
                db,
                scan=scan,
                pet=pet,
                tag=tag,
                owner=owner,
                dashboard_url=f"{settings.FRONTEND_BASE_URL}/dashboard",
            )

            await db.commit()
            scan_id = scan.id
        except Exception:
            await db.rollback()
            raise

        logger.info(
            "Immediate scan registered for tag %s (pet %s). Scan ID: %s",
            response_serial,
            response_pet_name,
            scan_id,
        )
    else:
        await db.rollback()

    return FinderPublicProfileResponse(
        valid=True,
        serial=response_serial,
        scan_id=scan_id,
        pet_name=response_pet_name,
        species=response_species,
        breed=response_breed,
        photo_url=response_photo_url,
        status=response_status,
        lost_message=response_lost_message,
        primary_phone=primary_phone,
        tel_url=tel_url,
        whatsapp_url=whatsapp_url,
        public_details=public_details,
    )


async def record_finder_scan(
    db: AsyncSession,
    *,
    serial: str,
    request: FinderScanRecordRequest,
    client_ip: str,
    user_agent: str | None,
) -> FinderScanRecordResponse:
    """Update or record a scan event from the finder interface.

    Concurrency & privacy rules:
    - Performs non-locking preliminary validation and external geocoding BEFORE
      acquiring database row locks.
    - Begins the protected transaction by acquiring users FOR SHARE first, then
      revalidates owner, pet (non-deleted), tag (claimed), and active assignment.
    - Rejects neutrally if ownership/pet/tag/assignment changed during geocoding.
    - Never stores raw GPS coordinates or raw IP addresses.
    """
    lookup_hmac = compute_tag_lookup_hmac(serial)

    # 1. Preliminary non-locking validation to identify expected tag, pet, and owner
    tag_res = await db.execute(select(Tag).where(Tag.serial_lookup_hmac == lookup_hmac))
    prelim_tag = tag_res.scalar_one_or_none()
    if not prelim_tag or prelim_tag.state != "claimed":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not active",
        )

    assign_res = await db.execute(
        select(TagAssignment).where(
            TagAssignment.tag_id == prelim_tag.id,
            TagAssignment.unassigned_at.is_(None),
        )
    )
    prelim_assign, prelim_dup = _extract_active_assignment(assign_res)
    if prelim_dup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not active",
        )
    if not prelim_assign:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tag is not assigned to any pet",
        )

    prelim_pet = (
        await db.execute(
            select(Pet).where(Pet.id == prelim_assign.pet_id, Pet.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if (
        not prelim_pet
        or prelim_pet.deleted_at is not None
        or not await _validate_tag_pet_claim_consistency(
            prelim_tag, prelim_pet, prelim_assign
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not active",
        )

    expected_tag_id = prelim_tag.id
    expected_pet_id = prelim_pet.id
    expected_owner_id = prelim_pet.owner_id

    prelim_owner_status = (
        await db.execute(select(User.status).where(User.id == expected_owner_id))
    ).scalar_one_or_none()
    if prelim_owner_status != "active":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not active",
        )

    # Preliminary idempotency check before external geocoding
    if request.idempotency_key:
        idem_res = await db.execute(
            select(ScanEvent).where(ScanEvent.idempotency_key == request.idempotency_key)
        )
        if idem_res.scalar_one_or_none():
            return FinderScanRecordResponse(
                recorded=True,
                message="Scan event already recorded (idempotent duplicate)",
            )

    # End read-only snapshot cleanly before external geocoding network call
    await db.rollback()

    # 2. External geocoding & coordinate generalization BEFORE acquiring DB row locks
    gen_lat: float | None = None
    gen_lon: float | None = None
    radius_meters: int | None = None
    coarse_label: str | None = None
    provenance: str = "none"

    if request.location_consent == "granted":
        if request.latitude is not None and request.longitude is not None:
            gen_lat, gen_lon, radius_meters = generalize_coordinates(
                raw_lat=request.latitude,
                raw_lon=request.longitude,
                device_accuracy_meters=request.accuracy_meters or 0.0,
            )
            if request.approximate_area:
                coarse_label = f"{request.approximate_area} (approx. 5 km area)"
            else:
                coarse_label = await reverse_geocode_coarse_area(
                    gen_lat,
                    gen_lon,
                    api_key=settings.GOOGLE_MAPS_GEOCODING_API_KEY,
                )
            provenance = "gps"
        elif request.approximate_area:
            coarse_label = request.approximate_area
            radius_meters = 5000
            provenance = "gps"
        else:
            coarse_label = "Location not shared"
            provenance = "none"
    else:
        coarse_label = "Location not shared"
        provenance = "none"

    # 3. Begin protected transaction: acquire users FOR SHARE FIRST
    owner = (
        await db.execute(
            select(User)
            .where(User.id == expected_owner_id)
            .with_for_update(read=True)
        )
    ).scalar_one_or_none()
    if not owner or owner.status != "active":
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not active",
        )

    # 4. Revalidate pet, tag, and active assignment under lock (global order: users -> pets -> tags -> assignments)
    pet = (
        await db.execute(
            select(Pet)
            .where(
                Pet.id == expected_pet_id,
                Pet.owner_id == owner.id,
                Pet.deleted_at.is_(None),
            )
            .with_for_update(read=True)
        )
    ).scalar_one_or_none()
    if not pet or pet.deleted_at is not None:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not active",
        )

    tag = (
        await db.execute(
            select(Tag)
            .where(Tag.id == expected_tag_id, Tag.state == "claimed")
            .with_for_update(read=True)
        )
    ).scalar_one_or_none()
    if not tag or tag.state != "claimed":
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not active",
        )

    recheck_assign_res = await db.execute(
        select(TagAssignment)
        .where(
            TagAssignment.tag_id == tag.id,
            TagAssignment.unassigned_at.is_(None),
        )
        .with_for_update(read=True)
    )
    assignment, has_dup = _extract_active_assignment(recheck_assign_res)
    if (
        has_dup
        or not assignment
        or assignment.pet_id != pet.id
        or not await _validate_tag_pet_claim_consistency(tag, pet, assignment)
    ):
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found or not active",
        )

    # Re-check idempotency inside locked transaction
    if request.idempotency_key:
        idem_res = await db.execute(
            select(ScanEvent).where(ScanEvent.idempotency_key == request.idempotency_key)
        )
        if idem_res.scalar_one_or_none():
            await db.rollback()
            return FinderScanRecordResponse(
                recorded=True,
                message="Scan event already recorded (idempotent duplicate)",
            )

    now = datetime.now(UTC)

    # 5. Locate existing immediate scan (must belong to both validated tag and pet)
    scan: ScanEvent | None = None
    if request.scan_id:
        scan_stmt = select(ScanEvent).where(
            ScanEvent.id == request.scan_id,
            ScanEvent.tag_id == tag.id,
            ScanEvent.pet_id == pet.id,
        )
        scan = (await db.execute(scan_stmt)).scalar_one_or_none()

    if not scan:
        recent_cutoff = datetime.now(UTC) - timedelta(minutes=2)
        recent_stmt = (
            select(ScanEvent)
            .where(
                ScanEvent.tag_id == tag.id,
                ScanEvent.pet_id == pet.id,
                ScanEvent.location_consent_status == "not_requested",
                ScanEvent.created_at >= recent_cutoff,
            )
            .order_by(ScanEvent.created_at.desc())
            .limit(1)
        )
        scan = (await db.execute(recent_stmt)).scalar_one_or_none()

    try:
        if scan is not None:
            scan.location_provenance = provenance
            scan.coarse_area = coarse_label
            scan.generalized_latitude = gen_lat
            scan.generalized_longitude = gen_lon
            scan.uncertainty_radius_meters = radius_meters
            scan.location_consent_status = request.location_consent
            scan.location_consent_at = now if request.location_consent == "granted" else None
            if client_ip:
                scan.ip_hash = hmac_identifier(client_ip)
            if user_agent:
                scan.user_agent_hash = hmac_identifier(user_agent)
            if request.idempotency_key:
                scan.idempotency_key = request.idempotency_key

            if provenance == "gps":
                notif_stmt = select(Notification).where(Notification.scan_event_id == scan.id)
                notif = (await db.execute(notif_stmt)).scalar_one_or_none()
                if notif:
                    notif.coarse_location = coarse_label
                    notif.location_shared = True
                    if coarse_label and pet:
                        notif.message = f"Someone checked {pet.name}'s tag near {coarse_label}."

            await db.commit()

            logger.info(
                "Updated existing scan %s for tag %s: Provenance=%s, Area=%s",
                scan.id,
                tag.display_serial,
                provenance,
                coarse_label or "Location not shared",
            )

            return FinderScanRecordResponse(
                recorded=True,
                message="Scan event successfully updated with location preference",
            )

        ip_hash = hmac_identifier(client_ip)
        ua_hash = hmac_identifier(user_agent) if user_agent else None

        new_scan = ScanEvent(
            id=uuid.uuid4(),
            tag_id=tag.id,
            pet_id=pet.id,
            location_provenance=provenance,
            coarse_area=coarse_label,
            generalized_latitude=gen_lat,
            generalized_longitude=gen_lon,
            uncertainty_radius_meters=radius_meters,
            location_consent_status=request.location_consent,
            disclosure_version="v1.0",
            location_consent_at=now if request.location_consent == "granted" else None,
            ip_hash=ip_hash,
            user_agent_hash=ua_hash,
            idempotency_key=request.idempotency_key,
            created_at=now,
        )
        db.add(new_scan)
        await db.flush()

        await create_scan_notification_and_outbox(
            db,
            scan=new_scan,
            pet=pet,
            tag=tag,
            owner=owner,
            dashboard_url=f"{settings.FRONTEND_BASE_URL}/dashboard",
        )

        await db.commit()
    except Exception:
        await db.rollback()
        raise

    logger.info(
        "Tag %s fallback scan created. Pet ID: %s, Provenance: %s, Area: %s",
        tag.display_serial,
        assignment.pet_id,
        provenance,
        coarse_label or "Location not shared",
    )

    return FinderScanRecordResponse(
        recorded=True,
        message="Scan event successfully recorded",
    )


async def list_owner_scans(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> list[OwnerScanEventResponse]:
    """List recent scan events for all pets owned by the authenticated owner with pagination."""
    stmt = (
        select(ScanEvent, Pet.name)
        .join(Pet, Pet.id == ScanEvent.pet_id)
        .where(Pet.owner_id == owner_id)
        .order_by(ScanEvent.created_at.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 100)))
    )
    result = await db.execute(stmt)
    rows = result.all()

    return [
        OwnerScanEventResponse(
            id=scan.id,
            tag_id=scan.tag_id,
            pet_id=scan.pet_id,
            pet_name=pet_name,
            location_provenance=scan.location_provenance,
            coarse_area=scan.coarse_area,
            generalized_latitude=scan.generalized_latitude,
            generalized_longitude=scan.generalized_longitude,
            uncertainty_radius_meters=scan.uncertainty_radius_meters,
            location_consent_status=scan.location_consent_status,
            created_at=scan.created_at,
        )
        for scan, pet_name in rows
    ]
