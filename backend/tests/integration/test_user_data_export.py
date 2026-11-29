"""Integration and privacy tests for GET /api/v1/account/data-export."""

import uuid
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.main import app
from app.modules.auth.models import ConsentRecord, OAuthIdentity, User
from app.modules.auth.security import create_access_token
from app.modules.commerce.models import (
    Cart,
    CartItem,
    Order,
    OrderItem,
    Payment,
    PaymentWebhookEvent,
    Product,
    ProductVariant,
)
from app.modules.finder.models import ScanEvent
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.pets.models import Pet, PetFieldVisibility
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.security import compute_tag_lookup_hmac


@pytest.fixture
async def db_session(test_engine):
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


def test_openapi_data_export_documented():
    """Verify GET /api/v1/account/data-export is documented in OpenAPI."""
    schema = app.openapi()
    path_item = schema["paths"].get("/api/v1/account/data-export")
    assert path_item is not None
    assert "get" in path_item
    assert "200" in path_item["get"]["responses"]
    assert "401" in path_item["get"]["responses"]


@pytest.mark.asyncio
async def test_data_export_unauthenticated_returns_401():
    """Unauthenticated export requests must be rejected with 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/api/v1/account/data-export")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_data_export_empty_user_and_headers(db_session: AsyncSession):
    """Empty user dataset returns 200 with attachment headers, no-store cache, and empty lists."""
    user = User(
        id=uuid.uuid4(),
        email=f"empty_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=None,
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    db_session.add(user)
    await db_session.commit()
    token = create_access_token(user_id=user.id, sid=uuid.uuid4())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get(
            "/api/v1/account/data-export",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers["content-disposition"].startswith('attachment; filename="furever-data-export-')
    assert resp.headers["content-disposition"].endswith('.json"')
    assert resp.headers["cache-control"] == "no-store, private"
    assert resp.headers["pragma"] == "no-cache"
    assert resp.headers["x-content-type-options"] == "nosniff"

    data = resp.json()
    assert data["account"]["email"] == user.email
    assert data["account"]["has_password"] is False
    assert data["pets"] == []
    assert data["smart_tags"] == []
    assert data["recovery_scans"] == []
    assert data["notifications"] == []
    assert data["orders"] == []


@pytest.mark.asyncio
async def test_data_export_full_coverage_isolation_and_secret_exclusions(db_session: AsyncSession):
    """Export includes all user-owned categories (including soft-deleted pets) and excludes secrets & other users."""
    secret_pw_hash = "$argon2id$v=19$m=65536,t=3,p=4$SUPER_SECRET_PW_HASH"
    secret_pin_hash = "$argon2id$SECRET_PIN_HASH"
    secret_ip_hash = "secret_finder_ip_hmac_123456"
    secret_ua_hash = "secret_finder_ua_hmac_123456"
    secret_webhook_hash = "secret_webhook_payload_hash_999"

    # User A (export requester)
    user_a = User(
        id=uuid.uuid4(),
        email=f"alice_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=secret_pw_hash,
        status="active",
        email_verified_at=datetime.now(UTC),
        phone_number="+919876543210",
        phone_verified_at=datetime.now(UTC),
        sms_alerts_enabled=True,
        whatsapp_alerts_enabled=True,
        public_disclosure_acknowledged_at=datetime.now(UTC),
    )
    # User B (must never appear in User A's export)
    user_b = User(
        id=uuid.uuid4(),
        email=f"bob_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="bob_password_hash",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    db_session.add_all([user_a, user_b])
    await db_session.flush()

    # OAuth & Consent for A and B
    db_session.add(
        OAuthIdentity(
            user_id=user_a.id,
            provider="google",
            provider_subject="google-sub-secret-001",
            email=user_a.email,
            email_verified=True,
        )
    )
    db_session.add(
        ConsentRecord(
            user_id=user_a.id,
            purpose="terms_and_adult_confirmation",
            policy_version="v1.0",
            decision="granted",
        )
    )
    db_session.add(
        ConsentRecord(
            user_id=user_b.id,
            purpose="terms_and_adult_confirmation",
            policy_version="v1.0",
            decision="granted",
        )
    )

    # Active pet + soft-deleted pet for A; foreign pet for B
    pet_active = Pet(
        id=uuid.uuid4(),
        owner_id=user_a.id,
        name="Bruno",
        species="dog",
        breed="Golden Retriever",
        photo_url="/uploads/pets/demo/bruno.jpg",
    )
    pet_deleted = Pet(
        id=uuid.uuid4(),
        owner_id=user_a.id,
        name="ArchivedMax",
        species="dog",
        deleted_at=datetime.now(UTC),
    )
    pet_bob = Pet(
        id=uuid.uuid4(),
        owner_id=user_b.id,
        name="BobSecretPet",
        species="cat",
    )
    db_session.add_all([pet_active, pet_deleted, pet_bob])
    await db_session.flush()

    db_session.add(PetFieldVisibility(pet_id=pet_active.id, field_key="breed", is_public=True))

    # Tag & Assignment for A
    serial_a = f"PL-{uuid.uuid4().hex[:6].upper()}"
    tag_a = Tag(
        id=uuid.uuid4(),
        serial_lookup_hmac=compute_tag_lookup_hmac(serial_a),
        display_serial=serial_a,
        activation_pin_hash=secret_pin_hash,
        state="claimed",
    )
    db_session.add(tag_a)
    await db_session.flush()

    db_session.add(TagClaim(tag_id=tag_a.id, owner_user_id=user_a.id, claim_status="current"))
    db_session.add(
        TagAssignment(
            tag_id=tag_a.id,
            pet_id=pet_active.id,
            assigned_by_user_id=user_a.id,
        )
    )

    # Scan & Notification for A
    scan_a = ScanEvent(
        id=uuid.uuid4(),
        tag_id=tag_a.id,
        pet_id=pet_active.id,
        location_provenance="gps",
        coarse_area="Indiranagar, Bengaluru (approx. 5 km area)",
        generalized_latitude=12.95,
        generalized_longitude=77.65,
        uncertainty_radius_meters=5000,
        location_consent_status="granted",
        ip_hash=secret_ip_hash,
        user_agent_hash=secret_ua_hash,
    )
    db_session.add(scan_a)
    await db_session.flush()

    db_session.add(
        Notification(
            owner_id=user_a.id,
            pet_id=pet_active.id,
            tag_id=tag_a.id,
            scan_event_id=scan_a.id,
            title="Tag Scanned: Bruno",
            message="Someone checked Bruno's tag.",
            coarse_location="Indiranagar, Bengaluru (approx. 5 km area)",
            location_shared=True,
        )
    )
    db_session.add(
        NotificationOutbox(
            owner_id=user_a.id,
            scan_event_id=scan_a.id,
            tag_id=tag_a.id,
            notification_type="scan_alert_email",
            recipient=user_a.email,
            payload={"pet_name": "Bruno"},
            status="sent",
        )
    )

    # Commerce data for A & B
    prod = Product(
        slug=f"collar-{uuid.uuid4().hex[:6]}",
        name="Powder blue",
        description="Smart collar",
    )
    db_session.add(prod)
    await db_session.flush()
    var = ProductVariant(
        product_id=prod.id,
        sku=f"SKU-{uuid.uuid4().hex[:6]}",
        size="M",
        colour="Powder blue",
        price_minor_units=249900,
    )
    db_session.add(var)
    await db_session.flush()

    cart_a = Cart(user_id=user_a.id, status="active")
    db_session.add(cart_a)
    await db_session.flush()
    db_session.add(CartItem(cart_id=cart_a.id, product_variant_id=var.id, quantity=1))

    order_a = Order(
        user_id=user_a.id,
        order_number=f"FUR-{uuid.uuid4().hex[:8].upper()}",
        order_status="confirmed",
        payment_status="captured",
        subtotal_minor_units=249900,
        total_minor_units=249900,
        currency="INR",
        shipping_address_snapshot={"full_name": "Alice", "city": "Bengaluru", "country": "IN"},
        idempotency_key=f"idem-a-{uuid.uuid4().hex[:8]}",
    )
    order_b = Order(
        user_id=user_b.id,
        order_number=f"FUR-BOB-{uuid.uuid4().hex[:6].upper()}",
        order_status="pending",
        payment_status="pending",
        subtotal_minor_units=249900,
        total_minor_units=249900,
        currency="INR",
        shipping_address_snapshot={"full_name": "BobSecretAddress", "city": "Mumbai", "country": "IN"},
        idempotency_key=f"idem-b-{uuid.uuid4().hex[:8]}",
    )
    db_session.add_all([order_a, order_b])
    await db_session.flush()

    db_session.add(
        OrderItem(
            order_id=order_a.id,
            product_id=prod.id,
            product_variant_id=var.id,
            product_name_snapshot="Powder blue",
            sku_snapshot=var.sku,
            selected_size="M",
            selected_colour="Powder blue",
            quantity=1,
            unit_price_minor_units=249900,
            total_minor_units=249900,
        )
    )
    db_session.add(
        Payment(
            order_id=order_a.id,
            provider="fake_test",
            provider_payment_id="pay_123",
            provider_order_id="ord_123",
            amount_minor_units=249900,
            currency="INR",
            payment_status="captured",
        )
    )
    db_session.add(
        PaymentWebhookEvent(
            provider="fake_test",
            provider_event_id=f"evt_{uuid.uuid4().hex[:8]}",
            event_type="payment.captured",
            processing_status="processed",
            payload_hash=secret_webhook_hash,
        )
    )
    await db_session.commit()

    token_a = create_access_token(user_id=user_a.id, sid=uuid.uuid4())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Attempt to pass Bob's user_id as query param -> must be ignored
        resp = await ac.get(
            f"/api/v1/account/data-export?user_id={user_b.id}",
            headers={"Authorization": f"Bearer {token_a}"},
        )

    assert resp.status_code == 200
    raw_text = resp.text
    data = resp.json()

    # Verify all User A categories present
    assert data["account"]["user_id"] == str(user_a.id)
    assert data["account"]["has_password"] is True
    assert data["account"]["linked_oauth_providers"][0]["provider"] == "google"
    assert len(data["consents"]) == 1
    assert len(data["pets"]) == 2
    pet_names = {p["name"]: p for p in data["pets"]}
    assert pet_names["Bruno"]["is_deleted"] is False
    assert pet_names["Bruno"]["visibility_settings"]["breed"] is True
    assert pet_names["Bruno"]["media"]["accessible_via_authorized_endpoint"] is True
    assert pet_names["ArchivedMax"]["is_deleted"] is True
    assert pet_names["ArchivedMax"]["deleted_at"] is not None
    assert len(data["smart_tags"]) == 1
    assert data["smart_tags"][0]["display_serial"] == serial_a
    assert len(data["tag_assignments"]) == 1
    assert len(data["recovery_scans"]) == 1
    assert data["recovery_scans"][0]["uncertainty_radius_meters"] == 5000
    assert len(data["notifications"]) == 1
    assert len(data["notification_deliveries"]) == 1
    assert len(data["carts"]) == 1
    assert len(data["orders"]) == 1
    assert data["shipping_addresses"] == [{"full_name": "Alice", "city": "Bengaluru", "country": "IN"}]

    # Verify strict secret & cross-user exclusions
    for forbidden in [
        secret_pw_hash,
        secret_pin_hash,
        secret_ip_hash,
        secret_ua_hash,
        secret_webhook_hash,
        "google-sub-secret-001",
        "BobSecretPet",
        "BobSecretAddress",
        user_b.email,
    ]:
        assert forbidden not in raw_text
