"""Service layer for assembling the authenticated user's personal data export."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.account.schemas import (
    ExportedAccountProfile,
    ExportedCart,
    ExportedCartItem,
    ExportedConsentRecord,
    ExportedMediaMetadata,
    ExportedNotification,
    ExportedNotificationDelivery,
    ExportedOAuthIdentity,
    ExportedOrder,
    ExportedOrderItem,
    ExportedPayment,
    ExportedPetRecord,
    ExportedScanEvent,
    ExportedTagAssignment,
    ExportedTagClaim,
    UserDataExportResponse,
)
from app.modules.auth.models import ConsentRecord, User
from app.modules.commerce.models import Cart, Order
from app.modules.finder.models import ScanEvent
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.pets.models import Pet
from app.modules.storage.provider import LocalStorageProvider, get_storage_provider
from app.modules.tags.models import Tag, TagAssignment, TagClaim


def _inspect_media_metadata(photo_url: str | None) -> ExportedMediaMetadata:
    """Inspect safe metadata for a pet photo without loading binary payloads or escaping storage."""
    storage = get_storage_provider()
    backend_name = type(storage).__name__
    if not photo_url:
        return ExportedMediaMetadata(
            photo_url=None,
            storage_backend=backend_name,
            accessible_via_authorized_endpoint=False,
        )

    local_present: bool | None = None
    file_size: int | None = None
    if isinstance(storage, LocalStorageProvider) and photo_url.startswith(f"{storage.base_url}/"):
        rel_key = photo_url[len(storage.base_url) + 1 :]
        safe_base = storage.base_dir.resolve()
        candidate = (storage.base_dir / rel_key).resolve()
        # Strict path traversal check
        if str(candidate).startswith(str(safe_base)) and candidate.is_file():
            local_present = True
            file_size = candidate.stat().st_size
        else:
            local_present = False

    return ExportedMediaMetadata(
        photo_url=photo_url,
        storage_backend=backend_name,
        accessible_via_authorized_endpoint=photo_url.startswith("/uploads/"),
        local_file_present=local_present,
        file_size_bytes=file_size,
    )


async def build_user_data_export(
    db: AsyncSession, *, user_id: uuid.UUID
) -> UserDataExportResponse:
    """Assemble all user-owned personal data with explicit field selection and zero N+1 queries.

    Excludes all password hashes, OTP/reset/session tokens, IP/UA hashes, raw webhook
    payloads, payment credentials, and other users' records.
    """
    # 1. Account & OAuth identities
    user_stmt = (
        select(User)
        .options(selectinload(User.oauth_identities))
        .where(User.id == user_id)
    )
    user = (await db.execute(user_stmt)).scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Account not found.",
        )

    account = ExportedAccountProfile(
        user_id=user.id,
        email=user.email,
        status=user.status,
        email_verified_at=user.email_verified_at,
        phone_number=user.phone_number,
        phone_verified_at=user.phone_verified_at,
        is_whatsapp_enabled=user.is_whatsapp_enabled,
        sms_alerts_enabled=user.sms_alerts_enabled,
        sms_alerts_enabled_at=user.sms_alerts_enabled_at,
        whatsapp_alerts_enabled=user.whatsapp_alerts_enabled,
        whatsapp_alerts_enabled_at=user.whatsapp_alerts_enabled_at,
        public_disclosure_acknowledged_at=user.public_disclosure_acknowledged_at,
        has_password=user.hashed_password is not None,
        linked_oauth_providers=[
            ExportedOAuthIdentity(
                provider=ident.provider,
                email=ident.email,
                email_verified=ident.email_verified,
                created_at=ident.created_at,
            )
            for ident in user.oauth_identities
        ],
        created_at=user.created_at,
        updated_at=user.updated_at,
    )

    # 2. Consent records
    consent_stmt = (
        select(ConsentRecord)
        .where(ConsentRecord.user_id == user_id)
        .order_by(ConsentRecord.occurred_at.desc())
    )
    consents = [
        ExportedConsentRecord(
            id=c.id,
            purpose=c.purpose,
            policy_version=c.policy_version,
            decision=c.decision,
            occurred_at=c.occurred_at,
            metadata=c.metadata_json,
        )
        for c in (await db.execute(consent_stmt)).scalars().all()
    ]

    # 3. Pets (including soft-deleted pets) + field visibility + media metadata
    pets_stmt = (
        select(Pet)
        .options(selectinload(Pet.field_visibilities))
        .where(Pet.owner_id == user_id)
        .order_by(Pet.created_at.desc())
    )
    pet_rows = list((await db.execute(pets_stmt)).scalars().all())
    pet_ids = [p.id for p in pet_rows]

    pets = [
        ExportedPetRecord(
            id=p.id,
            name=p.name,
            species=p.species,
            breed=p.breed,
            age_display=p.age_display,
            gender=p.gender,
            coat_colour=p.coat_colour,
            medical_information=p.medical_information,
            care_instructions=p.care_instructions,
            temperament=p.temperament,
            feeding_warnings=p.feeding_warnings,
            collar_colour=p.collar_colour,
            distinguishing_features=p.distinguishing_features,
            responds_to_names=p.responds_to_names,
            status=p.status,
            lost_message=p.lost_message,
            photo_url=p.photo_url,
            media=_inspect_media_metadata(p.photo_url),
            visibility_settings={v.field_key: v.is_public for v in p.field_visibilities},
            is_deleted=p.deleted_at is not None,
            deleted_at=p.deleted_at,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in pet_rows
    ]

    # 4. Smart tag claims & assignment history (strictly excluding PIN hashes & HMAC secrets)
    claims_stmt = (
        select(TagClaim, Tag.display_serial, Tag.state)
        .join(Tag, Tag.id == TagClaim.tag_id)
        .where(TagClaim.owner_user_id == user_id)
        .order_by(TagClaim.claimed_at.desc())
    )
    smart_tags = [
        ExportedTagClaim(
            claim_id=claim.id,
            tag_id=claim.tag_id,
            display_serial=serial,
            tag_state=tag_state,
            claim_status=claim.claim_status,
            claimed_at=claim.claimed_at,
            released_at=claim.released_at,
        )
        for claim, serial, tag_state in (await db.execute(claims_stmt)).all()
    ]

    assign_stmt = (
        select(TagAssignment)
        .where(TagAssignment.assigned_by_user_id == user_id)
        .order_by(TagAssignment.assigned_at.desc())
    )
    tag_assignments = [
        ExportedTagAssignment(
            assignment_id=a.id,
            tag_id=a.tag_id,
            pet_id=a.pet_id,
            assigned_at=a.assigned_at,
            unassigned_at=a.unassigned_at,
        )
        for a in (await db.execute(assign_stmt)).scalars().all()
    ]

    # 5. Recovery scan history for user's own pets (generalized location only; no IP/UA hashes)
    recovery_scans: list[ExportedScanEvent] = []
    if pet_ids:
        scans_stmt = (
            select(ScanEvent)
            .where(ScanEvent.pet_id.in_(pet_ids))
            .order_by(ScanEvent.created_at.desc())
        )
        recovery_scans = [
            ExportedScanEvent(
                id=s.id,
                pet_id=s.pet_id,
                tag_id=s.tag_id,
                location_provenance=s.location_provenance,
                coarse_area=s.coarse_area,
                generalized_latitude=s.generalized_latitude,
                generalized_longitude=s.generalized_longitude,
                uncertainty_radius_meters=s.uncertainty_radius_meters,
                location_consent_status=s.location_consent_status,
                disclosure_version=s.disclosure_version,
                location_consent_at=s.location_consent_at,
                created_at=s.created_at,
            )
            for s in (await db.execute(scans_stmt)).scalars().all()
        ]

    # 6. Notifications & delivery statuses
    notif_stmt = (
        select(Notification)
        .where(Notification.owner_id == user_id)
        .order_by(Notification.created_at.desc())
    )
    notifications = [
        ExportedNotification(
            id=n.id,
            pet_id=n.pet_id,
            tag_id=n.tag_id,
            scan_event_id=n.scan_event_id,
            title=n.title,
            message=n.message,
            coarse_location=n.coarse_location,
            location_shared=n.location_shared,
            is_read=n.is_read,
            read_at=n.read_at,
            created_at=n.created_at,
        )
        for n in (await db.execute(notif_stmt)).scalars().all()
    ]

    outbox_stmt = (
        select(NotificationOutbox)
        .where(NotificationOutbox.owner_id == user_id)
        .order_by(NotificationOutbox.created_at.desc())
    )
    notification_deliveries = [
        ExportedNotificationDelivery(
            id=ob.id,
            scan_event_id=ob.scan_event_id,
            notification_type=ob.notification_type,
            recipient=ob.recipient,
            status=ob.status,
            attempts=ob.attempts,
            created_at=ob.created_at,
            sent_at=ob.sent_at,
            delivered_at=ob.delivered_at,
        )
        for ob in (await db.execute(outbox_stmt)).scalars().all()
    ]

    # 7. Commerce carts, orders, payments & shipping addresses
    carts_stmt = (
        select(Cart)
        .options(selectinload(Cart.items))
        .where(Cart.user_id == user_id)
        .order_by(Cart.created_at.desc())
    )
    carts = [
        ExportedCart(
            id=c.id,
            status=c.status,
            items=[
                ExportedCartItem(
                    id=ci.id,
                    product_variant_id=ci.product_variant_id,
                    quantity=ci.quantity,
                    created_at=ci.created_at,
                )
                for ci in c.items
            ],
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in (await db.execute(carts_stmt)).scalars().all()
    ]

    orders_stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payments))
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
    )
    order_rows = list((await db.execute(orders_stmt)).scalars().all())
    orders = [
        ExportedOrder(
            id=o.id,
            order_number=o.order_number,
            order_status=o.order_status,
            payment_status=o.payment_status,
            subtotal_minor_units=o.subtotal_minor_units,
            shipping_minor_units=o.shipping_minor_units,
            discount_minor_units=o.discount_minor_units,
            tax_minor_units=o.tax_minor_units,
            total_minor_units=o.total_minor_units,
            currency=o.currency,
            shipping_address=dict(o.shipping_address_snapshot or {}),
            items=[
                ExportedOrderItem(
                    id=oi.id,
                    product_id=oi.product_id,
                    product_variant_id=oi.product_variant_id,
                    product_name_snapshot=oi.product_name_snapshot,
                    sku_snapshot=oi.sku_snapshot,
                    selected_size=oi.selected_size,
                    selected_colour=oi.selected_colour,
                    quantity=oi.quantity,
                    unit_price_minor_units=oi.unit_price_minor_units,
                    total_minor_units=oi.total_minor_units,
                )
                for oi in o.items
            ],
            payments=[
                ExportedPayment(
                    id=p.id,
                    provider=p.provider,
                    provider_payment_id=p.provider_payment_id,
                    provider_order_id=p.provider_order_id,
                    amount_minor_units=p.amount_minor_units,
                    currency=p.currency,
                    payment_status=p.payment_status,
                    failure_reason_code=p.failure_reason_code,
                    created_at=p.created_at,
                    updated_at=p.updated_at,
                )
                for p in o.payments
            ],
            created_at=o.created_at,
            updated_at=o.updated_at,
        )
        for o in order_rows
    ]

    # Deduplicated shipping addresses from order snapshots
    seen_addrs: list[dict[str, Any]] = []
    for o in order_rows:
        snap = dict(o.shipping_address_snapshot or {})
        if snap and snap not in seen_addrs:
            seen_addrs.append(snap)

    return UserDataExportResponse(
        exported_at=datetime.now(UTC),
        account=account,
        consents=consents,
        pets=pets,
        smart_tags=smart_tags,
        tag_assignments=tag_assignments,
        recovery_scans=recovery_scans,
        notifications=notifications,
        notification_deliveries=notification_deliveries,
        carts=carts,
        orders=orders,
        shipping_addresses=seen_addrs,
    )
