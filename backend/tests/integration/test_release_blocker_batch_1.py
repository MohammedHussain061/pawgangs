"""Release Blocker Batch 1 tests: WhatsApp-only delivery, recovery sequence, Supabase pooler, Maps, storage."""

import base64
import hashlib
import hmac
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.infrastructure.db import prepare_asyncpg_connection
from app.main import app
from app.modules.auth.models import PhoneVerificationChallenge, User
from app.modules.auth.phone_service import (
    request_phone_challenge,
    verify_phone_challenge,
)
from app.modules.email.provider import InMemoryEmailProvider
from app.modules.finder.models import ScanEvent
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import record_finder_scan, resolve_finder_profile
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.notifications.services import process_outbox_queue
from app.modules.pets.models import Pet
from app.modules.sms.provider import (
    InMemorySMSProvider,
    InMemoryWhatsAppProvider,
    LoggingWhatsAppProvider,
    TwilioWhatsAppProvider,
    set_whatsapp_provider,
)
from app.modules.storage.provider import (
    LocalStorageProvider,
    S3StorageProvider,
    StorageUploadError,
)
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.security import compute_tag_lookup_hmac, generate_tag_serial


async def _seed_owner_pet_tag(
    session: AsyncSession,
    *,
    owner_status: str = "active",
    sms_alerts_enabled: bool = False,
    whatsapp_alerts_enabled: bool = True,
    is_whatsapp_enabled: bool = True,
) -> tuple[User, Pet, Tag, str]:
    suffix = uuid.uuid4().hex[:8]
    serial = generate_tag_serial()
    owner = User(
        id=uuid.uuid4(),
        email=f"wa_{suffix}@example.com",
        status=owner_status,
        phone_number="+919876543210",
        phone_verified_at=datetime.now(UTC),
        is_whatsapp_enabled=is_whatsapp_enabled,
        sms_alerts_enabled=sms_alerts_enabled,
        whatsapp_alerts_enabled=whatsapp_alerts_enabled,
        public_disclosure_acknowledged_at=datetime.now(UTC),
    )
    pet = Pet(
        id=uuid.uuid4(),
        owner_id=owner.id,
        name=f"Milo_{suffix}",
        species="dog",
        status="lost",
    )
    tag = Tag(
        id=uuid.uuid4(),
        display_serial=serial,
        serial_lookup_hmac=compute_tag_lookup_hmac(serial),
        state="claimed",
    )
    session.add(owner)
    await session.flush()
    session.add_all([pet, tag])
    await session.flush()
    session.add(
        TagClaim(
            id=uuid.uuid4(),
            tag_id=tag.id,
            owner_user_id=owner.id,
            claim_status="current",
        )
    )
    session.add(
        TagAssignment(
            id=uuid.uuid4(),
            tag_id=tag.id,
            pet_id=pet.id,
            assigned_by_user_id=owner.id,
        )
    )
    await session.commit()
    return owner, pet, tag, serial


