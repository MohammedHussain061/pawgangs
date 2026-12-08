"""Service layer for persistent in-dashboard notifications and transactional outbox processing."""

import logging
import math
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.auth.models import User
from app.modules.email.provider import EmailProvider, get_email_provider
from app.modules.finder.geospatial import generalize_coordinates
from app.modules.finder.models import ScanEvent
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.notifications.schemas import (
    DeliveryChannelStatus,
    NotificationReadResponse,
    NotificationResponse,
    NotificationUnreadCountResponse,
)
from app.modules.pets.models import Pet
from app.modules.sms.provider import (
    SMSProvider,
    WhatsAppProvider,
    get_sms_provider,
    get_whatsapp_provider,
)
from app.modules.tags.models import Tag

logger = logging.getLogger(__name__)

# Flood protection: at most one external notification cycle per tag per 2-minute window
NOTIFICATION_THROTTLE_WINDOW_SECONDS = 120
# Claim lease for in-flight outbox tasks; exceeds provider HTTP timeouts (10s) so
# crashed workers can be reclaimed without starving healthy dispatches.
PROCESSING_LEASE_SECONDS = 120
MIN_STATIC_MAP_PRIVACY_RADIUS_METERS = 5000


def build_generalized_static_map_url(
    generalized_latitude: float | None,
    generalized_longitude: float | None,
    uncertainty_radius_meters: int | None = None,
) -> str | None:
    """Build a privacy-preserving zoom-12 OSM tile preview URL from generalized (>=5 km) coordinates."""
    if generalized_latitude is None or generalized_longitude is None:
        return None
    enforced_radius = max(
        MIN_STATIC_MAP_PRIVACY_RADIUS_METERS,
        uncertainty_radius_meters or MIN_STATIC_MAP_PRIVACY_RADIUS_METERS,
    )
    gen_lat, gen_lon, _ = generalize_coordinates(
        float(generalized_latitude),
        float(generalized_longitude),
        device_accuracy_meters=float(enforced_radius),
    )
    zoom = 12
    n = 2**zoom
    xtile = max(0, min(n - 1, int((gen_lon + 180.0) / 360.0 * n)))
    lat_clamped = max(-85.0511, min(85.0511, gen_lat))
    lat_rad = math.radians(lat_clamped)
    ytile = max(
        0,
        min(
            n - 1,
            int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n),
        ),
    )
    return f"https://tile.openstreetmap.org/{zoom}/{xtile}/{ytile}.png"


def build_scan_details_url(dashboard_url: str) -> str:
    """Normalize any dashboard/base URL to the active frontend /dashboard/scans route."""
    clean = dashboard_url.rstrip("/")
    if clean.endswith("/dashboard/scans"):
        return clean
    if clean.endswith("/dashboard"):
        return f"{clean}/scans"
    if clean.endswith("/scans"):
        return f"{clean[:-len('/scans')]}/dashboard/scans"
    return f"{clean}/dashboard/scans"


