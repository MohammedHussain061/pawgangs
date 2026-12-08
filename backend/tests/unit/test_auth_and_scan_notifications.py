"""Unit tests for registration/forgot-password OTP workflows and WhatsApp static-map scan alerts."""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from httpx import Response

from app.modules.auth.models import PasswordResetChallenge, User
from app.modules.auth.security import async_hash_password, async_verify_password
from app.modules.auth.services import (
    GENERIC_FORGOT_PASSWORD_MESSAGE,
    _compute_pw_reset_otp_hash,
    request_password_reset_otp,
    reset_password_with_otp,
    verify_password_reset_otp,
)
from app.modules.email.provider import (
    InMemoryEmailProvider,
    LoggingEmailProvider,
    set_email_provider,
)
from app.modules.finder.geospatial import (
    MIN_UNCERTAINTY_RADIUS_METERS,
    generalize_coordinates,
    haversine_distance_meters,
)
from app.modules.finder.models import ScanEvent
from app.modules.notifications.services import (
    build_generalized_static_map_url,
    build_scan_details_url,
    create_scan_notification_and_outbox,
    process_outbox_queue,
)
from app.modules.pets.models import Pet
from app.modules.sms.provider import (
    InMemorySMSProvider,
    InMemoryWhatsAppProvider,
    TwilioWhatsAppProvider,
)
from app.modules.tags.models import Tag


@pytest.mark.asyncio
async def test_forgot_password_otp_enumeration_and_cooldown_defenses() -> None:
    """Forgot-password OTP uses generic responses for unknown/OAuth/pending users and enforces cooldown."""
    mem_email = InMemoryEmailProvider()
    set_email_provider(mem_email)
    try:
        mock_db = AsyncMock()
        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]
        mock_redis.set.return_value = True  # Cooldown acquired

        # 1. Unknown email -> generic response, no email sent
        res_not_found = MagicMock()
        res_not_found.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = res_not_found

        out1 = await request_password_reset_otp(
            mock_db, mock_redis, email="missing@example.com", client_ip="1.2.3.4"
        )
        assert out1["message"] == GENERIC_FORGOT_PASSWORD_MESSAGE
        assert len(mem_email.sent_reset_otps) == 0

        # 2. OAuth-only account (hashed_password is None) -> suppressed
        oauth_user = User(
            id=uuid.uuid4(),
            email="oauth@example.com",
            hashed_password=None,
            status="active",
        )
        res_oauth = MagicMock()
        res_oauth.scalar_one_or_none.return_value = oauth_user
        mock_db.execute.return_value = res_oauth

        out2 = await request_password_reset_otp(
            mock_db, mock_redis, email="oauth@example.com", client_ip="1.2.3.4"
        )
        assert out2["message"] == GENERIC_FORGOT_PASSWORD_MESSAGE
        assert len(mem_email.sent_reset_otps) == 0

        # 3. Cooldown active -> HTTP 429 (check_cooldown uses redis.eval returning [allowed, current, ttl])
        mock_redis.eval.return_value = [0, 1, 60]
        with pytest.raises(HTTPException) as exc_info:
            await request_password_reset_otp(
                mock_db, mock_redis, email="oauth@example.com", client_ip="1.2.3.4"
            )
        assert exc_info.value.status_code == 429
    finally:
        set_email_provider(LoggingEmailProvider())