# ---------------------------------------------------------------------------
# 1. WhatsApp-Only Notification & Phone OTP Tests
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_whatsapp_enabled_with_sms_disabled_queues_and_dispatches_whatsapp(
    test_engine: AsyncEngine,
) -> None:
    """Owner with whatsapp_alerts_enabled=True and sms_alerts_enabled=False receives WhatsApp alert without SMS."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner, _, tag, serial = await _seed_owner_pet_tag(
            db,
            sms_alerts_enabled=False,
            whatsapp_alerts_enabled=True,
            is_whatsapp_enabled=True,
        )

    async with sf() as db:
        res = await resolve_finder_profile(db, serial=serial, client_ip="203.0.113.10")
        assert res.valid is True
        assert res.scan_id is not None

        # Duplicate scan within 2m throttle must not duplicate outbox rows
        res_dup = await resolve_finder_profile(db, serial=serial, client_ip="203.0.113.10")
        assert res_dup.valid is True

    async with sf() as db:
        outboxes = (
            await db.execute(select(NotificationOutbox).where(NotificationOutbox.tag_id == tag.id))
        ).scalars().all()
        types = [o.notification_type for o in outboxes]
        assert "scan_alert_whatsapp" in types
        assert "scan_alert_sms" not in types
        assert types.count("scan_alert_whatsapp") == 1

        wa_prov = InMemoryWhatsAppProvider()
        sms_prov = InMemorySMSProvider()
        email_prov = InMemoryEmailProvider()
        processed = await process_outbox_queue(
            db,
            email_provider=email_prov,
            sms_provider=sms_prov,
            whatsapp_provider=wa_prov,
            limit=10,
        )
        assert processed >= 1
        assert len(wa_prov.sent_messages) == 1
        assert wa_prov.sent_messages[0]["to_phone"] == owner.phone_number
        assert len(sms_prov.sent_messages) == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_whatsapp_disabled_skips_whatsapp_but_creates_in_app_notification(
    test_engine: AsyncEngine,
) -> None:
    """Owner with whatsapp_alerts_enabled=False still gets in-app Notification but zero WhatsApp outbox rows."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner, _, tag, serial = await _seed_owner_pet_tag(
            db,
            sms_alerts_enabled=False,
            whatsapp_alerts_enabled=False,
            is_whatsapp_enabled=True,
        )

    async with sf() as db:
        res = await resolve_finder_profile(db, serial=serial, client_ip="203.0.113.11")
        assert res.valid is True

    async with sf() as db:
        notifs = (
            await db.execute(select(Notification).where(Notification.owner_id == owner.id))
        ).scalars().all()
        assert len(notifs) == 1

        outboxes = (
            await db.execute(select(NotificationOutbox).where(NotificationOutbox.tag_id == tag.id))
        ).scalars().all()
        assert all(o.notification_type != "scan_alert_whatsapp" for o in outboxes)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_phone_otp_uses_whatsapp_provider_and_keeps_alert_consent_separate(
    test_engine: AsyncEngine,
) -> None:
    """request_phone_challenge dispatches via WhatsAppProvider; verifying phone leaves whatsapp_alerts_enabled=False."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        user = User(
            id=uuid.uuid4(),
            email=f"otp_wa_{uuid.uuid4().hex[:6]}@example.com",
            status="active",
        )
        db.add(user)
        await db.commit()

    wa_prov = InMemoryWhatsAppProvider()
    set_whatsapp_provider(wa_prov)
    try:
        async with sf() as db:
            chal = await request_phone_challenge(
                db,
                user_id=user.id,
                phone_input="+919876543210",
                is_whatsapp_enabled=True,
            )
            assert len(wa_prov.sent_messages) == 1
            assert wa_prov.sent_messages[0]["type"] == "phone_verification_otp"
            otp = wa_prov.sent_messages[0]["otp_code"]

            v_res = await verify_phone_challenge(
                db,
                user_id=user.id,
                challenge_id=chal.challenge_id,
                otp_code=otp,
            )
            assert v_res.verified is True

        async with sf() as check_db:
            u_row = (await check_db.execute(select(User).where(User.id == user.id))).scalar_one()
            assert u_row.phone_verified_at is not None
            assert u_row.whatsapp_alerts_enabled is False
    finally:
        set_whatsapp_provider(LoggingWhatsAppProvider())


@pytest.mark.integration
@pytest.mark.asyncio
async def test_missing_whatsapp_provider_config_fails_safely_with_503_and_revokes_challenge(
    test_engine: AsyncEngine,
) -> None:
    """Unconfigured TwilioWhatsAppProvider returns False for OTP and request_phone_challenge raises 503."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        user = User(
            id=uuid.uuid4(),
            email=f"otp_fail_{uuid.uuid4().hex[:6]}@example.com",
            status="active",
        )
        db.add(user)
        await db.commit()

    unconfigured = TwilioWhatsAppProvider(account_sid="ACtest", auth_token="tok", from_number="whatsapp:+14155238886")
    assert await unconfigured.send_verification_otp(to_phone="+919876543210", challenge_id="c1", otp_code="123456") is False

    set_whatsapp_provider(unconfigured)
    try:
        async with sf() as db:
            with pytest.raises(HTTPException) as exc:
                await request_phone_challenge(
                    db,
                    user_id=user.id,
                    phone_input="+919876543210",
                    is_whatsapp_enabled=True,
                )
            assert exc.value.status_code == 503

        async with sf() as check_db:
            chals = (
                await check_db.execute(
                    select(PhoneVerificationChallenge).where(PhoneVerificationChallenge.user_id == user.id)
                )
            ).scalars().all()
            assert len(chals) == 1
            assert chals[0].consumer_state == "revoked"
    finally:
        set_whatsapp_provider(LoggingWhatsAppProvider())