async def create_scan_notification_and_outbox(
    db: AsyncSession,
    *,
    scan: ScanEvent,
    pet: Pet,
    tag: Tag,
    owner: User,
    dashboard_url: str = "http://localhost:3000/dashboard",
) -> tuple[Notification, list[NotificationOutbox]]:
    """Create in-dashboard notification and transactional outbox records within the same transaction.

    Rules:
    - In-dashboard notification is ALWAYS created and persisted immediately.
      Initial state: "Someone checked [Pet]'s tag. Location pending or not shared."
    - Multi-channel delivery: creates outbox entries for Email, SMS (if verified phone),
      and WhatsApp (if verified phone and WhatsApp enabled).
    - Flood protection: At most one external notification cycle is scheduled per tag per 2-minute window.
    - If a scan occurs within the window, the in-dashboard notification is still created, but
      duplicate external flood is suppressed.
    """
    now = datetime.now(UTC)
    location_shared = scan.location_provenance == "gps"
    coarse_loc = scan.coarse_area if location_shared else None

    # 1. Create in-dashboard notification
    title = f"Tag Scanned: {pet.name}"
    if location_shared and coarse_loc:
        message = f"Someone checked {pet.name}'s tag near {coarse_loc}."
    else:
        message = f"Someone checked {pet.name}'s tag. Location pending or not shared."

    in_app_notification = Notification(
        id=uuid.uuid4(),
        owner_id=owner.id,
        pet_id=pet.id,
        tag_id=tag.id,
        scan_event_id=scan.id,
        title=title,
        message=message,
        coarse_location=coarse_loc,
        location_shared=location_shared,
        is_read=False,
        created_at=now,
    )
    db.add(in_app_notification)

    # 2. Check 2-minute throttling window for external notifications
    throttle_cutoff = now - timedelta(seconds=NOTIFICATION_THROTTLE_WINDOW_SECONDS)
    throttle_stmt = (
        select(NotificationOutbox)
        .where(
            NotificationOutbox.tag_id == tag.id,
            NotificationOutbox.created_at >= throttle_cutoff,
        )
        .limit(1)
    )
    throttle_res = await db.execute(throttle_stmt)
    existing_outbox = throttle_res.scalar_one_or_none()

    created_outboxes: list[NotificationOutbox] = []
    if existing_outbox is None:
        scan_time_iso = now.isoformat()
        scan_time_str = now.strftime("%Y-%m-%d %H:%M UTC")

        # Channel 1: Email Outbox (scheduled only when scan-alert email is enabled)
        if settings.SCAN_ALERT_EMAIL_ENABLED:
            email_outbox = NotificationOutbox(
                id=uuid.uuid4(),
                owner_id=owner.id,
                scan_event_id=scan.id,
                tag_id=tag.id,
                notification_type="scan_alert_email",
                recipient=owner.email,
                payload={
                    "pet_name": pet.name,
                    "scan_time": scan_time_iso,
                    "coarse_location": coarse_loc or "Location not shared",
                    "dashboard_url": dashboard_url,
                    "tag_serial": tag.display_serial,
                },
                status="pending",
                attempts=0,
                max_attempts=5,
                next_attempt_at=now,
                created_at=now,
            )
            db.add(email_outbox)
            created_outboxes.append(email_outbox)

        # Channel 2: SMS Outbox (scheduled ONLY if enabled, verified phone AND explicit sms_alerts_enabled)
        if (
            settings.SCAN_ALERT_SMS_ENABLED
            and owner.phone_verified_at
            and owner.phone_number
            and getattr(owner, "sms_alerts_enabled", False)
        ):
            sms_text = (
                f"Furever Alert: Someone just checked {pet.name}'s tag at {scan_time_str}. "
                f"Dashboard: {dashboard_url}"
            )
            sms_outbox = NotificationOutbox(
                id=uuid.uuid4(),
                owner_id=owner.id,
                scan_event_id=scan.id,
                tag_id=tag.id,
                notification_type="scan_alert_sms",
                recipient=owner.phone_number,
                payload={
                    "pet_name": pet.name,
                    "scan_time": scan_time_iso,
                    "dashboard_url": dashboard_url,
                    "tag_serial": tag.display_serial,
                    "message_text": sms_text,
                },
                status="pending",
                attempts=0,
                max_attempts=5,
                next_attempt_at=now,
                created_at=now,
            )
            db.add(sms_outbox)
            created_outboxes.append(sms_outbox)

        # Channel 3: WhatsApp Outbox (independent of SMS; scheduled ONLY if owner has verified phone, is_whatsapp_enabled AND explicit whatsapp_alerts_enabled)
        if (
            owner.phone_verified_at
            and owner.phone_number
            and getattr(owner, "is_whatsapp_enabled", False)
            and getattr(owner, "whatsapp_alerts_enabled", False)
        ):
            approx_area = coarse_loc or "Location not shared"
            scan_details_url = build_scan_details_url(dashboard_url)
            static_map_url = (
                build_generalized_static_map_url(
                    scan.generalized_latitude,
                    scan.generalized_longitude,
                    scan.uncertainty_radius_meters,
                )
                if location_shared
                else None
            )
            wa_text = (
                f"Pawgangs Alert: Someone just checked {pet.name}'s tag at {scan_time_str}.\n"
                f"Approximate area: {approx_area}\n"
                f"View scan details: {scan_details_url}"
            )
            wa_content_vars: dict[str, str] = {
                "1": pet.name,
                "2": scan_time_str,
                "3": approx_area,
                "4": scan_details_url,
            }
            if static_map_url:
                wa_content_vars["5"] = static_map_url
            wa_outbox = NotificationOutbox(
                id=uuid.uuid4(),
                owner_id=owner.id,
                scan_event_id=scan.id,
                tag_id=tag.id,
                notification_type="scan_alert_whatsapp",
                recipient=owner.phone_number,
                payload={
                    "pet_name": pet.name,
                    "scan_time": scan_time_iso,
                    "coarse_location": approx_area,
                    "dashboard_url": scan_details_url,
                    "static_map_url": static_map_url,
                    "tag_serial": tag.display_serial,
                    "message_text": wa_text,
                    "content_variables": wa_content_vars,
                },
                status="pending",
                attempts=0,
                max_attempts=5,
                next_attempt_at=now,
                created_at=now,
            )
            db.add(wa_outbox)
            created_outboxes.append(wa_outbox)

        logger.info(
            "Created %d notification outbox entries for owner %s (pet %s, tag %s)",
            len(created_outboxes),
            owner.email,
            pet.name,
            tag.display_serial,
        )
    else:
        logger.info(
            "Throttling external notification outbox for tag %s (previous notification sent within %ss)",
            tag.display_serial,
            NOTIFICATION_THROTTLE_WINDOW_SECONDS,
        )

    return in_app_notification, created_outboxes


