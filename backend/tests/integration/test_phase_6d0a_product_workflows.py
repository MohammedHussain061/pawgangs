"""Phase 6D-0A PostgreSQL integration tests: Lost-pet recovery & commerce service-layer enforcement."""

import uuid
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import User
from app.modules.commerce.models import Cart, CartItem, Order, Product, ProductVariant
from app.modules.commerce.payment_provider import UnconfiguredPaymentProvider
from app.modules.commerce.schemas import OrderCreateRequest, ShippingAddressRequest
from app.modules.commerce.services import create_order_from_cart, initiate_order_payment
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import record_finder_scan, resolve_finder_profile
from app.modules.notifications.services import (
    get_owner_unread_count,
    list_owner_notifications,
    mark_notification_as_read,
)
from app.modules.pets.schemas import PetCreateRequest
from app.modules.pets.services import create_pet, update_lost_mode
from app.modules.tags.models import Tag
from app.modules.tags.security import (
    compute_tag_lookup_hmac,
    generate_tag_serial,
    hash_activation_pin,
)
from app.modules.tags.services import assign_tag_to_pet, claim_tag


@pytest.mark.integration
@pytest.mark.asyncio
async def test_lost_pet_recovery_lifecycle_clears_stale_lost_message_and_updates_notifications(
    test_engine: AsyncEngine,
) -> None:
    """Complete recovery flow: lost -> finder scan -> in-app notif read -> found/normal clears lost_message."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    serial = generate_tag_serial()

    async with sf() as db:
        owner = User(
            id=uuid.uuid4(),
            email=f"rec_flow_{uuid.uuid4().hex[:6]}@example.com",
            status="active",
            phone_number="+919876543210",
            phone_verified_at=datetime.now(UTC),
            is_whatsapp_enabled=True,
            whatsapp_alerts_enabled=True,
            public_disclosure_acknowledged_at=datetime.now(UTC),
        )
        tag = Tag(
            id=uuid.uuid4(),
            display_serial=serial,
            serial_lookup_hmac=compute_tag_lookup_hmac(serial),
            activation_pin_hash=hash_activation_pin("1234"),
            state="in_stock",
            failed_pin_attempts=0,
        )
        db.add_all([owner, tag])
        await db.commit()

    async with sf() as db:
        pet = await create_pet(
            db,
            owner_id=owner.id,
            data=PetCreateRequest(name="Coco", species="dog", breed="Poodle"),
        )
        await claim_tag(
            db,
            owner_id=owner.id,
            serial=serial,
            pin="1234",
            public_disclosure_acknowledged=True,
        )
        await assign_tag_to_pet(db, owner_id=owner.id, tag_id=tag.id, pet_id=pet.id)
        lost_pet = await update_lost_mode(
            db,
            pet_id=pet.id,
            owner_id=owner.id,
            pet_status="lost",
            lost_message="Last seen near Indiranagar Metro",
        )
        assert lost_pet.status == "lost"
        assert lost_pet.lost_message == "Last seen near Indiranagar Metro"

        # Finder resolves & shares location
        profile = await resolve_finder_profile(db, serial=serial, client_ip="203.0.113.9")
        assert profile.valid is True
        assert profile.lost_message == "Last seen near Indiranagar Metro"
        assert profile.scan_id is not None

        rec = await record_finder_scan(
            db,
            serial=serial,
            request=FinderScanRecordRequest(
                scan_id=profile.scan_id,
                location_consent="granted",
                latitude=12.9784,
                longitude=77.6408,
            ),
            client_ip="203.0.113.9",
            user_agent="FinderUA",
        )
        assert rec.recorded is True

        # Owner reads in-app notification
        unread = await get_owner_unread_count(db, owner_id=owner.id)
        assert unread.unread_count == 1
        notifs = await list_owner_notifications(db, owner_id=owner.id)
        assert len(notifs) == 1
        await mark_notification_as_read(db, notification_id=notifs[0].id, owner_id=owner.id)
        assert (await get_owner_unread_count(db, owner_id=owner.id)).unread_count == 0

        # Owner marks pet as found -> stale lost_message is cleared
        found_pet = await update_lost_mode(
            db,
            pet_id=pet.id,
            owner_id=owner.id,
            pet_status="found",
            lost_message="Stale distress message should be cleared",
        )
        assert found_pet.status == "found"
        assert found_pet.lost_message is None

        post_profile = await resolve_finder_profile(
            db, serial=serial, client_ip="203.0.113.9", record_scan=False
        )
        assert post_profile.valid is True
        assert post_profile.status == "found"
        assert post_profile.lost_message is None


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("inactive_status", ["pending_deletion", "deleted", "suspended"])
async def test_commerce_order_and_payment_services_reject_inactive_owners(
    test_engine: AsyncEngine,
    inactive_status: str,
) -> None:
    """Direct commerce create_order_from_cart() and initiate_order_payment() enforce require_active_owner()."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)

    async with sf() as db:
        owner = User(
            id=uuid.uuid4(),
            email=f"com_{inactive_status}_{uuid.uuid4().hex[:6]}@example.com",
            status=inactive_status,
        )
        prod = Product(
            id=uuid.uuid4(),
            slug=f"collar-{uuid.uuid4().hex[:6]}",
            name="Test Collar",
            tagline="Smart collar",
            description="Test smart collar",
            category="smart_collar",
            gallery_urls=[],
            highlights=[],
            is_published=True,
            is_active=True,
        )
        var = ProductVariant(
            id=uuid.uuid4(),
            product_id=prod.id,
            sku=f"SKU-{uuid.uuid4().hex[:6]}",
            size="M",
            colour="Charcoal",
            price_minor_units=249900,
            currency="INR",
            inventory_tracking_enabled=True,
            stock_quantity=5,
            is_active=True,
        )
        cart = Cart(id=uuid.uuid4(), user_id=owner.id, status="active")
        item = CartItem(id=uuid.uuid4(), cart_id=cart.id, product_variant_id=var.id, quantity=1)
        order = Order(
            id=uuid.uuid4(),
            user_id=owner.id,
            order_number=f"FUR-TEST-{uuid.uuid4().hex[:6]}",
            order_status="pending",
            payment_status="pending",
            subtotal_minor_units=249900,
            shipping_minor_units=0,
            discount_minor_units=0,
            tax_minor_units=0,
            total_minor_units=249900,
            currency="INR",
            shipping_address_snapshot={"recipient_name": "Test"},
            idempotency_key=f"idem-{uuid.uuid4().hex}",
        )
        db.add_all([owner, prod])
        await db.flush()
        db.add_all([var, cart, order])
        await db.flush()
        db.add(item)
        await db.commit()

    req = OrderCreateRequest(
        idempotency_key=f"new-order-{uuid.uuid4().hex}",
        shipping_address=ShippingAddressRequest(
            full_name="Test Owner",
            phone="+919876543210",
            address_line1="12 MG Road",
            city="Bengaluru",
            state="KA",
            postal_code="560001",
            country="IN",
        ),
    )

    async with sf() as db:
        with (
            patch("app.modules.commerce.services.settings.COMMERCE_CHECKOUT_ENABLED", True),
            patch("app.modules.commerce.services.settings.COMMERCE_SHIPPING_MINOR_UNITS", 0),
            patch("app.modules.commerce.services.settings.COMMERCE_TAX_BASIS_POINTS", 0),
        ):
            with pytest.raises(HTTPException) as exc1:
                await create_order_from_cart(db, user_id=owner.id, request=req)
            assert exc1.value.status_code == 403
            await db.rollback()

            with pytest.raises(HTTPException) as exc2:
                await initiate_order_payment(
                    db,
                    user_id=owner.id,
                    order_id=order.id,
                    idempotency_key=f"pay-{uuid.uuid4().hex}",
                    provider=UnconfiguredPaymentProvider(),
                )
            assert exc2.value.status_code == 403
            await db.rollback()

    # Stock and cart remained untouched
    async with sf() as check_db:
        v_row = (await check_db.execute(select(ProductVariant).where(ProductVariant.id == var.id))).scalar_one()
        assert v_row.stock_quantity == 5
        c_row = (await check_db.execute(select(Cart).where(Cart.id == cart.id))).scalar_one()
        assert c_row.status == "active"
