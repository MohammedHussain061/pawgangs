"""Focused security hardening tests for Phase 6A.

Covers:
1. Refresh-token rotation hardening against non-active/missing users and replay detection.
2. Finder recovery-profile hardening against soft-deleted pets and non-active/missing owners.
3. Notification outbox worker revalidation before dispatch, stale-batch suppression, and safe logging.
4. S3 and local storage deletion safety, URL-to-key resolution, and boundary enforcement.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.token_rotation import rotate_refresh_token
from app.main import app
from app.modules.auth.models import RefreshSession, User
from app.modules.auth.security import hash_password
from app.modules.email.provider import InMemoryEmailProvider
from app.modules.finder.models import ScanEvent
from app.modules.finder.services import resolve_finder_profile
from app.modules.notifications.models import NotificationOutbox
from app.modules.notifications.services import process_outbox_queue
from app.modules.pets.models import Pet
from app.modules.sms.provider import InMemorySMSProvider, InMemoryWhatsAppProvider
from app.modules.storage.provider import (
    LocalStorageProvider,
    S3StorageProvider,
    StorageDeletionError,
    resolve_storage_key_from_url,
    validate_object_key,
)
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.security import compute_tag_lookup_hmac


@pytest.fixture
async def db_session(test_engine):
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


# ---------------------------------------------------------------------------
# 1. Refresh-Token Rotation Hardening
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_refresh_token_rejected_when_user_becomes_non_active(
    db_session: AsyncSession, test_engine
):
    """Non-active user cannot rotate a previously issued active refresh token; sessions are revoked."""
    email = f"inactive_ref_{uuid.uuid4().hex[:8]}@example.com"
    password = "SecurePassword1234!"
    user = User(
        id=uuid.uuid4(),
        email=email,
        hashed_password=hash_password(password),
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    db_session.add(user)
    await db_session.commit()
    user_id = user.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        login_resp = await ac.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert login_resp.status_code == 200
        tokens = login_resp.json()

        # Verify active user CAN refresh once
        ok_rot = await ac.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": tokens["refresh_token"]},
        )
        assert ok_rot.status_code == 200
        next_refresh = ok_rot.json()["refresh_token"]
        next_access = ok_rot.json()["access_token"]

        # Transition user to suspended in PostgreSQL
        async with test_engine.begin() as conn:
            await conn.execute(
                text("UPDATE users SET status = 'suspended' WHERE id = :uid"),
                {"uid": user_id},
            )

        # Refresh attempt must fail with 401
        blocked_rot = await ac.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": next_refresh},
        )
        assert blocked_rot.status_code == 401
        assert "not active" in blocked_rot.json()["detail"].lower()

        # Session row in DB must now be revoked, and access token SID blocklisted in Redis
        db_session.expire_all()
        sess = (
            await db_session.execute(
                select(RefreshSession).where(
                    RefreshSession.user_id == user_id,
                    RefreshSession.consumer_state == "active",
                )
            )
        ).scalars().all()
        assert len(sess) == 0

        me_resp = await ac.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {next_access}"},
        )
        assert me_resp.status_code == 401


@pytest.mark.asyncio
async def test_rotate_refresh_token_rejects_missing_user():
    """Direct rotate_refresh_token rejects if associated user record is missing."""
    mock_db = AsyncMock()
    old_row = MagicMock()
    old_row.id = uuid.uuid4()
    old_row.user_id = uuid.uuid4()
    old_row.token_family_id = uuid.uuid4()
    old_row.sid = uuid.uuid4()
    old_row.consumer_state = "active"
    old_row.expires_at = datetime.now(UTC) + timedelta(days=5)
    old_row.absolute_expires_at = datetime.now(UTC) + timedelta(days=30)

    r_old = MagicMock()
    r_old.first.return_value = old_row
    r_user = MagicMock()
    r_user.first.return_value = None  # Missing user
    r_revoke = MagicMock()

    mock_db.execute.side_effect = [r_old, r_user, r_revoke]

    res = await rotate_refresh_token(
        mock_db,
        new_hash="new_hash",
        old_hash="old_hash",
    )
    assert res["error"] == "USER_INACTIVE"
    mock_db.commit.assert_awaited_once()


# ---------------------------------------------------------------------------
# 2. Finder Recovery-Profile Hardening
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_finder_rejects_soft_deleted_pet_and_inactive_owner_neutrally(
    db_session: AsyncSession,
):
    """Soft-deleted pets and non-active owners return neutral valid=False without creating scans."""
    owner = User(
        id=uuid.uuid4(),
        email=f"finder_guard_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="pw",
        status="active",
        email_verified_at=datetime.now(UTC),
        phone_number="+919876543210",
        phone_verified_at=datetime.now(UTC),
        public_disclosure_acknowledged_at=datetime.now(UTC),
    )
    db_session.add(owner)
    await db_session.flush()

    pet_deleted = Pet(
        id=uuid.uuid4(),
        owner_id=owner.id,
        name="GhostPet",
        species="dog",
        deleted_at=datetime.now(UTC),
    )
    pet_active = Pet(
        id=uuid.uuid4(),
        owner_id=owner.id,
        name="LivePet",
        species="dog",
    )
    db_session.add_all([pet_deleted, pet_active])
    await db_session.flush()

    serial_del = f"PL-{uuid.uuid4().hex[:6].upper()}"
    serial_live = f"PL-{uuid.uuid4().hex[:6].upper()}"
    tag_del = Tag(
        id=uuid.uuid4(),
        display_serial=serial_del,
        serial_lookup_hmac=compute_tag_lookup_hmac(serial_del),
        state="claimed",
    )
    tag_live = Tag(
        id=uuid.uuid4(),
        display_serial=serial_live,
        serial_lookup_hmac=compute_tag_lookup_hmac(serial_live),
        state="claimed",
    )
    db_session.add_all([tag_del, tag_live])
    await db_session.flush()

    db_session.add_all([
        TagClaim(tag_id=tag_del.id, owner_user_id=owner.id, claim_status="current"),
        TagClaim(tag_id=tag_live.id, owner_user_id=owner.id, claim_status="current"),
        TagAssignment(tag_id=tag_del.id, pet_id=pet_deleted.id, assigned_by_user_id=owner.id),
        TagAssignment(tag_id=tag_live.id, pet_id=pet_active.id, assigned_by_user_id=owner.id),
    ])
    await db_session.commit()

    # 1. Soft-deleted pet -> neutral invalid response, zero scans created
    res_del = await resolve_finder_profile(db_session, serial=serial_del)
    assert res_del.valid is False
    assert res_del.pet_name is None
    assert res_del.primary_phone is None
    assert "not active or could not be found" in (res_del.message or "").lower()

    # 2. Suspended owner -> identical neutral response, zero scans created
    owner.status = "suspended"
    await db_session.commit()

    res_susp = await resolve_finder_profile(db_session, serial=serial_live)
    assert res_susp.valid is False
    assert res_susp.pet_name is None
    assert res_susp.primary_phone is None
    assert res_susp.message == res_del.message  # No status leakage

    scans = (await db_session.execute(select(ScanEvent))).scalars().all()
    assert len(scans) == 0


@pytest.mark.asyncio
async def test_finder_rejects_missing_owner():
    """If pet's owner row is missing, finder returns neutral invalid response without creating scan."""
    pet_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    tag_id = uuid.uuid4()
    serial = "PL-MISSING1"

    tag = Tag(id=tag_id, display_serial=serial, serial_lookup_hmac=compute_tag_lookup_hmac(serial), state="claimed")
    assignment = TagAssignment(id=uuid.uuid4(), tag_id=tag_id, pet_id=pet_id, assigned_by_user_id=owner_id)
    pet = Pet(id=pet_id, owner_id=owner_id, name="Orphan", species="cat")

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock(); r_tag.scalar_one_or_none.return_value = tag
    r_assign = MagicMock(); r_assign.scalar_one_or_none.return_value = assignment
    r_pet = MagicMock(); r_pet.scalar_one_or_none.return_value = pet
    r_vis = MagicMock(); r_vis.scalars.return_value.all.return_value = []
    r_owner = MagicMock(); r_owner.scalar_one_or_none.return_value = None

    mock_db.execute.side_effect = [r_tag, r_assign, r_pet, r_vis, r_owner]

    resp = await resolve_finder_profile(mock_db, serial=serial)
    assert resp.valid is False
    assert resp.scan_id is None
    mock_db.add.assert_not_called()