@pytest.mark.integration
@pytest.mark.asyncio
async def test_twilio_webhook_delivery_transition_and_inactive_suppression(
    test_engine: AsyncEngine,
) -> None:
    """Twilio webhook transitions sent -> delivered; inactive owner outbox is cancelled/redacted."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    msg_sid = f"SM{uuid.uuid4().hex[:16]}"
    async with sf() as db:
        owner, pet, tag, _ = await _seed_owner_pet_tag(db, owner_status="active")
        scan = ScanEvent(id=uuid.uuid4(), tag_id=tag.id, pet_id=pet.id)
        db.add(scan)
        await db.flush()
        out = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=owner.id,
            scan_event_id=scan.id,
            tag_id=tag.id,
            notification_type="scan_alert_whatsapp",
            recipient="+919876543210",
            payload={"pet_name": pet.name},
            status="sent",
            provider_message_id=msg_sid,
            next_attempt_at=datetime.now(UTC),
        )
        # Also seed an inactive owner's pending outbox task
        inactive_owner = User(id=uuid.uuid4(), email=f"inact_{uuid.uuid4().hex[:6]}@example.com", status="pending_deletion")
        db.add(inactive_owner)
        await db.flush()
        out_inact = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=inactive_owner.id,
            scan_event_id=scan.id,
            tag_id=tag.id,
            notification_type="scan_alert_whatsapp",
            recipient="+919999999999",
            payload={"pet_name": "Secret"},
            status="pending",
            next_attempt_at=datetime.now(UTC),
        )
        db.add_all([out, out_inact])
        await db.commit()

    # Inactive owner outbox suppressed & redacted
    async with sf() as db:
        await process_outbox_queue(db, whatsapp_provider=InMemoryWhatsAppProvider(), limit=10)
        cancelled_row = (
            await db.execute(select(NotificationOutbox).where(NotificationOutbox.id == out_inact.id))
        ).scalar_one()
        assert cancelled_row.status == "cancelled"
        assert cancelled_row.recipient == "[redacted]"
        assert cancelled_row.payload == {}

    # Valid Twilio webhook updates sent -> delivered
    callback_url = "https://example.test/api/v1/webhooks/twilio/message-status"
    form_params = {"MessageSid": msg_sid, "MessageStatus": "delivered"}
    auth_token = "test_twilio_secret"
    sig_payload = callback_url + "".join(k + form_params[k] for k in sorted(form_params))
    sig = base64.b64encode(hmac.new(auth_token.encode(), sig_payload.encode(), hashlib.sha1).digest()).decode()

    with (
        patch("app.modules.notifications.webhook_router.settings.TWILIO_AUTH_TOKEN", auth_token),
        patch("app.modules.notifications.webhook_router.settings.TWILIO_STATUS_CALLBACK_URL", callback_url),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.post(
                "/api/v1/webhooks/twilio/message-status",
                data=form_params,
                headers={"X-Twilio-Signature": sig},
            )
            assert resp.status_code == 200
            assert resp.json()["updated"] is True

    async with sf() as check_db:
        delivered_row = (
            await check_db.execute(select(NotificationOutbox).where(NotificationOutbox.id == out.id))
        ).scalar_one()
        assert delivered_row.status == "delivered"
        assert delivered_row.delivered_at is not None


# ---------------------------------------------------------------------------
# 2. Immediate Recovery Sequence Tests
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_immediate_recovery_sequence_updates_scan_without_duplicates_or_stale_reuse(
    test_engine: AsyncEngine,
) -> None:
    """Resolve creates scan+notif first; optional location updates that scan without duplicates; denied scan never reuses stale location."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner, _, _, serial = await _seed_owner_pet_tag(db)

    async with sf() as db:
        resolved = await resolve_finder_profile(db, serial=serial, client_ip="198.51.100.5")
        assert resolved.valid is True
        assert resolved.scan_id is not None

        with patch(
            "app.modules.finder.services.reverse_geocode_coarse_area",
            new=AsyncMock(return_value="Indiranagar, Bengaluru (approx. 5 km area)"),
        ):
            rec = await record_finder_scan(
                db,
                serial=serial,
                request=FinderScanRecordRequest(
                    scan_id=resolved.scan_id,
                    location_consent="granted",
                    latitude=12.9716,
                    longitude=77.5946,
                ),
                client_ip="198.51.100.5",
                user_agent="TestAgent",
            )
            assert rec.recorded is True

    async with sf() as db:
        scans = (await db.execute(select(ScanEvent))).scalars().all()
        notifs = (await db.execute(select(Notification).where(Notification.owner_id == owner.id))).scalars().all()
        assert len(scans) == 1
        assert len(notifs) == 1
        assert scans[0].id == resolved.scan_id
        assert scans[0].location_provenance == "gps"
        assert scans[0].uncertainty_radius_meters is not None and scans[0].uncertainty_radius_meters >= 5000

        # Backdate scan 1 and record a denied scan -> must not reuse stale coordinates
        scans[0].created_at = datetime.now(UTC) - timedelta(minutes=5)
        await db.commit()

        res2 = await resolve_finder_profile(db, serial=serial, client_ip="198.51.100.5")
        assert res2.scan_id is not None and res2.scan_id != resolved.scan_id
        await record_finder_scan(
            db,
            serial=serial,
            request=FinderScanRecordRequest(scan_id=res2.scan_id, location_consent="denied"),
            client_ip="198.51.100.5",
            user_agent="TestAgent",
        )
        s2 = (await db.execute(select(ScanEvent).where(ScanEvent.id == res2.scan_id))).scalar_one()
        assert s2.location_provenance == "none"
        assert s2.generalized_latitude is None
        assert s2.coarse_area == "Location not shared"


