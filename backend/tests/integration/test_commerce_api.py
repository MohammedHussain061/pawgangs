"""Integration and contract tests for Furever Commerce API, services, concurrency, and security."""

import asyncio
import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.main import app
from app.modules.auth.models import User
from app.modules.auth.security import create_access_token
from app.modules.commerce.models import Product, ProductVariant
from app.modules.commerce.payment_provider import (
    FakeTestPaymentProvider,
    get_payment_provider,
)
from app.modules.commerce.seed import seed_collar_catalog


@pytest.fixture
async def db_session(test_engine):
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


async def _create_user_with_headers(db_session: AsyncSession, email_prefix: str) -> tuple[User, dict[str, str]]:
    user = User(
        id=uuid.uuid4(),
        email=f"{email_prefix}_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed_pw_test",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    db_session.add(user)
    await db_session.commit()
    token = create_access_token(user_id=user.id, sid=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}"}


async def _create_published_product(
    db_session: AsyncSession,
    *,
    slug: str = "powder-blue",
    name: str = "Powder blue",
    price_minor_units: int = 249900,
    inventory_tracking_enabled: bool = False,
    stock_quantity: int | None = None,
    is_published: bool = True,
) -> tuple[Product, ProductVariant]:
    product = Product(
        slug=slug,
        name=name,
        tagline="Soft-touch webbing with a weather-sealed NFC tag.",
        description="Breathable woven webbing and quick-release buckle.",
        category="smart_collar",
        image_url=None,
        gallery_urls=[],
        highlights=["Soft-touch woven webbing", "Weather-sealed NFC tag"],
        is_active=True,
        is_published=is_published,
    )
    db_session.add(product)
    await db_session.flush()

    variant = ProductVariant(
        product_id=product.id,
        sku=f"SKU-{uuid.uuid4().hex[:8].upper()}",
        size="M",
        colour=name,
        price_minor_units=price_minor_units,
        currency="INR",
        inventory_tracking_enabled=inventory_tracking_enabled,
        stock_quantity=stock_quantity,
        is_active=True,
    )
    db_session.add(variant)
    await db_session.commit()
    await db_session.refresh(product)
    await db_session.refresh(variant)
    return product, variant


# ---------------------------------------------------------------------------
# OpenAPI & Contract Tests
# ---------------------------------------------------------------------------


def test_openapi_commerce_contract():
    """Verify all commerce endpoints and schemas are documented in OpenAPI."""
    schema = app.openapi()
    paths = schema["paths"]
    expected_paths = [
        "/api/v1/products",
        "/api/v1/products/{slug}",
        "/api/v1/cart",
        "/api/v1/cart/items",
        "/api/v1/cart/items/{item_id}",
        "/api/v1/orders",
        "/api/v1/orders/{order_id}",
        "/api/v1/orders/{order_id}/payments",
        "/api/v1/webhooks/payments/{provider_name}",
    ]
    for p in expected_paths:
        assert p in paths, f"Missing OpenAPI path: {p}"


# ---------------------------------------------------------------------------
# Catalogue & Seeding Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_seed_collar_catalog_idempotent_and_unpublished(db_session: AsyncSession):
    """Seed preserves 3 collars and 12 variants idempotently without publishing incomplete SKUs."""
    r1 = await seed_collar_catalog(db_session, publish=False)
    assert r1 == {"products_created": 3, "variants_created": 12}

    r2 = await seed_collar_catalog(db_session, publish=False)
    assert r2 == {"products_created": 0, "variants_created": 0}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/api/v1/products")
    assert resp.status_code == 200
    assert resp.json()["total"] == 0  # Unpublished drafts must not leak publicly


@pytest.mark.asyncio
async def test_product_listing_and_detail_filtering(db_session: AsyncSession):
    """Published products appear with variants; unpublished/unknown slugs return 404."""
    await _create_published_product(db_session, slug="powder-blue", name="Powder blue", is_published=True)
    await _create_published_product(db_session, slug="secret-draft", name="Draft Collar", is_published=False)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        list_resp = await ac.get("/api/v1/products?category=smart_collar")
        assert list_resp.status_code == 200
        data = list_resp.json()
        assert data["total"] == 1
        assert data["items"][0]["slug"] == "powder-blue"
        assert data["items"][0]["min_price_minor_units"] == 249900
        assert data["items"][0]["available_sizes"] == ["M"]
        assert data["items"][0]["available_colours"] == ["Powder blue"]

        detail_resp = await ac.get("/api/v1/products/powder-blue")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["name"] == "Powder blue"
        assert len(detail_resp.json()["variants"]) == 1

        hidden_resp = await ac.get("/api/v1/products/secret-draft")
        assert hidden_resp.status_code == 404


# ---------------------------------------------------------------------------
# Cart Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cart_requires_auth_and_enforces_ownership(db_session: AsyncSession):
    """Unauthenticated cart access fails; users cannot mutate another user's cart items."""
    _, variant = await _create_published_product(db_session)
    _, headers_a = await _create_user_with_headers(db_session, "owner_a")
    _, headers_b = await _create_user_with_headers(db_session, "owner_b")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        unauth = await ac.get("/api/v1/cart")
        assert unauth.status_code == 401

        # Owner A adds item twice -> increments quantity, no duplicate row
        add1 = await ac.post(
            "/api/v1/cart/items",
            headers=headers_a,
            json={"product_variant_id": str(variant.id), "quantity": 2},
        )
        assert add1.status_code == 200
        add2 = await ac.post(
            "/api/v1/cart/items",
            headers=headers_a,
            json={"product_variant_id": str(variant.id), "quantity": 1},
        )
        assert add2.status_code == 200
        cart_data = add2.json()
        assert len(cart_data["items"]) == 1
        assert cart_data["item_count"] == 3
        assert cart_data["subtotal_minor_units"] == 249900 * 3
        item_id = cart_data["items"][0]["id"]

        # Quantity <= 0 rejected
        bad_qty = await ac.patch(
            f"/api/v1/cart/items/{item_id}",
            headers=headers_a,
            json={"quantity": 0},
        )
        assert bad_qty.status_code == 422

        # Owner B cannot update or delete Owner A's cart item
        idor_patch = await ac.patch(
            f"/api/v1/cart/items/{item_id}",
            headers=headers_b,
            json={"quantity": 5},
        )
        assert idor_patch.status_code == 404

        idor_del = await ac.delete(f"/api/v1/cart/items/{item_id}", headers=headers_b)
        assert idor_del.status_code == 404

        # Owner A clears cart
        cleared = await ac.delete("/api/v1/cart", headers=headers_a)
        assert cleared.status_code == 200
        assert cleared.json()["item_count"] == 0


# ---------------------------------------------------------------------------
# Order Creation, Snapshots, Idempotency & Concurrency Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_checkout_blocked_when_commercial_rules_unconfigured(db_session: AsyncSession):
    """Checkout must block cleanly with 422 when shipping/tax/checkout rules are unconfigured."""
    _, variant = await _create_published_product(db_session)
    _, headers = await _create_user_with_headers(db_session, "unconf")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post(
            "/api/v1/cart/items",
            headers=headers,
            json={"product_variant_id": str(variant.id), "quantity": 1},
        )
        resp = await ac.post(
            "/api/v1/orders",
            headers=headers,
            json={
                "idempotency_key": "idem-unconfigured-001",
                "shipping_address": {
                    "full_name": "Ananya Rao",
                    "phone": "+919876543210",
                    "address_line1": "100 Feet Road, Indiranagar",
                    "city": "Bengaluru",
                    "state": "Karnataka",
                    "postal_code": "560038",
                    "country": "IN",
                },
            },
        )
        assert resp.status_code == 422


@pytest.mark.asyncio
async def test_order_creation_snapshots_idempotency_and_ownership(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """Order creation snapshots items, enforces idempotency, and blocks cross-customer reads."""
    monkeypatch.setattr(settings, "COMMERCE_CHECKOUT_ENABLED", True)
    monkeypatch.setattr(settings, "COMMERCE_SHIPPING_MINOR_UNITS", 0)
    monkeypatch.setattr(settings, "COMMERCE_TAX_BASIS_POINTS", 1800)  # 18%

    product, variant = await _create_published_product(
        db_session,
        price_minor_units=250000,
        inventory_tracking_enabled=True,
        stock_quantity=5,
    )
    _, headers_a = await _create_user_with_headers(db_session, "buyer_a")
    _, headers_b = await _create_user_with_headers(db_session, "buyer_b")

    order_payload = {
        "idempotency_key": f"idem-{uuid.uuid4().hex[:12]}",
        "shipping_address": {
            "full_name": "Ananya Rao",
            "phone": "+919876543210",
            "address_line1": "100 Feet Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560038",
            "country": "IN",
        },
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post(
            "/api/v1/cart/items",
            headers=headers_a,
            json={"product_variant_id": str(variant.id), "quantity": 2},
        )

        # Create order
        r1 = await ac.post("/api/v1/orders", headers=headers_a, json=order_payload)
        assert r1.status_code == 201
        order_data = r1.json()
        assert order_data["subtotal_minor_units"] == 500000
        assert order_data["tax_minor_units"] == 90000
        assert order_data["total_minor_units"] == 590000
        assert order_data["items"][0]["sku_snapshot"] == variant.sku
        assert order_data["items"][0]["product_name_snapshot"] == "Powder blue"

        # Idempotent replay returns same order and does NOT decrement stock again
        r2 = await ac.post("/api/v1/orders", headers=headers_a, json=order_payload)
        assert r2.status_code == 201
        assert r2.json()["id"] == order_data["id"]

        # Buyer B cannot read Buyer A's order or reuse idempotency key
        idor = await ac.get(f"/api/v1/orders/{order_data['id']}", headers=headers_b)
        assert idor.status_code == 404
        idem_conflict = await ac.post("/api/v1/orders", headers=headers_b, json=order_payload)
        assert idem_conflict.status_code == 409

    # Verify stock decremented from 5 -> 3 once
    variant_id = variant.id
    db_session.expire_all()
    refreshed_var = (
        await db_session.execute(select(ProductVariant).where(ProductVariant.id == variant_id))
    ).scalar_one()
    assert refreshed_var.stock_quantity == 3

    # Mutating product name afterwards does not alter historical order snapshot
    product.name = "Renamed Collar"
    await db_session.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        hist = await ac.get(f"/api/v1/orders/{order_data['id']}", headers=headers_a)
        assert hist.status_code == 200
        assert hist.json()["items"][0]["product_name_snapshot"] == "Powder blue"


@pytest.mark.asyncio
async def test_inventory_concurrency_prevents_overselling(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """Two concurrent checkouts for 1 remaining unit: exactly one succeeds and one gets 409."""
    monkeypatch.setattr(settings, "COMMERCE_CHECKOUT_ENABLED", True)
    monkeypatch.setattr(settings, "COMMERCE_SHIPPING_MINOR_UNITS", 0)
    monkeypatch.setattr(settings, "COMMERCE_TAX_BASIS_POINTS", 0)

    _, variant = await _create_published_product(
        db_session,
        slug="charcoal",
        name="Charcoal",
        price_minor_units=269900,
        inventory_tracking_enabled=True,
        stock_quantity=1,
    )
    _, headers_1 = await _create_user_with_headers(db_session, "conc_1")
    _, headers_2 = await _create_user_with_headers(db_session, "conc_2")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post(
            "/api/v1/cart/items",
            headers=headers_1,
            json={"product_variant_id": str(variant.id), "quantity": 1},
        )
        await ac.post(
            "/api/v1/cart/items",
            headers=headers_2,
            json={"product_variant_id": str(variant.id), "quantity": 1},
        )

        addr = {
            "full_name": "Buyer",
            "phone": "+919876543210",
            "address_line1": "123 Street",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560001",
            "country": "IN",
        }
        r1, r2 = await asyncio.gather(
            ac.post(
                "/api/v1/orders",
                headers=headers_1,
                json={"idempotency_key": f"conc-1-{uuid.uuid4().hex[:8]}", "shipping_address": addr},
            ),
            ac.post(
                "/api/v1/orders",
                headers=headers_2,
                json={"idempotency_key": f"conc-2-{uuid.uuid4().hex[:8]}", "shipping_address": addr},
            ),
        )
        statuses = sorted([r1.status_code, r2.status_code])
        assert statuses == [201, 409]


# ---------------------------------------------------------------------------
# Payment Abstraction & Webhook Security Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_initiation_disabled_by_default(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """With default UnconfiguredPaymentProvider, payment initiation returns 503."""
    monkeypatch.setattr(settings, "COMMERCE_CHECKOUT_ENABLED", True)
    monkeypatch.setattr(settings, "COMMERCE_SHIPPING_MINOR_UNITS", 0)
    monkeypatch.setattr(settings, "COMMERCE_TAX_BASIS_POINTS", 0)

    _, variant = await _create_published_product(db_session)
    _, headers = await _create_user_with_headers(db_session, "pay_unconf")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post(
            "/api/v1/cart/items",
            headers=headers,
            json={"product_variant_id": str(variant.id), "quantity": 1},
        )
        ord_resp = await ac.post(
            "/api/v1/orders",
            headers=headers,
            json={
                "idempotency_key": f"ord-{uuid.uuid4().hex[:8]}",
                "shipping_address": {
                    "full_name": "Buyer",
                    "phone": "+919876543210",
                    "address_line1": "123 Street",
                    "city": "Bengaluru",
                    "state": "Karnataka",
                    "postal_code": "560001",
                    "country": "IN",
                },
            },
        )
        order_id = ord_resp.json()["id"]

        pay_resp = await ac.post(
            f"/api/v1/orders/{order_id}/payments",
            headers=headers,
            json={"idempotency_key": f"pay-{uuid.uuid4().hex[:8]}"},
        )
        assert pay_resp.status_code == 503


@pytest.mark.asyncio
async def test_fake_payment_flow_webhook_signature_dedup_and_transitions(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """Test payment creation, webhook signature rejection, capture transition, and replay dedup."""
    monkeypatch.setattr(settings, "COMMERCE_CHECKOUT_ENABLED", True)
    monkeypatch.setattr(settings, "COMMERCE_SHIPPING_MINOR_UNITS", 0)
    monkeypatch.setattr(settings, "COMMERCE_TAX_BASIS_POINTS", 0)

    test_secret = "unit-test-webhook-secret"
    app.dependency_overrides[get_payment_provider] = lambda: FakeTestPaymentProvider(
        webhook_secret=test_secret
    )
    try:
        _, variant = await _create_published_product(db_session)
        _, headers = await _create_user_with_headers(db_session, "pay_test")

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            await ac.post(
                "/api/v1/cart/items",
                headers=headers,
                json={"product_variant_id": str(variant.id), "quantity": 1},
            )
            ord_resp = await ac.post(
                "/api/v1/orders",
                headers=headers,
                json={
                    "idempotency_key": f"ord-{uuid.uuid4().hex[:8]}",
                    "shipping_address": {
                        "full_name": "Buyer",
                        "phone": "+919876543210",
                        "address_line1": "123 Street",
                        "city": "Bengaluru",
                        "state": "Karnataka",
                        "postal_code": "560001",
                        "country": "IN",
                    },
                },
            )
            order_id = ord_resp.json()["id"]

            pay_resp = await ac.post(
                f"/api/v1/orders/{order_id}/payments",
                headers=headers,
                json={"idempotency_key": f"pay-{uuid.uuid4().hex[:8]}"},
            )
            assert pay_resp.status_code == 201
            provider_payment_id = pay_resp.json()["payment"]["provider_payment_id"]

            # 1. Invalid webhook signature -> 403
            capture_body = json.dumps(
                {
                    "event_id": "evt_cap_001",
                    "event_type": "payment.captured",
                    "provider_payment_id": provider_payment_id,
                    "payment_status": "captured",
                }
            ).encode()
            bad_wh = await ac.post(
                "/api/v1/webhooks/payments/fake_test",
                content=capture_body,
                headers={"X-Test-Signature": "invalid-sig"},
            )
            assert bad_wh.status_code == 403

            # 2. Valid webhook signature -> processed
            good_sig = hmac.new(
                test_secret.encode(), capture_body, hashlib.sha256
            ).hexdigest()
            ok_wh = await ac.post(
                "/api/v1/webhooks/payments/fake_test",
                content=capture_body,
                headers={"X-Test-Signature": good_sig},
            )
            assert ok_wh.status_code == 200
            assert ok_wh.json()["status"] == "processed"

            # 3. Duplicate webhook event -> duplicate_ignored
            dup_wh = await ac.post(
                "/api/v1/webhooks/payments/fake_test",
                content=capture_body,
                headers={"X-Test-Signature": good_sig},
            )
            assert dup_wh.status_code == 200
            assert dup_wh.json()["status"] == "duplicate_ignored"

            # 4. Verify Order updated to confirmed + captured
            order_check = await ac.get(f"/api/v1/orders/{order_id}", headers=headers)
            assert order_check.json()["payment_status"] == "captured"
            assert order_check.json()["order_status"] == "confirmed"

            # 5. Invalid backward transition (captured -> pending) -> 409
            bad_trans_body = json.dumps(
                {
                    "event_id": "evt_bad_trans_002",
                    "event_type": "payment.pending",
                    "provider_payment_id": provider_payment_id,
                    "payment_status": "pending",
                }
            ).encode()
            bad_trans_sig = hmac.new(
                test_secret.encode(), bad_trans_body, hashlib.sha256
            ).hexdigest()
            bad_trans = await ac.post(
                "/api/v1/webhooks/payments/fake_test",
                content=bad_trans_body,
                headers={"X-Test-Signature": bad_trans_sig},
            )
            assert bad_trans.status_code == 409
    finally:
        app.dependency_overrides.pop(get_payment_provider, None)


@pytest.mark.asyncio
async def test_fresh_cart_add_item_returns_populated_items_immediately(
    db_session: AsyncSession,
):
    """Adding an item to a brand-new user's cart returns populated items and totals on the response."""
    _, variant = await _create_published_product(
        db_session,
        slug="fresh-cart-collar",
        name="Fresh Cart Collar",
        price_minor_units=249900,
    )
    _, headers = await _create_user_with_headers(db_session, "fresh_cart")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post(
            "/api/v1/cart/items",
            headers=headers,
            json={"product_variant_id": str(variant.id), "quantity": 2},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["item_count"] == 2
        assert body["subtotal_minor_units"] == 499800
        assert len(body["items"]) == 1
        assert body["items"][0]["product_variant_id"] == str(variant.id)
        assert body["items"][0]["quantity"] == 2