# ---------------------------------------------------------------------------
# 3. Notification Outbox Worker Hardening
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_outbox_worker_suppresses_inactive_and_missing_owners_without_log_leaks(
    db_session: AsyncSession, caplog: pytest.LogCaptureFixture
):
    """Outbox worker skips dispatch, marks failed, scrubs PII, and never logs recipient/payload."""
    secret_email = f"secret_inactive_{uuid.uuid4().hex[:6]}@example.com"
    secret_phone = "+919999888877"
    secret_pet = "SecretDogName"

    active_user = User(
        id=uuid.uuid4(),
        email=f"active_{uuid.uuid4().hex[:6]}@example.com",
        status="active",
    )
    suspended_user = User(
        id=uuid.uuid4(),
        email=secret_email,
        status="suspended",
    )
    db_session.add_all([active_user, suspended_user])
    await db_session.flush()

    pet_a = Pet(id=uuid.uuid4(), owner_id=active_user.id, name="ActiveDog", species="dog")
    pet_b = Pet(id=uuid.uuid4(), owner_id=suspended_user.id, name=secret_pet, species="dog")
    db_session.add_all([pet_a, pet_b])
    await db_session.flush()

    tag_a = Tag(id=uuid.uuid4(), display_serial="PL-ACT01", serial_lookup_hmac="a" * 64, state="claimed")
    tag_b = Tag(id=uuid.uuid4(), display_serial="PL-SUS01", serial_lookup_hmac="b" * 64, state="claimed")
    db_session.add_all([tag_a, tag_b])
    await db_session.flush()

    scan_a = ScanEvent(id=uuid.uuid4(), tag_id=tag_a.id, pet_id=pet_a.id)
    scan_b = ScanEvent(id=uuid.uuid4(), tag_id=tag_b.id, pet_id=pet_b.id)
    db_session.add_all([scan_a, scan_b])
    await db_session.flush()

    ob_active = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=active_user.id,
        scan_event_id=scan_a.id,
        tag_id=tag_a.id,
        notification_type="scan_alert_email",
        recipient=active_user.email,
        payload={"pet_name": "ActiveDog", "tag_serial": "PL-ACT01"},
        status="pending",
    )
    ob_suspended_email = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=suspended_user.id,
        scan_event_id=scan_b.id,
        tag_id=tag_b.id,
        notification_type="scan_alert_email",
        recipient=secret_email,
        payload={"pet_name": secret_pet, "tag_serial": "PL-SUS01"},
        status="pending",
    )
    ob_suspended_sms = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=suspended_user.id,
        scan_event_id=scan_b.id,
        tag_id=tag_b.id,
        notification_type="scan_alert_sms",
        recipient=secret_phone,
        payload={"pet_name": secret_pet, "message_text": f"Alert for {secret_pet}"},
        status="pending",
    )
    db_session.add_all([ob_active, ob_suspended_email, ob_suspended_sms])
    await db_session.commit()

    ob_susp_email_id = ob_suspended_email.id
    ob_susp_sms_id = ob_suspended_sms.id

    email_prov = InMemoryEmailProvider()
    sms_prov = InMemorySMSProvider()
    wa_prov = InMemoryWhatsAppProvider()

    with caplog.at_level(logging.DEBUG):
        sent_count = await process_outbox_queue(
            db_session,
            email_provider=email_prov,
            sms_provider=sms_prov,
            whatsapp_provider=wa_prov,
        )

    assert sent_count == 1
    assert len(email_prov.sent_challenges) == 1
    assert email_prov.sent_challenges["scan_alert_0"]["to_email"] == active_user.email
    assert len(sms_prov.sent_messages) == 0

    db_session.expire_all()
    for tid in (ob_susp_email_id, ob_susp_sms_id):
        row = (
            await db_session.execute(
                select(NotificationOutbox).where(NotificationOutbox.id == tid)
            )
        ).scalar_one()
        assert row.status == "cancelled"
        assert row.recipient == "[redacted]"
        assert row.payload == {}
        assert "not active" in (row.last_error or "").lower()

    # Confirm zero PII leakage in captured logs
    assert secret_email not in caplog.text
    assert secret_phone not in caplog.text
    assert secret_pet not in caplog.text