# ---------------------------------------------------------------------------
# 3. Supabase Pooler, Maps & Production Config Tests
# ---------------------------------------------------------------------------


def test_supabase_pooler_and_tls_connection_args() -> None:
    """Direct and session modes keep prepared statements; transaction mode sets statement_cache_size=0."""
    direct_url, direct_args = prepare_asyncpg_connection(
        "postgresql+asyncpg://postgres:secret@localhost:5432/furever",
        pool_mode="direct",
    )
    assert "statement_cache_size" not in direct_args
    assert "ssl" not in direct_args
    assert direct_url.endswith("/furever")

    _, session_args = prepare_asyncpg_connection(
        "postgresql+asyncpg://postgres.proj:secret@aws-0-ap-south-1.pooler.supabase.com:5432/postgres",
        pool_mode="session",
    )
    assert "statement_cache_size" not in session_args
    assert "ssl" in session_args

    clean_tx_url, tx_args = prepare_asyncpg_connection(
        "postgresql+asyncpg://postgres.proj:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require",
        pool_mode="transaction",
    )
    assert "sslmode=" not in clean_tx_url
    assert tx_args["statement_cache_size"] == 0
    assert "ssl" in tx_args


@pytest.mark.asyncio
async def test_maps_config_never_exposes_server_key_and_prod_validation_rejects_placeholders() -> None:
    """GET /config/maps returns only browser key; production Settings rejects placeholder geocoding/WhatsApp keys."""
    with (
        patch("app.api.v1.config_router.settings.GOOGLE_MAPS_BROWSER_API_KEY", "browser_test_key"),
        patch("app.api.v1.config_router.settings.GOOGLE_MAPS_GEOCODING_API_KEY", "server_secret_key"),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get("/api/v1/config/maps")
            assert resp.status_code == 200
            body = resp.json()
            assert body == {"maps_browser_key": "browser_test_key"}
            assert "server_secret_key" not in resp.text

    prod_placeholder_cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DATABASE_URL="postgresql+asyncpg://u:p@db.proj.supabase.co:5432/postgres",
        REDIS_URL="rediss://default:p@redis.example.com:6379/0",
        FRONTEND_BASE_URL="https://pawgangs.com",
        ALLOWED_HOSTS=["pawgangs.com"],
        JWT_SIGNING_KEY="prod-jwt-secret-key-at-least-32-characters-long",
        RATE_LIMIT_HMAC_KEY="prod-rl-secret-key-at-least-16",
        OTP_HMAC_KEY="prod-otp-secret-key-at-least-16",
        GOOGLE_MAPS_BROWSER_API_KEY="AIzaRealBrowserKey123",
        GOOGLE_MAPS_GEOCODING_API_KEY="AIzaSyPlaceholder_Server_Geocoding_Key",
        WHATSAPP_PROVIDER="logging",
    )
    issues = prod_placeholder_cfg.production_readiness_issues()
    assert any("GOOGLE_MAPS_GEOCODING_API_KEY" in i for i in issues)
    assert any("WHATSAPP_PROVIDER" in i for i in issues)
    assert any("TWILIO_WHATSAPP_AUTH_CONTENT_SID" in i for i in issues)


# ---------------------------------------------------------------------------
# 4. Storage Correctness Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_s3_stub_upload_fails_explicitly_and_local_storage_writes_to_durable_path(
    tmp_path: Path,
) -> None:
    """Unconfigured S3StorageProvider.upload_file raises StorageUploadError; LocalStorageProvider writes to configured path."""
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    unconfigured_s3 = S3StorageProvider(bucket_name="furever-prod")
    with pytest.raises(StorageUploadError):
        await unconfigured_s3.upload_file(
            content=png_bytes,
            file_key="pets/11111111-1111-1111-1111-111111111111/photo.png",
            content_type="image/png",
        )

    mock_client = MagicMock()
    mock_client.put_object = AsyncMock(return_value={})
    configured_s3 = S3StorageProvider(bucket_name="furever-prod", client=mock_client)
    s3_url = await configured_s3.upload_file(
        content=png_bytes,
        file_key="pets/11111111-1111-1111-1111-111111111111/photo.png",
        content_type="image/png",
    )
    assert s3_url == "https://furever-prod.s3.amazonaws.com/furever-prod/pets/11111111-1111-1111-1111-111111111111/photo.png"
    mock_client.put_object.assert_awaited_once()

    local = LocalStorageProvider(base_dir=tmp_path)
    local_url = await local.upload_file(
        content=png_bytes,
        file_key="pets/11111111-1111-1111-1111-111111111111/photo.png",
        content_type="image/png",
    )
    assert local_url == "/uploads/pets/11111111-1111-1111-1111-111111111111/photo.png"
    assert (tmp_path / "pets/11111111-1111-1111-1111-111111111111/photo.png").read_bytes() == png_bytes