@pytest.mark.asyncio
async def test_forgot_password_otp_generation_verify_reset_and_lockout() -> None:
    """OTP reset verifies code, updates Argon2id password, revokes sessions, prevents reuse, and locks out after 5 bad attempts."""
    mem_email = InMemoryEmailProvider()
    set_email_provider(mem_email)
    try:
        user_id = uuid.uuid4()
        old_hash = await async_hash_password("OldSecurePassword123!")
        user = User(
            id=user_id,
            email="owner@example.com",
            hashed_password=old_hash,
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

        # Request OTP
        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        user_res = MagicMock()
        user_res.scalar_one_or_none.return_value = user
        mock_db.execute.side_effect = [user_res, MagicMock()]

        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]
        mock_redis.set.return_value = True

        resp = await request_password_reset_otp(
            mock_db, mock_redis, email="owner@example.com", client_ip="10.0.0.1"
        )
        assert resp["message"] == GENERIC_FORGOT_PASSWORD_MESSAGE
        assert "owner@example.com" in mem_email.sent_reset_otps
        otp_code = str(mem_email.sent_reset_otps["owner@example.com"]["otp_code"])
        assert len(otp_code) == 6 and otp_code.isdigit()

        created_challenge: PasswordResetChallenge = mock_db.add.call_args.args[0]
        assert created_challenge.token_hash == _compute_pw_reset_otp_hash(
            created_challenge.id, user_id, otp_code
        )

        # Verify OTP without consuming
        verify_db = AsyncMock()
        u_res = MagicMock()
        u_res.scalar_one_or_none.return_value = user
        c_res = MagicMock()
        c_res.scalar_one_or_none.return_value = created_challenge
        verify_db.execute.side_effect = [u_res, c_res]
        verify_out = await verify_password_reset_otp(
            verify_db, mock_redis, email="owner@example.com", otp=otp_code
        )
        assert verify_out["valid"] is True
        assert created_challenge.consumer_state == "active"

        # Reset password with valid OTP -> consumes challenge, hashes password, revokes sessions
        reset_db = AsyncMock()
        u_res2 = MagicMock()
        u_res2.scalar_one_or_none.return_value = user
        c_res2 = MagicMock()
        c_res2.scalar_one_or_none.return_value = created_challenge
        u_lock_res = MagicMock()
        u_lock_res.scalar_one_or_none.return_value = user
        reset_db.execute.side_effect = [u_res2, c_res2, MagicMock(), u_lock_res]

        with patch("app.modules.auth.services.revoke_all_user_sessions", new_callable=AsyncMock) as mock_revoke:
            reset_out = await reset_password_with_otp(
                reset_db,
                mock_redis,
                email="owner@example.com",
                otp=otp_code,
                new_password="BrandNewStrongPassword99!",
            )
            mock_revoke.assert_awaited_once()

        assert "successfully" in reset_out["message"]
        assert created_challenge.consumer_state == "consumed"
        assert await async_verify_password("BrandNewStrongPassword99!", user.hashed_password or "")

        # Reuse prevention: no active challenge left -> raises ValueError
        reuse_db = AsyncMock()
        u_res3 = MagicMock()
        u_res3.scalar_one_or_none.return_value = user
        c_none = MagicMock()
        c_none.scalar_one_or_none.return_value = None
        reuse_db.execute.side_effect = [u_res3, c_none]
        with pytest.raises(ValueError, match="Invalid or expired"):
            await reset_password_with_otp(
                reuse_db,
                mock_redis,
                email="owner@example.com",
                otp=otp_code,
                new_password="AnotherStrongPassword99!",
            )

        # Expiry check
        expired_challenge = PasswordResetChallenge(
            id=uuid.uuid4(),
            user_id=user_id,
            token_hash=_compute_pw_reset_otp_hash(uuid.uuid4(), user_id, "123456"),
            consumer_state="active",
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
        exp_db = AsyncMock()
        u_res4 = MagicMock()
        u_res4.scalar_one_or_none.return_value = user
        c_exp = MagicMock()
        c_exp.scalar_one_or_none.return_value = expired_challenge
        exp_db.execute.side_effect = [u_res4, c_exp]
        with pytest.raises(ValueError, match="expired"):
            await verify_password_reset_otp(
                exp_db, mock_redis, email="owner@example.com", otp="123456"
            )
        assert expired_challenge.consumer_state == "expired"

        # Invalid-attempt lockout after 5 bad OTPs
        lock_challenge = PasswordResetChallenge(
            id=uuid.uuid4(),
            user_id=user_id,
            token_hash=_compute_pw_reset_otp_hash(uuid.uuid4(), user_id, "654321"),
            consumer_state="active",
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        lock_db = AsyncMock()
        u_res5 = MagicMock()
        u_res5.scalar_one_or_none.return_value = user
        c_lock = MagicMock()
        c_lock.scalar_one_or_none.return_value = lock_challenge
        lock_db.execute.side_effect = [u_res5, c_lock]
        mock_redis.incr.return_value = 5
        with pytest.raises(ValueError, match="Too many invalid attempts"):
            await verify_password_reset_otp(
                lock_db, mock_redis, email="owner@example.com", otp="000000"
            )
        assert lock_challenge.consumer_state == "revoked"
    finally:
        set_email_provider(LoggingEmailProvider())


@pytest.mark.asyncio
async def test_whatsapp_scan_alert_static_map_privacy_and_in_app_independence() -> None:
    """WhatsApp scan alerts include generalized >=5km static map preview, retries on failure, and keep in-app notifications intact."""
    owner_id = uuid.uuid4()
    pet_id = uuid.uuid4()
    tag_id = uuid.uuid4()
    scan_id = uuid.uuid4()

    owner = User(
        id=owner_id,
        email="owner@example.com",
        phone_number="+919876543210",
        phone_verified_at=datetime.now(UTC),
        is_whatsapp_enabled=True,
        whatsapp_alerts_enabled=True,
        sms_alerts_enabled=False,
    )
    pet = Pet(id=pet_id, owner_id=owner_id, name="Milo")
    tag = Tag(id=tag_id, display_serial="PG-9001")
    scan = ScanEvent(
        id=scan_id,
        tag_id=tag_id,
        pet_id=pet_id,
        location_provenance="gps",
        coarse_area="Indiranagar, Bengaluru (approx. 5 km area)",
        generalized_latitude=12.9716,
        generalized_longitude=77.5946,
        uncertainty_radius_meters=5000,
    )

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    no_throttle = MagicMock()
    no_throttle.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = no_throttle

    notif, outboxes = await create_scan_notification_and_outbox(
        mock_db,
        scan=scan,
        pet=pet,
        tag=tag,
        owner=owner,
        dashboard_url="http://localhost:3000/dashboard",
    )

    assert notif.title == "Tag Scanned: Milo"
    assert notif.coarse_location == "Indiranagar, Bengaluru (approx. 5 km area)"
    wa_outbox = next(ob for ob in outboxes if ob.notification_type == "scan_alert_whatsapp")

    # Privacy: static map uses zoom-12 OSM tile (~9km x 9km) with no raw GPS or street address
    expected_map = build_generalized_static_map_url(12.9716, 77.5946, 5000)
    assert expected_map is not None
    assert expected_map.startswith("https://tile.openstreetmap.org/12/")
    assert expected_map.endswith(".png")
    assert "12.9716" not in expected_map and "77.5946" not in expected_map
    assert "googleapis.com" not in expected_map
    assert "12.9716" not in wa_outbox.payload["message_text"]
    assert "77.5946" not in wa_outbox.payload["message_text"]
    assert wa_outbox.payload["static_map_url"] == expected_map
    assert wa_outbox.payload["coarse_location"] == "Indiranagar, Bengaluru (approx. 5 km area)"
    assert wa_outbox.payload["dashboard_url"] == "http://localhost:3000/dashboard/scans"
    assert wa_outbox.payload["content_variables"]["5"] == expected_map

    # When location is not shared, no static map URL is generated
    assert build_generalized_static_map_url(None, None, None) is None

    # Outbox processing delivers MediaUrl to WhatsAppProvider; failure schedules retry without affecting in-app notification
    wa_mem = InMemoryWhatsAppProvider()
    outbox_db = AsyncMock()
    outbox_res = MagicMock()
    outbox_res.scalars.return_value.all.return_value = [wa_outbox]
    owner_status_res = MagicMock()
    owner_status_res.scalar_one_or_none.return_value = "active"
    outbox_db.execute.side_effect = [outbox_res, owner_status_res]

    delivered_count = await process_outbox_queue(
        outbox_db,
        email_provider=InMemoryEmailProvider(),
        sms_provider=InMemorySMSProvider(),
        whatsapp_provider=wa_mem,
    )
    assert delivered_count == 1
    assert wa_outbox.status == "sent"
    assert wa_mem.sent_messages[0]["media_url"] == expected_map

    # Retry behavior on Twilio WhatsApp failure
    failing_wa = AsyncMock()
    failing_wa.send_scan_alert_whatsapp.return_value = False
    wa_outbox.status = "pending"
    wa_outbox.attempts = 0
    outbox_db.execute.side_effect = [outbox_res, owner_status_res]
    retry_count = await process_outbox_queue(
        outbox_db,
        email_provider=InMemoryEmailProvider(),
        sms_provider=InMemorySMSProvider(),
        whatsapp_provider=failing_wa,
    )
    assert retry_count == 0
    assert wa_outbox.status == "pending"
    assert wa_outbox.attempts == 1
    assert notif.is_read is False  # In-app notification remains independent


@pytest.mark.asyncio
async def test_twilio_whatsapp_attaches_media_url_for_static_map() -> None:
    """TwilioWhatsAppProvider sends MediaUrl in freeform mode and ContentVariables in template mode."""
    captured_posts: list[dict] = []

    async def fake_post(self_client: object, url: str, data: dict, auth: tuple) -> Response:
        captured_posts.append(data)
        return Response(201, json={"sid": "SM123", "status": "queued"})

    map_url = "https://tile.openstreetmap.org/12/2930/1899.png"
    with patch("httpx.AsyncClient.post", fake_post):
        freeform = TwilioWhatsAppProvider(
            account_sid="AC123",
            auth_token="tok",
            from_number="whatsapp:+14155238886",
            content_sid=None,
        )
        ok1 = await freeform.send_scan_alert_whatsapp(
            to_phone="+919876543210",
            message="Pawgangs Alert",
            media_url=map_url,
        )

        templated = TwilioWhatsAppProvider(
            account_sid="AC123",
            auth_token="tok",
            from_number="whatsapp:+14155238886",
            content_sid="HX123",
        )
        ok2 = await templated.send_scan_alert_whatsapp(
            to_phone="+919876543210",
            message="Pawgangs Alert",
            content_variables={"1": "Milo", "5": map_url},
            media_url=map_url,
        )

    assert ok1 is True and ok2 is True
    assert captured_posts[0]["MediaUrl"] == map_url
    assert captured_posts[1]["ContentSid"] == "HX123"
    assert "MediaUrl" not in captured_posts[1]
    assert map_url in captured_posts[1]["ContentVariables"]


def test_scan_location_privacy_boundary_and_dashboard_links() -> None:
    """Enforces >=5km generalization boundary and normalizes all scan links to /dashboard/scans."""
    # Even with accuracy=0 and sub-5km offsets, uncertainty radius is >= 5000m
    gen_lat1, gen_lon1, rad1 = generalize_coordinates(12.971612, 77.594562, device_accuracy_meters=0.0)
    gen_lat2, gen_lon2, rad2 = generalize_coordinates(12.974900, 77.599100, device_accuracy_meters=5.0)
    assert rad1 >= MIN_UNCERTAINTY_RADIUS_METERS
    assert rad2 >= MIN_UNCERTAINTY_RADIUS_METERS
    assert gen_lat1 == gen_lat2
    assert haversine_distance_meters(12.971612, 77.594562, gen_lat1, gen_lon1) <= rad1
    assert haversine_distance_meters(12.974900, 77.599100, gen_lat2, gen_lon2) <= rad2

    # Passing an artificially small radius (<5000) still enforces >=5000m and same zoom-12 tile
    tile1 = build_generalized_static_map_url(12.971612, 77.594562, 100)
    tile2 = build_generalized_static_map_url(12.974900, 77.599100, 5000)
    assert tile1 == tile2
    assert tile1 is not None
    assert "12.971612" not in tile1 and "77.594562" not in tile1

    # Dashboard scan links always resolve to /dashboard/scans
    assert build_scan_details_url("http://localhost:8080") == "http://localhost:8080/dashboard/scans"
    assert build_scan_details_url("http://localhost:8080/dashboard") == "http://localhost:8080/dashboard/scans"
    assert build_scan_details_url("http://localhost:8080/dashboard/") == "http://localhost:8080/dashboard/scans"
    assert build_scan_details_url("http://localhost:8080/scans") == "http://localhost:8080/dashboard/scans"
    assert build_scan_details_url("http://localhost:8080/dashboard/scans") == "http://localhost:8080/dashboard/scans"


@pytest.mark.asyncio
async def test_registration_otp_flow_cta_and_single_use_activation() -> None:
    """Registration creates challenge, sends OTP email without visible Challenge ID, and activates only on valid single-use OTP."""
    import re
    from types import SimpleNamespace
    from typing import Self

    from app.modules.email.provider import SmtpEmailProvider
    from app.modules.email.verification import (
        compute_otp_hash,
        create_challenge,
        verify_otp_and_activate,
    )

    sent_messages = []

    class CapturingSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> tuple[int, bytes]:
            return (250, b"OK")

        def starttls(self) -> tuple[int, bytes]:
            return (220, b"Ready")

        def login(self, user: str, password: str) -> tuple[int, bytes]:
            return (235, b"Accepted")

        def send_message(self, msg: object) -> None:
            sent_messages.append(msg)

    smtp_provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        use_tls=True,
        username="pawgangs4@gmail.com",
        password="app-pass-16chars",
        frontend_base_url="http://localhost:8080",
    )
    set_email_provider(smtp_provider)
    try:
        user_id = uuid.uuid4()
        mock_db = AsyncMock()

        with patch("smtplib.SMTP", CapturingSMTP):
            chal = await create_challenge(mock_db, user_id=user_id, email="newowner@example.com")

        challenge_id = chal["challenge_id"]
        assert len(sent_messages) == 1
        msg = sent_messages[0]
        plain = msg.get_body(preferencelist=("plain",)).get_content()
        html = msg.get_body(preferencelist=("html",)).get_content()

        assert f"http://localhost:8080/sign-in?mode=verify&challenge_id={challenge_id}" in plain
        assert f"http://localhost:8080/sign-in?mode=verify&amp;challenge_id={challenge_id}" in html
        assert "Challenge ID" not in plain
        assert "Challenge ID" not in html

        otp_match = re.search(r"verification code is:\s*(\d{6})", plain)
        assert otp_match is not None
        otp_code = otp_match.group(1)

        stored_hash = compute_otp_hash(challenge_id, user_id, otp_code)
        active_row = SimpleNamespace(
            id=uuid.UUID(challenge_id),
            user_id=user_id,
            destination_hmac="hmac",
            otp_hash=stored_hash,
            attempts=0,
            consumer_state="active",
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )

        wrong_db = AsyncMock()
        wrong_res = MagicMock()
        wrong_res.first.return_value = active_row
        wrong_db.execute.return_value = wrong_res
        wrong_out = await verify_otp_and_activate(wrong_db, challenge_id=challenge_id, otp_code="000000")
        assert wrong_out["activated"] is False
        assert wrong_out["error"] == "INVALID_OTP"

        ok_db = AsyncMock()
        ok_res = MagicMock()
        ok_res.first.return_value = active_row
        ok_db.execute.return_value = ok_res
        ok_out = await verify_otp_and_activate(ok_db, challenge_id=challenge_id, otp_code=otp_code)
        assert ok_out["activated"] is True
        assert ok_out["error"] is None

        reuse_db = AsyncMock()
        reuse_res = MagicMock()
        reuse_res.first.return_value = None
        reuse_db.execute.return_value = reuse_res
        reuse_out = await verify_otp_and_activate(reuse_db, challenge_id=challenge_id, otp_code=otp_code)
        assert reuse_out["activated"] is False
        assert reuse_out["error"] == "CHALLENGE_NOT_FOUND_OR_EXPIRED"
    finally:
        set_email_provider(LoggingEmailProvider())


@pytest.mark.asyncio
async def test_password_reset_response_and_logs_never_expose_password(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Password-reset responses and logs never expose plaintext passwords, and DB stores Argon2id hash."""
    import hashlib

    from app.modules.auth.services import reset_password_with_token

    secret_pw = "UniqueResetPrivacySecret2026!"
    raw_token = "reset-privacy-token-abcdef123456"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    user_id = uuid.uuid4()

    user = User(
        id=user_id,
        email="privacy@example.com",
        hashed_password=await async_hash_password("OldPassword123456!"),
        status="active",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    challenge = PasswordResetChallenge(
        id=uuid.uuid4(),
        user_id=user_id,
        token_hash=token_hash,
        consumer_state="active",
        expires_at=datetime.now(UTC) + timedelta(minutes=15),
    )

    mock_db = AsyncMock()
    c_res = MagicMock()
    c_res.scalar_one_or_none.return_value = challenge
    u_res = MagicMock()
    u_res.scalar_one_or_none.return_value = user
    mock_db.execute.side_effect = [c_res, MagicMock(), u_res]
    mock_redis = AsyncMock()

    with caplog.at_level("DEBUG"), patch(
        "app.modules.auth.services.revoke_all_user_sessions", new_callable=AsyncMock
    ) as mock_revoke:
        resp = await reset_password_with_token(
            mock_db, mock_redis, token=raw_token, new_password=secret_pw
        )
        mock_revoke.assert_awaited_once()

    assert list(resp.keys()) == ["message"]
    assert secret_pw not in resp["message"]
    assert "privacy@example.com" not in resp["message"]
    assert secret_pw not in caplog.text
    assert raw_token not in caplog.text
    assert (user.hashed_password or "").startswith("$argon2id$")
    assert user.hashed_password != secret_pw


@pytest.mark.asyncio
async def test_password_reset_lifecycle_no_unwanted_emails_on_startup_health_and_single_request() -> None:
    """Startup, restart, and health checks send 0 reset emails; 1 reset request sends 1 email; provider failure is safe."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.auth.services import request_password_reset
    from app.modules.email.provider import InMemoryEmailProvider, set_email_provider

    provider = InMemoryEmailProvider()
    set_email_provider(provider)
    try:
        # 1 & 2. Backend startup, health check, and shutdown/restart send 0 reset emails
        mock_engine = MagicMock()
        mock_engine.dispose = AsyncMock()
        mock_redis_global = MagicMock()
        mock_redis_global.aclose = AsyncMock()
        with (
            patch("app.main.engine", mock_engine),
            patch("app.main.redis_client", mock_redis_global),
        ):
            with TestClient(app) as client:
                resp = client.get("/health")
                assert resp.status_code == 200
            # Simulate a second startup/restart cycle
            with TestClient(app) as client2:
                assert client2.get("/health").status_code == 200
        assert len(provider.sent_resets) == 0

        # 3. One legitimate reset request sends exactly 1 email
        user = MagicMock()
        user.id = uuid.uuid4()
        user.email = "owner@pawgangs.test"
        user.status = "active"
        user.hashed_password = "$argon2id$v=19$m=65536,t=3,p=4$hash"

        mock_db = AsyncMock()
        user_res = MagicMock()
        user_res.scalar_one_or_none.return_value = user
        mock_db.execute.side_effect = [user_res, MagicMock(), user_res, MagicMock()]
        mock_db.add = MagicMock()

        mock_redis = AsyncMock()
        mock_redis.eval = AsyncMock(return_value=[1, 1, 900])

        with patch("app.modules.auth.services.get_email_provider", return_value=provider):
            res1 = await request_password_reset(
                mock_db,
                mock_redis,
                email="owner@pawgangs.test",
                client_ip="127.0.0.1",
                base_url="http://localhost:8080",
                reset_path="/sign-in?mode=reset",
            )
            assert "reset" in res1["message"].lower() or "instructions" in res1["message"].lower()
            assert len(provider.sent_resets) == 1

            # 4. Subsequent legitimate request within rate limit sends 1 more (not duplicated per call)
            provider.clear()
            res2 = await request_password_reset(
                mock_db,
                mock_redis,
                email="owner@pawgangs.test",
                client_ip="127.0.0.1",
                base_url="http://localhost:8080",
                reset_path="/sign-in?mode=reset",
            )
            assert res2 == res1
            assert len(provider.sent_resets) == 1

        # 5. Provider failure returns generic success safely without retry loop
        failing_provider = AsyncMock()
        failing_provider.send_password_reset_email = AsyncMock(return_value=False)
        mock_db.execute.side_effect = [user_res, MagicMock()]
        with patch("app.modules.auth.services.get_email_provider", return_value=failing_provider):
            res_fail = await request_password_reset(
                mock_db,
                mock_redis,
                email="owner@pawgangs.test",
                client_ip="127.0.0.1",
            )
        assert res_fail == res1
        failing_provider.send_password_reset_email.assert_awaited_once()
    finally:
        set_email_provider(None)


@pytest.mark.asyncio
async def test_scan_alert_channel_gating_keeps_in_app_and_whatsapp_only() -> None:
    """When SCAN_ALERT_EMAIL_ENABLED=False and SCAN_ALERT_SMS_ENABLED=False, only in-app and WhatsApp are scheduled."""
    mock_db = AsyncMock()
    throttle_res = MagicMock()
    throttle_res.scalar_one_or_none.return_value = None
    mock_db.execute.return_value = throttle_res
    added_objects: list[object] = []
    mock_db.add = added_objects.append

    owner = User(
        id=uuid.uuid4(),
        email="owner@pawgangs.test",
        status="active",
        phone_number="+919876543210",
        phone_verified_at=datetime.now(UTC),
        is_whatsapp_enabled=True,
        whatsapp_alerts_enabled=True,
        sms_alerts_enabled=True,
    )
    pet = Pet(id=uuid.uuid4(), owner_id=owner.id, name="Milo", species="dog")
    tag = Tag(id=uuid.uuid4(), display_serial="PG-10001")
    scan = ScanEvent(
        id=uuid.uuid4(),
        tag_id=tag.id,
        location_provenance="gps",
        coarse_area="Indiranagar, Bengaluru",
        generalized_latitude=12.9716,
        generalized_longitude=77.5946,
    )

    with (
        patch("app.modules.notifications.services.settings.SCAN_ALERT_EMAIL_ENABLED", False),
        patch("app.modules.notifications.services.settings.SCAN_ALERT_SMS_ENABLED", False),
    ):
        notif, outboxes = await create_scan_notification_and_outbox(
            mock_db,
            scan=scan,
            pet=pet,
            tag=tag,
            owner=owner,
            dashboard_url="https://pawgangs.com/dashboard",
        )

    assert notif.title == "Tag Scanned: Milo"
    assert [ob.notification_type for ob in outboxes] == ["scan_alert_whatsapp"]


@pytest.mark.asyncio
async def test_process_outbox_queue_cancels_disabled_email_and_sms_without_retries() -> None:
    """Disabled scan_alert_email/sms outbox tasks transition to cancelled without retrying or calling providers."""
    from app.modules.notifications.models import NotificationOutbox

    now = datetime.now(UTC)
    email_task = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        scan_event_id=uuid.uuid4(),
        tag_id=uuid.uuid4(),
        notification_type="scan_alert_email",
        recipient="owner@pawgangs.test",
        payload={"pet_name": "Milo"},
        status="pending",
        attempts=0,
        max_attempts=5,
        next_attempt_at=now,
        created_at=now,
    )
    sms_task = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=email_task.owner_id,
        scan_event_id=email_task.scan_event_id,
        tag_id=email_task.tag_id,
        notification_type="scan_alert_sms",
        recipient="+919876543210",
        payload={"pet_name": "Milo"},
        status="pending",
        attempts=0,
        max_attempts=5,
        next_attempt_at=now,
        created_at=now,
    )
    wa_task = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=email_task.owner_id,
        scan_event_id=email_task.scan_event_id,
        tag_id=email_task.tag_id,
        notification_type="scan_alert_whatsapp",
        recipient="+919876543210",
        payload={"pet_name": "Milo", "dashboard_url": "https://pawgangs.com/dashboard"},
        status="pending",
        attempts=0,
        max_attempts=5,
        next_attempt_at=now,
        created_at=now,
    )

    claim_res = MagicMock()
    claim_res.scalars.return_value.all.return_value = [email_task, sms_task, wa_task]
    owner_active_res = MagicMock()
    owner_active_res.scalar_one_or_none.return_value = "active"

    mock_db = AsyncMock()
    mock_db.execute.side_effect = [claim_res, owner_active_res, owner_active_res, owner_active_res]

    email_prov = AsyncMock()
    sms_prov = AsyncMock()
    wa_prov = AsyncMock()
    wa_prov.send_scan_alert_whatsapp = AsyncMock(return_value=True)
    wa_prov.last_message_sid = "SM-test-123"

    with (
        patch("app.modules.notifications.services.settings.SCAN_ALERT_EMAIL_ENABLED", False),
        patch("app.modules.notifications.services.settings.SCAN_ALERT_SMS_ENABLED", False),
    ):
        processed = await process_outbox_queue(
            mock_db,
            email_provider=email_prov,
            sms_provider=sms_prov,
            whatsapp_provider=wa_prov,
        )

    assert processed == 1
    assert email_task.status == "cancelled"
    assert email_task.attempts == 1
    assert email_task.recipient == "[redacted]"
    assert email_task.payload == {}
    assert sms_task.status == "cancelled"
    assert sms_task.attempts == 1
    assert sms_task.recipient == "[redacted]"
    assert sms_task.payload == {}
    assert wa_task.status == "sent"
    email_prov.send_scan_alert_email.assert_not_awaited()
    sms_prov.send_scan_alert_sms.assert_not_awaited()
    wa_prov.send_scan_alert_whatsapp.assert_awaited_once()