@pytest.mark.asyncio
async def test_outbox_worker_revalidates_stale_batch_before_dispatch():
    """If an owner becomes inactive after batch fetch, per-task revalidation suppresses dispatch."""
    task = NotificationOutbox(
        id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        scan_event_id=uuid.uuid4(),
        tag_id=uuid.uuid4(),
        notification_type="scan_alert_whatsapp",
        recipient="+919999000011",
        payload={"pet_name": "Bruno"},
        status="pending",
        attempts=0,
        max_attempts=5,
        next_attempt_at=datetime.now(UTC),
    )

    mock_db = AsyncMock()
    r_batch = MagicMock()
    r_batch.scalars.return_value.all.return_value = [task]
    r_owner_status = MagicMock()
    r_owner_status.scalar_one_or_none.return_value = "pending"  # Non-active at dispatch time
    mock_db.execute.side_effect = [r_batch, r_owner_status]

    wa_prov = InMemoryWhatsAppProvider()
    processed = await process_outbox_queue(mock_db, whatsapp_provider=wa_prov)

    assert processed == 0
    assert len(wa_prov.sent_messages) == 0
    assert task.status == "cancelled"
    assert task.recipient == "[redacted]"
    assert task.payload == {}


# ---------------------------------------------------------------------------
# 4. S3 & Local Storage Deletion Hardening
# ---------------------------------------------------------------------------


