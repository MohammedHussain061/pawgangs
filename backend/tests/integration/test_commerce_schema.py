"""Database schema integration tests for Furever Commerce models.

Validates table creation, constraints, foreign key behaviors (CASCADE, RESTRICT, SET NULL),
partial unique indexes, check constraints, and purchase-time data immutability.
"""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.auth.models import User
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


@pytest.fixture
async def db_session(test_engine):
    """Provide an isolated async session for database schema tests."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


@pytest.fixture
async def sample_user(db_session: AsyncSession) -> User:
    """Create a sample verified active user for foreign key tests."""
    user = User(
        id=uuid.uuid4(),
        email=f"shopper_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed_pw_test",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_product_and_variant_creation(db_session: AsyncSession):
    """Verify standard creation of products and variants with appropriate types and defaults."""
    product = Product(
        slug="smart-qr-collar-tag-pro",
        name="Smart QR Collar Tag Pro",
        description="Premium waterproof brass tag",
        category="tags",
        is_active=True,
        is_published=True,
    )
    db_session.add(product)
    await db_session.commit()
    await db_session.refresh(product)

    assert product.id is not None
    assert product.created_at is not None
    assert product.is_active is True

    variant = ProductVariant(
        product_id=product.id,
        sku="TAG-BRASS-M",
        size="M",
        colour="Brass",
        price_minor_units=149900,  # ₹1,499.00
        currency="INR",
        inventory_tracking_enabled=True,
        stock_quantity=50,
        is_active=True,
    )
    db_session.add(variant)
    await db_session.commit()
    await db_session.refresh(variant)

    assert variant.id is not None
    assert variant.price_minor_units == 149900
    assert variant.stock_quantity == 50


@pytest.mark.asyncio
async def test_variant_negative_price_rejected(db_session: AsyncSession):
    """Verify check constraint ck_variant_price_positive rejects negative price."""
    product = Product(
        slug="invalid-price-test",
        name="Invalid Price Tag",
        description="Test description for tag",
        category="tags",
    )
    db_session.add(product)
    await db_session.commit()

    variant = ProductVariant(
        product_id=product.id,
        sku="BAD-PRICE-SKU",
        size="Standard",
        colour="Default",
        price_minor_units=-100,  # Negative price should violate constraint
        currency="INR",
    )
    db_session.add(variant)

    with pytest.raises(IntegrityError) as exc_info:
        await db_session.commit()
    assert (
        "ck_variant_price_positive" in str(exc_info.value)
        or "check constraint" in str(exc_info.value).lower()
    )
    await db_session.rollback()


@pytest.mark.asyncio
async def test_variant_duplicate_sku_rejected(db_session: AsyncSession):
    """Verify unique constraint on SKU."""
    product = Product(
        slug="sku-test-product",
        name="SKU Test",
        description="Test description for SKU test",
        category="tags",
    )
    db_session.add(product)
    await db_session.commit()

    v1 = ProductVariant(
        product_id=product.id,
        sku="UNIQUE-SKU-001",
        size="S",
        colour="Red",
        price_minor_units=99900,
    )
    db_session.add(v1)
    await db_session.commit()

    v2 = ProductVariant(
        product_id=product.id,
        sku="UNIQUE-SKU-001",  # Duplicate SKU
        size="M",
        colour="Blue",
        price_minor_units=99900,
    )
    db_session.add(v2)

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_variant_duplicate_size_colour_rejected(db_session: AsyncSession):
    """Verify composite unique constraint uq_variant_product_size_colour."""
    product = Product(
        slug="variant-spec-test",
        name="Variant Spec Test",
        description="Test description for spec test",
        category="tags",
    )
    db_session.add(product)
    await db_session.commit()

    v1 = ProductVariant(
        product_id=product.id,
        sku="SPEC-01",
        size="Large",
        colour="Silver",
        price_minor_units=120000,
    )
    db_session.add(v1)
    await db_session.commit()

    v2 = ProductVariant(
        product_id=product.id,
        sku="SPEC-02",  # Different SKU
        size="Large",  # Identical size & colour for same product
        colour="Silver",
        price_minor_units=120000,
    )
    db_session.add(v2)

    with pytest.raises(IntegrityError) as exc_info:
        await db_session.commit()
    assert (
        "uq_variant_product_size_colour" in str(exc_info.value)
        or "unique" in str(exc_info.value).lower()
    )
    await db_session.rollback()


@pytest.mark.asyncio
async def test_active_cart_per_user_uniqueness(
    db_session: AsyncSession, sample_user: User
):
    """Verify partial unique index allows only ONE active cart per user, but multiple converted/abandoned carts."""
    user_id = sample_user.id

    # First active cart: succeeds
    cart1 = Cart(user_id=user_id, status="active")
    db_session.add(cart1)
    await db_session.commit()
    cart1_id = cart1.id

    # Second active cart for same user: must fail
    cart2 = Cart(user_id=user_id, status="active")
    db_session.add(cart2)
    with pytest.raises(IntegrityError) as exc_info:
        await db_session.commit()
    assert (
        "uq_active_cart_per_user" in str(exc_info.value)
        or "unique" in str(exc_info.value).lower()
    )
    await db_session.rollback()

    # If first cart is converted, user can create a new active cart
    await db_session.execute(
        update(Cart).where(Cart.id == cart1_id).values(status="converted")
    )
    await db_session.commit()

    cart3 = Cart(user_id=user_id, status="active")
    db_session.add(cart3)
    await db_session.commit()
    assert cart3.id is not None


@pytest.mark.asyncio
async def test_cart_item_constraints(db_session: AsyncSession, sample_user: User):
    """Verify cart item quantity check constraint and duplicate variant prevention."""
    user_id = sample_user.id
    product = Product(
        slug="cart-test-prod",
        name="Cart Test",
        description="Test description for cart test",
        category="tags",
    )
    db_session.add(product)
    await db_session.commit()

    variant = ProductVariant(
        product_id=product.id,
        sku="CART-SKU-1",
        size="Standard",
        colour="Gold",
        price_minor_units=50000,
    )
    db_session.add(variant)
    cart = Cart(user_id=user_id, status="active")
    db_session.add(cart)
    await db_session.commit()

    cart_id = cart.id
    variant_id = variant.id

    # Item with valid quantity
    item1 = CartItem(cart_id=cart_id, product_variant_id=variant_id, quantity=2)
    db_session.add(item1)
    await db_session.commit()

    # Duplicate variant in same cart: must fail
    item_dup = CartItem(cart_id=cart_id, product_variant_id=variant_id, quantity=1)
    db_session.add(item_dup)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Quantity <= 0 must fail check constraint
    item_bad_qty = CartItem(cart_id=cart_id, product_variant_id=variant_id, quantity=0)
    db_session.add(item_bad_qty)
    with pytest.raises(IntegrityError) as exc_info:
        await db_session.commit()
    assert (
        "ck_cart_item_quantity_positive" in str(exc_info.value)
        or "check constraint" in str(exc_info.value).lower()
    )
    await db_session.rollback()


@pytest.mark.asyncio
async def test_cart_cascade_and_variant_restrict(
    db_session: AsyncSession, sample_user: User
):
    """Verify deleting a cart cascades to cart items, but deleting a referenced variant is RESTRICTED."""
    user_id = sample_user.id
    product = Product(
        slug="cascade-test-prod",
        name="Cascade Test",
        description="Test description for cascade test",
        category="tags",
    )
    db_session.add(product)
    await db_session.commit()

    variant = ProductVariant(
        product_id=product.id,
        sku="CASCADE-SKU-1",
        size="M",
        colour="Black",
        price_minor_units=60000,
    )
    db_session.add(variant)
    cart = Cart(user_id=user_id, status="active")
    db_session.add(cart)
    await db_session.commit()

    item = CartItem(cart_id=cart.id, product_variant_id=variant.id, quantity=1)
    db_session.add(item)
    await db_session.commit()

    variant_id = variant.id
    cart_id = cart.id
    item_id = item.id

    # Attempt to delete referenced variant: should be RESTRICTED by foreign key
    with pytest.raises(IntegrityError):
        await db_session.execute(
            delete(ProductVariant).where(ProductVariant.id == variant_id)
        )
        await db_session.commit()
    await db_session.rollback()

    # Deleting cart cascades to cart_items
    await db_session.execute(delete(Cart).where(Cart.id == cart_id))
    await db_session.commit()

    # Cart item should now be gone
    res = await db_session.execute(select(CartItem).where(CartItem.id == item_id))
    assert res.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_order_creation_and_snapshots(
    db_session: AsyncSession, sample_user: User
):
    """Verify order and order item creation, JSONB snapshot, and immutable snapshotted fields."""
    user_id = sample_user.id
    product = Product(
        slug="order-prod-01",
        name="Order Product",
        description="Test description for order product",
        category="accessories",
    )
    db_session.add(product)
    await db_session.commit()

    variant = ProductVariant(
        product_id=product.id,
        sku="ORDER-SKU-01",
        size="OneSize",
        colour="Midnight Blue",
        price_minor_units=250000,
    )
    db_session.add(variant)
    await db_session.commit()

    product_id = product.id
    variant_id = variant.id

    order = Order(
        user_id=user_id,
        order_number="FUR-ORD-202611-0001",
        order_status="confirmed",
        payment_status="captured",
        subtotal_minor_units=250000,
        shipping_minor_units=0,
        discount_minor_units=0,
        tax_minor_units=45000,
        total_minor_units=295000,
        currency="INR",
        shipping_address_snapshot={
            "full_name": "Demo Shopper",
            "address_line1": "123 Pet Lane",
            "city": "Bengaluru",
            "postal_code": "560001",
            "country": "IN",
        },
        idempotency_key="idemp_order_test_001",
    )
    db_session.add(order)
    await db_session.flush()

    order_item = OrderItem(
        order_id=order.id,
        product_id=product_id,
        product_variant_id=variant_id,
        product_name_snapshot="Order Product",
        sku_snapshot="ORDER-SKU-01",
        selected_size="OneSize",
        selected_colour="Midnight Blue",
        quantity=1,
        unit_price_minor_units=250000,
        total_minor_units=250000,
    )
    db_session.add(order_item)
    await db_session.commit()

    order_item_id = order_item.id

    # Now verify SET NULL behavior when catalog product/variant are deleted
    await db_session.execute(
        delete(ProductVariant).where(ProductVariant.id == variant_id)
    )
    await db_session.execute(delete(Product).where(Product.id == product_id))
    await db_session.commit()

    # Expire session cache and query order item: product_id and product_variant_id are NULL, snapshots intact!
    db_session.expire_all()
    res = await db_session.execute(
        select(OrderItem).where(OrderItem.id == order_item_id)
    )
    reloaded_item = res.scalar_one()
    assert reloaded_item.product_id is None
    assert reloaded_item.product_variant_id is None
    assert reloaded_item.product_name_snapshot == "Order Product"
    assert reloaded_item.sku_snapshot == "ORDER-SKU-01"
    assert reloaded_item.unit_price_minor_units == 250000
    assert reloaded_item.total_minor_units == 250000


@pytest.mark.asyncio
async def test_order_user_delete_restricted(
    db_session: AsyncSession, sample_user: User
):
    """Verify that deleting a user with existing orders is RESTRICTED to protect audit history."""
    user_id = sample_user.id
    order = Order(
        user_id=user_id,
        order_number="FUR-ORD-RESTRICT-TEST",
        order_status="pending",
        payment_status="pending",
        subtotal_minor_units=10000,
        shipping_minor_units=0,
        discount_minor_units=0,
        tax_minor_units=0,
        total_minor_units=10000,
        currency="INR",
        shipping_address_snapshot={"city": "Mumbai"},
        idempotency_key="idemp_restrict_test",
    )
    db_session.add(order)
    await db_session.commit()

    # Attempt to delete the customer user: must fail with IntegrityError
    with pytest.raises(IntegrityError):
        await db_session.execute(delete(User).where(User.id == user_id))
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_order_check_constraints(db_session: AsyncSession, sample_user: User):
    """Verify order check constraints: invalid status and negative total rejected."""
    user_id = sample_user.id

    # Invalid order_status rejected
    order_bad_status = Order(
        user_id=user_id,
        order_number="ORD-BAD-STATUS",
        order_status="not_a_valid_status",
        payment_status="pending",
        subtotal_minor_units=1000,
        shipping_minor_units=0,
        discount_minor_units=0,
        tax_minor_units=0,
        total_minor_units=1000,
        currency="INR",
        shipping_address_snapshot={},
        idempotency_key="idemp_bad_status",
    )
    db_session.add(order_bad_status)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Negative total rejected
    order_neg_total = Order(
        user_id=user_id,
        order_number="ORD-NEG-TOTAL",
        order_status="pending",
        payment_status="pending",
        subtotal_minor_units=1000,
        shipping_minor_units=0,
        discount_minor_units=0,
        tax_minor_units=0,
        total_minor_units=-500,
        currency="INR",
        shipping_address_snapshot={},
        idempotency_key="idemp_neg_total",
    )
    db_session.add(order_neg_total)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_payment_and_webhook_constraints(
    db_session: AsyncSession, sample_user: User
):
    """Verify payment record creation, status constraints, and webhook idempotency constraints."""
    user_id = sample_user.id
    order = Order(
        user_id=user_id,
        order_number="FUR-ORD-PAY-TEST",
        order_status="pending",
        payment_status="pending",
        subtotal_minor_units=100000,
        shipping_minor_units=0,
        discount_minor_units=0,
        tax_minor_units=0,
        total_minor_units=100000,
        currency="INR",
        shipping_address_snapshot={},
        idempotency_key="idemp_pay_test",
    )
    db_session.add(order)
    await db_session.commit()

    payment = Payment(
        order_id=order.id,
        provider="mock_payment",
        provider_payment_id="pay_mock_12345",
        provider_order_id="order_mock_67890",
        amount_minor_units=100000,
        currency="INR",
        payment_status="authorized",
        idempotency_key="idemp_pay_rec_001",
    )
    db_session.add(payment)
    await db_session.commit()
    assert payment.id is not None

    # Test payment check constraint (negative amount)
    bad_payment = Payment(
        order_id=order.id,
        provider="mock_payment",
        amount_minor_units=-500,
        currency="INR",
        payment_status="pending",
        idempotency_key="idemp_pay_rec_002",
    )
    db_session.add(bad_payment)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Webhook event idempotency constraint: (provider, provider_event_id)
    wh1 = PaymentWebhookEvent(
        provider="mock_gateway",
        provider_event_id="evt_001",
        event_type="payment.captured",
        processing_status="received",
        payload_hash="a" * 64,
    )
    db_session.add(wh1)
    await db_session.commit()

    wh_dup = PaymentWebhookEvent(
        provider="mock_gateway",
        provider_event_id="evt_001",  # Same provider and event id
        event_type="payment.captured",
        processing_status="processed",
        payload_hash="b" * 64,
    )
    db_session.add(wh_dup)
    with pytest.raises(IntegrityError) as exc_info:
        await db_session.commit()
    assert (
        "uq_payment_webhook_provider_event" in str(exc_info.value)
        or "unique" in str(exc_info.value).lower()
    )
    await db_session.rollback()