async def list_owner_notifications(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> list[NotificationResponse]:
    """Retrieve in-dashboard notifications for the authenticated owner, newest first with pagination."""
    stmt = (
        select(Notification)
        .where(Notification.owner_id == owner_id)
        .order_by(Notification.created_at.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 100)))
    )
    result = await db.execute(stmt)
    rows = result.scalars().all()

    if not rows:
        return []

    # Map external outbox statuses to delivery channels per scan event
    scan_ids = [n.scan_event_id for n in rows if n.scan_event_id]
    outbox_map: dict[uuid.UUID, list[DeliveryChannelStatus]] = {}
    if scan_ids:
        outbox_stmt = (
            select(NotificationOutbox)
            .where(NotificationOutbox.scan_event_id.in_(scan_ids))
            .order_by(NotificationOutbox.created_at.asc())
        )
        outbox_res = await db.execute(outbox_stmt)
        for ob in outbox_res.scalars().all():
            if ob.scan_event_id not in outbox_map:
                outbox_map[ob.scan_event_id] = []
            channel_name = ob.notification_type.replace("scan_alert_", "") if ob.notification_type else "unknown"
            outbox_map[ob.scan_event_id].append(
                DeliveryChannelStatus(
                    channel=channel_name,
                    status=ob.status,
                    last_error=ob.last_error,
                    sent_at=ob.sent_at,
                    delivered_at=ob.delivered_at,
                    provider_message_id=ob.provider_message_id,
                )
            )

    return [
        NotificationResponse(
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
            delivery_channels=outbox_map.get(n.scan_event_id, []),
        )
        for n in rows
    ]


async def get_owner_unread_count(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
) -> NotificationUnreadCountResponse:
    """Return count of unread notifications for dashboard polling."""
    stmt = (
        select(func.count(Notification.id))
        .where(
            Notification.owner_id == owner_id,
            Notification.is_read.is_(False),
        )
    )
    result = await db.execute(stmt)
    count = result.scalar() or 0
    return NotificationUnreadCountResponse(unread_count=count)