def test_storage_key_validation_and_url_resolution():
    """Enforces relative path, traversal blocking, allowed prefixes, and bucket/origin checks."""
    assert validate_object_key("pets/123/photo.jpg") == "pets/123/photo.jpg"
    assert (
        resolve_storage_key_from_url("/uploads/pets/123/photo.jpg")
        == "pets/123/photo.jpg"
    )
    assert (
        resolve_storage_key_from_url(
            "http://localhost:4566/furever-uploads/pets/123/photo.jpg",
            bucket_name="furever-uploads",
            endpoint_url="http://localhost:4566",
        )
        == "pets/123/photo.jpg"
    )
    assert (
        resolve_storage_key_from_url(
            "s3://furever-uploads/pets/123/photo.jpg",
            bucket_name="furever-uploads",
        )
        == "pets/123/photo.jpg"
    )

    for bad in [
        "../secret.txt",
        "pets/../../etc/passwd",
        "pets\\123\\photo.jpg",
        "/pets/123/photo.jpg",
        "private/123/secret.jpg",
        "https://evil.example.com/furever-uploads/pets/123/photo.jpg",
        "s3://wrong-bucket/pets/123/photo.jpg",
    ]:
        with pytest.raises(ValueError):
            resolve_storage_key_from_url(
                bad,
                bucket_name="furever-uploads",
                endpoint_url="http://localhost:4566",
            )


@pytest.mark.asyncio
async def test_s3_delete_fails_explicitly_without_client_and_handles_client_responses():
    """S3StorageProvider never returns false success; handles 200, 404 idempotently, and propagates errors."""
    unconfigured = S3StorageProvider(bucket_name="test-bucket")
    with pytest.raises(StorageDeletionError, match="no S3 SDK"):
        await unconfigured.delete_file("pets/123/avatar.png")

    # 1. Successful deletion with mock client
    ok_client = MagicMock()
    ok_client.delete_object = AsyncMock(return_value={"DeleteMarker": True})
    s3_ok = S3StorageProvider(bucket_name="test-bucket", client=ok_client)
    assert await s3_ok.delete_file("pets/123/avatar.png") is True
    ok_client.delete_object.assert_awaited_once_with(
        Bucket="test-bucket", Key="pets/123/avatar.png"
    )

    # 2. Already-missing 404 / NoSuchKey handled idempotently -> False
    class Fake404(Exception):
        def __init__(self, msg: str) -> None:
            super().__init__(msg)
            self.response = {"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}}

    missing_client = MagicMock()
    missing_client.delete_object = AsyncMock(side_effect=Fake404("Not found"))
    s3_missing = S3StorageProvider(bucket_name="test-bucket", client=missing_client)
    assert await s3_missing.delete_file("pets/123/missing.png") is False

    # 3. Genuine 500 error propagates as StorageDeletionError
    class Fake500(Exception):
        def __init__(self, msg: str) -> None:
            super().__init__(msg)
            self.response = {"Error": {"Code": "InternalError"}, "ResponseMetadata": {"HTTPStatusCode": 500}}

    err_client = MagicMock()
    err_client.delete_object = AsyncMock(side_effect=Fake500("Boom"))
    s3_err = S3StorageProvider(bucket_name="test-bucket", client=err_client)
    with pytest.raises(StorageDeletionError):
        await s3_err.delete_file("pets/123/avatar.png")


@pytest.mark.asyncio
async def test_local_storage_delete_and_traversal_protection(tmp_path: Path):
    """LocalStorageProvider deletes safely, handles missing files idempotently, and blocks traversal."""
    local = LocalStorageProvider(base_dir=tmp_path)
    valid_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20
    url = await local.upload_file(
        content=valid_png, file_key="pets/abc/avatar.png", content_type="image/png"
    )
    assert url == "/uploads/pets/abc/avatar.png"
    assert await local.delete_file("pets/abc/avatar.png") is True
    assert await local.delete_file("pets/abc/avatar.png") is False  # Already deleted

    with pytest.raises(ValueError):
        await local.delete_file("pets/../../outside.png")