async def mark_notification_as_read(
    db: AsyncSession,
    *,
    notification_id: uuid.UUID,
    owner_id: uuid.UUID,
) -> NotificationReadResponse:
    """Mark a notification as read, enforcing strict owner object-level isolation."""
    stmt = select(Notification).where(
        Notification.id == notification_id,
        Notification.owner_id == owner_id,
    )
    result = await db.execute(stmt)
    notif = result.scalar_one_or_none()

    if not notif:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )

    now = datetime.now(UTC)
    notif.is_read = True
    notif.read_at = now
    await db.commit()

    return NotificationReadResponse(
        id=notif.id,
        is_read=True,
        read_at=now,
    )


async def process_outbox_queue(
    db: AsyncSession,
    *,
    email_provider: EmailProvider | None = None,
    sms_provider: SMSProvider | None = None,
    whatsapp_provider: WhatsAppProvider | None = None,
    limit: int = 20,
) -> int:
    """Process pending notification outbox events with exponential backoff retries.

    Routes by notification_type:
    - scan_alert_email -> EmailProvider
    - scan_alert_sms -> SMSProvider
    - scan_alert_whatsapp -> WhatsAppProvider

    Channel isolation: Failure in one channel/task does not abort other tasks.
    Returns the number of successfully delivered tasks.
    """
    if email_provider is None:
        email_provider = get_email_provider()
    if sms_provider is None:
        sms_provider = get_sms_provider()
    if whatsapp_provider is None:
        whatsapp_provider = get_whatsapp_provider()

    now = datetime.now(UTC)
    claim_until = now + timedelta(seconds=PROCESSING_LEASE_SECONDS)
    stmt = (
        select(NotificationOutbox)
        .where(
            or_(
                NotificationOutbox.status == "pending",
                and_(
                    NotificationOutbox.status == "processing",
                    NotificationOutbox.next_attempt_at <= now,
                ),
            ),
            NotificationOutbox.next_attempt_at <= now,
        )
        .order_by(NotificationOutbox.created_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    res = await db.execute(stmt)
    tasks = list(res.scalars().all())
    if not tasks:
        return 0

    # Short claim transaction: mark tasks 'processing' and release outbox row locks
    # before acquiring per-owner FOR SHARE locks. This guarantees consistent lock
    # ordering (users -> notification_outbox) with future account deactivation and
    # prevents AB-BA deadlocks across concurrent transactions.
    for task in tasks:
        task.status = "processing"
        task.next_attempt_at = claim_until
    await db.commit()

    processed_count = 0

    for task in tasks:
        task_id = task.id
        owner_id = task.owner_id

        # Acquire a shared lock on the owner row FIRST, then recheck User.status.
        # Held only for this single task's provider call and outcome persistence.
        owner_status_res = await db.execute(
            select(User.status)
            .where(User.id == owner_id)
            .with_for_update(read=True)
        )
        owner_status = owner_status_res.scalar_one_or_none()
        if owner_status != "active":
            task.status = "cancelled"
            task.last_error = "Cancelled: owner account is missing or not active"
            task.recipient = "[redacted]"
            task.payload = {}
            logger.warning(
                "Cancelled outbox task %s because owner account is missing or inactive",
                task_id,
            )
            try:
                await db.commit()
            except SQLAlchemyError:
                await db.rollback()
            continue

        task.attempts += 1
        payload = task.payload
        notif_type = task.notification_type or "scan_alert_email"
        dispatched_successfully = False
        try:
            success = False
            if notif_type == "scan_alert_email":
                if not settings.SCAN_ALERT_EMAIL_ENABLED:
                    task.status = "cancelled"
                    task.last_error = "Cancelled: scan_alert_email channel disabled by configuration"
                    task.recipient = "[redacted]"
                    task.payload = {}
                    try:
                        await db.commit()
                    except SQLAlchemyError:
                        await db.rollback()
                    continue
                success = await email_provider.send_scan_alert_email(
                    to_email=task.recipient,
                    pet_name=payload.get("pet_name", "your pet"),
                    scan_time=payload.get("scan_time", now.isoformat()),
                    coarse_location=payload.get("coarse_location"),
                    dashboard_url=payload.get("dashboard_url", "http://localhost:3000/dashboard"),
                )
            elif notif_type == "scan_alert_sms":
                if not settings.SCAN_ALERT_SMS_ENABLED:
                    task.status = "cancelled"
                    task.last_error = "Cancelled: scan_alert_sms channel disabled by configuration"
                    task.recipient = "[redacted]"
                    task.payload = {}
                    try:
                        await db.commit()
                    except SQLAlchemyError:
                        await db.rollback()
                    continue
                msg = payload.get("message_text") or (
                    f"Furever Alert: Someone just checked {payload.get('pet_name', 'your pet')}'s tag. "
                    f"Dashboard: {payload.get('dashboard_url', 'http://localhost:3000/dashboard')}"
                )
                success = await sms_provider.send_scan_alert_sms(
                    to_phone=task.recipient,
                    message=msg,
                )
            elif notif_type == "scan_alert_whatsapp":
                msg = payload.get("message_text") or (
                    f"Furever Alert: Someone just checked {payload.get('pet_name', 'your pet')}'s tag. "
                    f"Dashboard: {payload.get('dashboard_url', 'http://localhost:3000/dashboard')}"
                )
                content_vars = payload.get("content_variables")
                success = await whatsapp_provider.send_scan_alert_whatsapp(
                    to_phone=task.recipient,
                    message=msg,
                    content_variables=content_vars,
                    media_url=payload.get("static_map_url"),
                )
            else:
                logger.warning("Unsupported notification_type %s for outbox %s", notif_type, task_id)
                _handle_failure(task, f"Unsupported notification_type: {notif_type}")
                try:
                    await db.commit()
                except SQLAlchemyError:
                    await db.rollback()
                continue

            if success:
                task.status = "sent"
                task.sent_at = datetime.now(UTC)
                task.last_error = None
                prov = (
                    sms_provider
                    if notif_type == "scan_alert_sms"
                    else (whatsapp_provider if notif_type == "scan_alert_whatsapp" else None)
                )
                msg_sid = getattr(prov, "last_message_sid", None)
                if msg_sid:
                    task.provider_message_id = msg_sid
                    task.payload = {**payload, "provider_message_id": msg_sid}
                dispatched_successfully = True
            else:
                provider_name = "Email" if notif_type == "scan_alert_email" else notif_type
                _handle_failure(task, f"{provider_name} provider returned False")
        except Exception as exc:  # noqa: BLE001
            _handle_failure(task, str(exc))

        try:
            await db.commit()
            if dispatched_successfully:
                processed_count += 1
        except SQLAlchemyError:
            await db.rollback()
            logger.error(
                "Failed to persist outbox outcome for task %s; processing lease expires at %s",
                task_id,
                claim_until.isoformat(),
            )

    return processed_count


def _handle_failure(task: NotificationOutbox, error_msg: str) -> None:
    """Apply exponential backoff or mark task failed."""
    task.last_error = error_msg[:500]
    if task.attempts >= task.max_attempts:
        task.status = "failed"
        logger.error(
            "Notification outbox task %s permanently failed after %d attempts: %s",
            task.id,
            task.attempts,
            error_msg,
        )
    else:
        # Exponential backoff: 30s * 2^(attempts-1)
        delay_seconds = 30 * (2 ** (task.attempts - 1))
        task.status = "pending"
        task.next_attempt_at = datetime.now(UTC) + timedelta(seconds=delay_seconds)
        logger.warning(
            "Notification outbox task %s failed (attempt %d/%d). Retrying in %ds: %s",
            task.id,
            task.attempts,
            task.max_attempts,
            delay_seconds,
            error_msg,
        )
