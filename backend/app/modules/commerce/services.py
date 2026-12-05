"""Business logic for Furever commerce: catalogue, cart, orders, inventory, payments, webhooks."""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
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
from app.modules.commerce.payment_provider import PaymentProvider
from app.modules.commerce.schemas import (
    CartItemResponse,
    CartResponse,
    CommerceConfigResponse,
    OrderCreateRequest,
    OrderResponse,
    PaymentInitiateResponse,
    PaymentResponse,
    PaymentVerifyRequest,
    PaymentVerifyResponse,
    ProductDetailResponse,
    ProductListResponse,
    ProductSummaryResponse,
    ProductVariantResponse,
    WebhookAckResponse,
)

# Allowed payment status state machine transitions
ALLOWED_PAYMENT_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"authorized", "captured", "failed", "cancelled"},
    "authorized": {"captured", "failed", "cancelled"},
    "captured": {"partially_refunded", "refunded"},
    "partially_refunded": {"refunded"},
    "failed": set(),
    "cancelled": set(),
    "refunded": set(),
}


def _variant_in_stock(variant: ProductVariant) -> bool:
    if not variant.inventory_tracking_enabled:
        return True
    return variant.stock_quantity is not None and variant.stock_quantity > 0


def _to_variant_response(variant: ProductVariant) -> ProductVariantResponse:
    return ProductVariantResponse(
        id=variant.id,
        sku=variant.sku,
        size=variant.size,
        colour=variant.colour,
        price_minor_units=variant.price_minor_units,
        currency=variant.currency,
        inventory_tracking_enabled=variant.inventory_tracking_enabled,
        stock_quantity=variant.stock_quantity,
        in_stock=_variant_in_stock(variant),
        is_active=variant.is_active,
    )


def _active_variants(product: Product) -> list[ProductVariant]:
    return [v for v in product.variants if v.is_active]


def _unique_ordered(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for val in values:
        if val not in seen:
            seen.add(val)
            out.append(val)
    return out


# ---------------------------------------------------------------------------
# Product Catalogue
# ---------------------------------------------------------------------------


async def list_published_products(
    db: AsyncSession,
    *,
    category: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> ProductListResponse:
    """Return published and active products with active variants."""
    base_filter: list[Any] = [Product.is_published.is_(True), Product.is_active.is_(True)]
    if category:
        base_filter.append(Product.category == category)

    count_stmt = select(func.count()).select_from(Product).where(*base_filter)
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt = (
        select(Product)
        .options(selectinload(Product.variants))
        .where(*base_filter)
        .order_by(Product.created_at.asc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 100)))
    )
    products = list((await db.execute(stmt)).scalars().all())

    items: list[ProductSummaryResponse] = []
    for prod in products:
        active_vars = _active_variants(prod)
        var_responses = [_to_variant_response(v) for v in active_vars]
        min_price = min((v.price_minor_units for v in active_vars), default=0)
        currency = active_vars[0].currency if active_vars else "INR"
        items.append(
            ProductSummaryResponse(
                id=prod.id,
                slug=prod.slug,
                name=prod.name,
                tagline=prod.tagline,
                description=prod.description,
                category=prod.category,
                image_url=prod.image_url,
                gallery_urls=list(prod.gallery_urls or []),
                highlights=list(prod.highlights or []),
                available_sizes=_unique_ordered([v.size for v in active_vars]),
                available_colours=_unique_ordered([v.colour for v in active_vars]),
                min_price_minor_units=min_price,
                currency=currency,
                variants=var_responses,
            )
        )

    return ProductListResponse(items=items, total=total, limit=limit, offset=offset)


async def get_published_product_by_slug(
    db: AsyncSession, *, slug: str
) -> ProductDetailResponse:
    """Retrieve a single published & active product by slug."""
    stmt = (
        select(Product)
        .options(selectinload(Product.variants))
        .where(
            Product.slug == slug,
            Product.is_published.is_(True),
            Product.is_active.is_(True),
        )
    )
    prod = (await db.execute(stmt)).scalar_one_or_none()
    if not prod:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )

    active_vars = _active_variants(prod)
    return ProductDetailResponse(
        id=prod.id,
        slug=prod.slug,
        name=prod.name,
        tagline=prod.tagline,
        description=prod.description,
        category=prod.category,
        image_url=prod.image_url,
        gallery_urls=list(prod.gallery_urls or []),
        highlights=list(prod.highlights or []),
        available_sizes=_unique_ordered([v.size for v in active_vars]),
        available_colours=_unique_ordered([v.colour for v in active_vars]),
        variants=[_to_variant_response(v) for v in active_vars],
    )


# ---------------------------------------------------------------------------
# Shopping Cart
# ---------------------------------------------------------------------------


async def _load_active_cart(db: AsyncSession, user_id: uuid.UUID) -> Cart | None:
    stmt = (
        select(Cart)
        .options(
            selectinload(Cart.items)
            .selectinload(CartItem.variant)
            .selectinload(ProductVariant.product)
        )
        .where(Cart.user_id == user_id, Cart.status == "active")
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_or_create_active_cart(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    commit: bool = True,
) -> Cart:
    """Return the user's active cart, creating one if none exists."""
    cart = await _load_active_cart(db, user_id)
    if cart:
        return cart

    new_cart = Cart(user_id=user_id, status="active")
    if commit:
        db.add(new_cart)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            existing = await _load_active_cart(db, user_id)
            if existing:
                return existing
            raise
    else:
        try:
            async with db.begin_nested():
                db.add(new_cart)
                await db.flush()
        except IntegrityError:
            existing = await _load_active_cart(db, user_id)
            if existing:
                return existing
            raise

    loaded = await _load_active_cart(db, user_id)
    assert loaded is not None
    return loaded


def build_cart_response(cart: Cart) -> CartResponse:
    """Compute cart totals server-side from live variant prices."""
    item_responses: list[CartItemResponse] = []
    subtotal = 0
    total_qty = 0
    currency = "INR"

    for item in cart.items:
        variant = item.variant
        product = variant.product
        line_total = variant.price_minor_units * item.quantity
        subtotal += line_total
        total_qty += item.quantity
        currency = variant.currency
        item_responses.append(
            CartItemResponse(
                id=item.id,
                product_variant_id=variant.id,
                product_id=product.id,
                product_slug=product.slug,
                product_name=product.name,
                product_image_url=product.image_url,
                sku=variant.sku,
                size=variant.size,
                colour=variant.colour,
                quantity=item.quantity,
                unit_price_minor_units=variant.price_minor_units,
                line_total_minor_units=line_total,
                currency=variant.currency,
                in_stock=_variant_in_stock(variant),
            )
        )

    return CartResponse(
        id=cart.id,
        status=cart.status,
        currency=currency,
        item_count=total_qty,
        subtotal_minor_units=subtotal,
        items=item_responses,
        updated_at=cart.updated_at,
    )


async def add_cart_item(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    product_variant_id: uuid.UUID,
    quantity: int,
) -> CartResponse:
    """Add or increment a variant in the user's active cart."""
    if quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Quantity must be greater than zero.",
        )

    var_stmt = (
        select(ProductVariant)
        .options(selectinload(ProductVariant.product))
        .where(ProductVariant.id == product_variant_id)
    )
    variant = (await db.execute(var_stmt)).scalar_one_or_none()
    if (
        not variant
        or not variant.is_active
        or not variant.product.is_active
        or not variant.product.is_published
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product variant is unavailable.",
        )

    cart = await get_or_create_active_cart(db, user_id, commit=False)

    existing_item = next(
        (i for i in cart.items if i.product_variant_id == product_variant_id), None
    )
    new_quantity = (existing_item.quantity + quantity) if existing_item else quantity
    if new_quantity > 99:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Maximum quantity per item is 99.",
        )

    if variant.inventory_tracking_enabled and (
        variant.stock_quantity is None or variant.stock_quantity < new_quantity
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Insufficient stock for SKU {variant.sku}.",
        )

    if existing_item:
        existing_item.quantity = new_quantity
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                product_variant_id=variant.id,
                quantity=quantity,
            )
        )

    cart.updated_at = datetime.now(UTC)
    await db.commit()
    refreshed = await _load_active_cart(db, user_id)
    assert refreshed is not None
    return build_cart_response(refreshed)


async def update_cart_item(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
    quantity: int,
) -> CartResponse:
    """Update quantity of a cart item owned by the authenticated user."""
    if quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Quantity must be greater than zero.",
        )

    stmt = (
        select(CartItem)
        .join(Cart, Cart.id == CartItem.cart_id)
        .options(
            selectinload(CartItem.variant).selectinload(ProductVariant.product)
        )
        .where(
            CartItem.id == item_id,
            Cart.user_id == user_id,
            Cart.status == "active",
        )
    )
    item = (await db.execute(stmt)).scalar_one_or_none()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart item not found.",
        )

    variant = item.variant
    if (
        not variant.is_active
        or not variant.product.is_active
        or not variant.product.is_published
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product variant is no longer available.",
        )

    if variant.inventory_tracking_enabled and (
        variant.stock_quantity is None or variant.stock_quantity < quantity
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Insufficient stock for SKU {variant.sku}.",
        )

    item.quantity = quantity
    await db.commit()
    refreshed = await _load_active_cart(db, user_id)
    assert refreshed is not None
    return build_cart_response(refreshed)


async def remove_cart_item(
    db: AsyncSession, *, user_id: uuid.UUID, item_id: uuid.UUID
) -> CartResponse:
    """Remove a single line item from the authenticated user's active cart."""
    stmt = (
        select(CartItem)
        .join(Cart, Cart.id == CartItem.cart_id)
        .where(
            CartItem.id == item_id,
            Cart.user_id == user_id,
            Cart.status == "active",
        )
    )
    item = (await db.execute(stmt)).scalar_one_or_none()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart item not found.",
        )

    await db.delete(item)
    await db.commit()
    cart = await get_or_create_active_cart(db, user_id, commit=False)
    return build_cart_response(cart)


async def clear_cart(db: AsyncSession, *, user_id: uuid.UUID) -> CartResponse:
    """Clear all items from the authenticated user's active cart."""
    cart = await get_or_create_active_cart(db, user_id, commit=False)
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    await db.commit()
    db.expire_all()
    refreshed = await get_or_create_active_cart(db, user_id)
    return build_cart_response(refreshed)


# ---------------------------------------------------------------------------
# Orders & Inventory Concurrency
# ---------------------------------------------------------------------------


def _ensure_checkout_configured() -> tuple[int, int]:
    """Validate that mandatory commercial rules (checkout, shipping, tax) are configured.

    Never invents shipping charges or tax percentages.
    """
    if not settings.COMMERCE_CHECKOUT_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Checkout is currently disabled pending commercial shipping and tax configuration.",
        )
    if settings.COMMERCE_SHIPPING_MINOR_UNITS is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Shipping rules are not configured; checkout cannot proceed.",
        )
    if settings.COMMERCE_TAX_BASIS_POINTS is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Tax rules are not configured; checkout cannot proceed.",
        )
    return settings.COMMERCE_SHIPPING_MINOR_UNITS, settings.COMMERCE_TAX_BASIS_POINTS


def generate_guest_access_token() -> tuple[str, str]:
    """Generate a high-entropy guest order access token and its SHA-256 hex digest."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    return raw_token, token_hash


def verify_guest_access_token(raw_token: str | None, stored_hash: str | None) -> bool:
    """Constant-time verification of a guest order access token against its stored SHA-256 hash."""
    if not raw_token or not stored_hash:
        return False
    candidate_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    return hmac.compare_digest(candidate_hash, stored_hash)


def _authorize_order_access(
    order: Order | None,
    *,
    user_id: uuid.UUID | None,
    guest_token: str | None,
) -> Order:
    """Enforce strict authenticated-owner or guest-token authorization for an order."""
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )

    if order.user_id is not None:
        if user_id is None or order.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order not found.",
            )
        return order

    # Guest order (user_id is None): require valid order-bound guest access token
    if not verify_guest_access_token(guest_token, order.guest_access_token_hash):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )
    return order


async def create_order_from_cart(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    request: OrderCreateRequest,
) -> OrderResponse:
    """Transactionally convert an authenticated user's active cart into an immutable Order."""
    order_res, _ = await create_order_with_guest_token(
        db, user_id=user_id, request=request
    )
    return order_res


async def create_order_with_guest_token(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    request: OrderCreateRequest,
    guest_token: str | None = None,
) -> tuple[OrderResponse, str | None]:
    """Transactionally create an authenticated or guest order; returns (OrderResponse, raw_guest_token)."""
    # 1. Idempotency check
    idem_stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payments))
        .where(Order.idempotency_key == request.idempotency_key)
    )
    existing_order = (await db.execute(idem_stmt)).scalar_one_or_none()
    if existing_order:
        if existing_order.user_id is not None:
            if user_id is None or existing_order.user_id != user_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency key belongs to another request.",
                )
            return OrderResponse.model_validate(existing_order, from_attributes=True), None
        # Guest order idempotent replay requires matching guest token
        if not verify_guest_access_token(guest_token, existing_order.guest_access_token_hash):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key belongs to another request.",
            )
        return OrderResponse.model_validate(existing_order, from_attributes=True), None

    # 2. Enforce active owner under users FOR SHARE FIRST for authenticated orders
    if user_id is not None:
        from app.modules.auth.security import require_active_owner

        await require_active_owner(db, user_id)
    else:
        if request.items is None or not request.items:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Your shopping cart is empty.",
            )
        if not request.shipping_address.email:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Email is required for guest checkout.",
            )

    # 3. Verify commercial rules are configured
    shipping_minor_units, tax_basis_points = _ensure_checkout_configured()

    # 4. Lock active cart OR resolve direct items against DB
    cart: Cart | None = None
    requested_lines: list[tuple[uuid.UUID, int]] = []
    if request.items is not None:
        if not request.items:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Your shopping cart is empty.",
            )
        merged_qty: dict[uuid.UUID, int] = {}
        for line in request.items:
            variant_id = line.product_variant_id
            if variant_id is None:
                lookup = (
                    select(ProductVariant.id)
                    .join(Product, ProductVariant.product_id == Product.id)
                    .where(
                        Product.slug == str(line.slug).strip(),
                        ProductVariant.size == str(line.size).strip(),
                        Product.is_active.is_(True),
                        Product.is_published.is_(True),
                        ProductVariant.is_active.is_(True),
                    )
                )
                variant_id = (await db.execute(lookup)).scalar_one_or_none()
                if variant_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Requested product '{line.slug}' ({line.size}) is unavailable.",
                    )
            merged_qty[variant_id] = merged_qty.get(variant_id, 0) + line.quantity
        requested_lines = list(merged_qty.items())
    else:
        cart_stmt = (
            select(Cart)
            .options(selectinload(Cart.items))
            .where(Cart.user_id == user_id, Cart.status == "active")
            .with_for_update()
        )
        cart = (await db.execute(cart_stmt)).scalar_one_or_none()
        if not cart or not cart.items:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Your shopping cart is empty.",
            )
        requested_lines = [(item.product_variant_id, item.quantity) for item in cart.items]

    # 5. Lock variants in deterministic UUID order to prevent deadlocks & overselling
    variant_ids = sorted({vid for vid, _ in requested_lines})
    vars_stmt = (
        select(ProductVariant)
        .options(selectinload(ProductVariant.product))
        .where(ProductVariant.id.in_(variant_ids))
        .order_by(ProductVariant.id.asc())
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    locked_variants = {
        v.id: v for v in (await db.execute(vars_stmt)).scalars().all()
    }

    subtotal_minor_units = 0
    currencies: set[str] = set()
    order_items_to_create: list[OrderItem] = []

    for variant_id, qty in requested_lines:
        variant = locked_variants.get(variant_id)
        if (
            not variant
            or not variant.is_active
            or not variant.product.is_active
            or not variant.product.is_published
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="One or more items in your cart are no longer available.",
            )

        if qty <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cart item quantity must be positive.",
            )

        if variant.inventory_tracking_enabled:
            if variant.stock_quantity is None or variant.stock_quantity < qty:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient stock for SKU {variant.sku}.",
                )
            variant.stock_quantity -= qty

        line_total = variant.price_minor_units * qty
        subtotal_minor_units += line_total
        currencies.add(variant.currency)

        order_items_to_create.append(
            OrderItem(
                product_id=variant.product_id,
                product_variant_id=variant.id,
                product_name_snapshot=variant.product.name,
                sku_snapshot=variant.sku,
                selected_size=variant.size,
                selected_colour=variant.colour,
                quantity=qty,
                unit_price_minor_units=variant.price_minor_units,
                total_minor_units=line_total,
            )
        )

    if len(currencies) != 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Mixed currencies in a single order are not supported.",
        )

    currency = next(iter(currencies))
    tax_inclusive = settings.COMMERCE_TAX_INCLUSIVE
    if tax_inclusive:
        tax_minor_units = (
            (subtotal_minor_units * tax_basis_points) // (10000 + tax_basis_points)
            if tax_basis_points > 0
            else 0
        )
        discount_minor_units = 0
        total_minor_units = (
            subtotal_minor_units + shipping_minor_units - discount_minor_units
        )
    else:
        tax_minor_units = (subtotal_minor_units * tax_basis_points) // 10000
        discount_minor_units = 0
        total_minor_units = (
            subtotal_minor_units + shipping_minor_units + tax_minor_units - discount_minor_units
        )

    now = datetime.now(UTC)
    order_number = f"FUR-{now:%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
    shipping_snapshot = request.shipping_address.model_dump(mode="json")
    shipping_snapshot["tax_inclusive"] = tax_inclusive
    if request.payment_preference:
        shipping_snapshot["payment_preference"] = request.payment_preference

    raw_guest_token: str | None = None
    guest_token_hash: str | None = None
    guest_email: str | None = None
    guest_phone: str | None = None
    if user_id is None:
        raw_guest_token, guest_token_hash = generate_guest_access_token()
        guest_email = str(request.shipping_address.email).strip().lower()
        guest_phone = request.shipping_address.phone

    order = Order(
        user_id=user_id,
        guest_email=guest_email,
        guest_phone=guest_phone,
        guest_access_token_hash=guest_token_hash,
        order_number=order_number,
        order_status="pending",
        payment_status="pending",
        subtotal_minor_units=subtotal_minor_units,
        shipping_minor_units=shipping_minor_units,
        discount_minor_units=discount_minor_units,
        tax_minor_units=tax_minor_units,
        total_minor_units=total_minor_units,
        currency=currency,
        shipping_address_snapshot=shipping_snapshot,
        idempotency_key=request.idempotency_key,
        items=order_items_to_create,
    )
    db.add(order)
    if cart is not None:
        cart.status = "converted"

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        replay = (await db.execute(idem_stmt)).scalar_one_or_none()
        if replay and user_id is not None and replay.user_id == user_id:
            return OrderResponse.model_validate(replay, from_attributes=True), None
        raise

    reloaded = (await db.execute(idem_stmt)).scalar_one()
    return OrderResponse.model_validate(reloaded, from_attributes=True), raw_guest_token


_VALID_ORDER_STATUSES = frozenset(
    {"pending", "confirmed", "processing", "shipped", "delivered", "cancelled"}
)
_VALID_PAYMENT_STATUSES = frozenset(
    {
        "pending",
        "authorized",
        "captured",
        "failed",
        "cancelled",
        "partially_refunded",
        "refunded",
    }
)


async def list_orders(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    limit: int = 20,
    offset: int = 0,
    order_status: str | None = None,
    payment_status: str | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
) -> tuple[list[OrderResponse], int]:
    """Return paginated orders owned by the authenticated customer."""
    filters = [Order.user_id == user_id]
    if order_status and order_status.strip():
        normalized_order_status = order_status.strip().lower()
        if normalized_order_status not in _VALID_ORDER_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid order_status filter: {order_status}",
            )
        filters.append(Order.order_status == normalized_order_status)
    if payment_status and payment_status.strip():
        normalized_payment_status = payment_status.strip().lower()
        if normalized_payment_status not in _VALID_PAYMENT_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid payment_status filter: {payment_status}",
            )
        filters.append(Order.payment_status == normalized_payment_status)
    if created_after is not None:
        filters.append(Order.created_at >= created_after)
    if created_before is not None:
        filters.append(Order.created_at < created_before)

    count_stmt = select(func.count()).select_from(Order).where(*filters)
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payments))
        .where(*filters)
        .order_by(Order.created_at.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 100)))
    )
    orders = list((await db.execute(stmt)).scalars().all())
    return [OrderResponse.model_validate(o, from_attributes=True) for o in orders], total


async def get_order(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    order_id: uuid.UUID,
    guest_token: str | None = None,
) -> OrderResponse:
    """Retrieve a single order for its authenticated owner or authorized guest token."""
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payments))
        .where(Order.id == order_id)
    )
    order = _authorize_order_access(
        (await db.execute(stmt)).scalar_one_or_none(),
        user_id=user_id,
        guest_token=guest_token,
    )
    return OrderResponse.model_validate(order, from_attributes=True)


# ---------------------------------------------------------------------------
# Payments & Webhooks
# ---------------------------------------------------------------------------


async def initiate_order_payment(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    order_id: uuid.UUID,
    idempotency_key: str,
    provider: PaymentProvider,
    guest_token: str | None = None,
) -> PaymentInitiateResponse:
    """Initiate a payment attempt for an authorized authenticated or guest order."""
    if user_id is not None:
        from app.modules.auth.security import require_active_owner

        await require_active_owner(db, user_id)

    order_stmt = select(Order).where(Order.id == order_id)
    order = _authorize_order_access(
        (await db.execute(order_stmt)).scalar_one_or_none(),
        user_id=user_id,
        guest_token=guest_token,
    )

    if order.payment_status in {"captured", "refunded", "partially_refunded"} or order.order_status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order cannot accept new payments in status '{order.payment_status}'.",
        )

    # Idempotency check on Payment
    idem_stmt = select(Payment).where(Payment.idempotency_key == idempotency_key)
    existing_pay = (await db.execute(idem_stmt)).scalar_one_or_none()
    if existing_pay:
        if existing_pay.order_id != order.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payment idempotency key conflict.",
            )
        return PaymentInitiateResponse(
            payment=PaymentResponse.model_validate(existing_pay, from_attributes=True),
            provider_checkout_payload={
                "provider": existing_pay.provider,
                "provider_order_id": existing_pay.provider_order_id,
                "amount_minor_units": existing_pay.amount_minor_units,
                "currency": existing_pay.currency,
            },
        )

    result = await provider.initiate_payment(
        order_id=order.id,
        order_number=order.order_number,
        amount_minor_units=order.total_minor_units,
        currency=order.currency,
        idempotency_key=idempotency_key,
    )

    payment = Payment(
        order_id=order.id,
        provider=result.provider,
        provider_payment_id=result.provider_payment_id,
        provider_order_id=result.provider_order_id,
        amount_minor_units=order.total_minor_units,
        currency=order.currency,
        payment_status=result.payment_status,
        idempotency_key=idempotency_key,
    )
    db.add(payment)
    await db.commit()
    await db.refresh(payment)

    return PaymentInitiateResponse(
        payment=PaymentResponse.model_validate(payment, from_attributes=True),
        provider_checkout_payload=result.checkout_payload,
    )


async def list_order_payments(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    order_id: uuid.UUID,
    guest_token: str | None = None,
) -> list[PaymentResponse]:
    """List payment attempts for an authorized authenticated or guest order."""
    order_stmt = select(Order).where(Order.id == order_id)
    _authorize_order_access(
        (await db.execute(order_stmt)).scalar_one_or_none(),
        user_id=user_id,
        guest_token=guest_token,
    )

    pay_stmt = (
        select(Payment)
        .where(Payment.order_id == order_id)
        .order_by(Payment.created_at.desc())
    )
    payments = list((await db.execute(pay_stmt)).scalars().all())
    return [PaymentResponse.model_validate(p, from_attributes=True) for p in payments]


async def _clear_user_active_cart(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Clear items from any active cart belonging to the customer once payment is captured."""
    cart_stmt = select(Cart.id).where(Cart.user_id == user_id, Cart.status == "active")
    cart_id = (await db.execute(cart_stmt)).scalar_one_or_none()
    if cart_id is not None:
        await db.execute(delete(CartItem).where(CartItem.cart_id == cart_id))


def get_commerce_config(provider: PaymentProvider) -> CommerceConfigResponse:
    """Return non-sensitive checkout & payment mode configuration."""
    mode = "disabled"
    if settings.COMMERCE_CHECKOUT_ENABLED:
        mode = "disabled" if provider.provider_name == "unconfigured" else provider.provider_name
    return CommerceConfigResponse(
        checkout_enabled=settings.COMMERCE_CHECKOUT_ENABLED,
        payment_mode=mode,
        currency="INR",
        shipping_minor_units=settings.COMMERCE_SHIPPING_MINOR_UNITS,
        tax_basis_points=settings.COMMERCE_TAX_BASIS_POINTS,
        tax_inclusive=settings.COMMERCE_TAX_INCLUSIVE,
    )


async def verify_order_payment(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    order_id: uuid.UUID,
    request: PaymentVerifyRequest,
    provider: PaymentProvider,
    guest_token: str | None = None,
) -> PaymentVerifyResponse:
    """Verify Razorpay signature (or local mock outcome) and reconcile order/payment status."""
    if user_id is not None:
        from app.modules.auth.security import require_active_owner

        await require_active_owner(db, user_id)

    order_stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payments))
        .where(Order.id == order_id)
        .with_for_update()
    )
    order = _authorize_order_access(
        (await db.execute(order_stmt)).scalar_one_or_none(),
        user_id=user_id,
        guest_token=guest_token,
    )

    pay_stmt = (
        select(Payment)
        .where(
            Payment.order_id == order.id,
            Payment.provider_order_id == request.provider_order_id,
        )
        .with_for_update()
    )
    payment = (await db.execute(pay_stmt)).scalar_one_or_none()
    if not payment:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Submitted provider order ID does not match this order.",
        )

    if payment.provider != provider.provider_name:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payment provider mismatch: expected '{payment.provider}'.",
        )

    # Idempotent replay if already captured for the same payment ID
    if (
        payment.payment_status == "captured"
        and payment.provider_payment_id == request.provider_payment_id
    ):
        return PaymentVerifyResponse(
            verified=True,
            is_test_payment=payment.provider == "mock",
            order=OrderResponse.model_validate(order, from_attributes=True),
            payment=PaymentResponse.model_validate(payment, from_attributes=True),
        )

    if payment.payment_status in {"captured", "refunded", "partially_refunded"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order has already been settled with a different payment.",
        )

    is_test = provider.provider_name == "mock"
    if is_test:
        if settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Mock payments are forbidden in production.",
            )
        outcome = request.mock_outcome or "success"
        if outcome == "failed":
            payment.provider_payment_id = request.provider_payment_id
            payment.payment_status = "failed"
            payment.failure_reason_code = "mock_payment_failed"
            order.payment_status = "failed"
            await db.commit()
            await db.refresh(order)
            await db.refresh(payment)
            return PaymentVerifyResponse(
                verified=False,
                is_test_payment=True,
                order=OrderResponse.model_validate(order, from_attributes=True),
                payment=PaymentResponse.model_validate(payment, from_attributes=True),
            )
        if outcome == "cancelled":
            payment.provider_payment_id = request.provider_payment_id
            payment.payment_status = "cancelled"
            payment.failure_reason_code = "mock_payment_cancelled"
            order.payment_status = "cancelled"
            await db.commit()
            await db.refresh(order)
            await db.refresh(payment)
            return PaymentVerifyResponse(
                verified=False,
                is_test_payment=True,
                order=OrderResponse.model_validate(order, from_attributes=True),
                payment=PaymentResponse.model_validate(payment, from_attributes=True),
            )

        payment.provider_payment_id = request.provider_payment_id
        payment.payment_status = "captured"
        order.payment_status = "captured"
        if order.order_status == "pending":
            order.order_status = "confirmed"
        if user_id is not None:
            await _clear_user_active_cart(db, user_id)
        await db.commit()
        await db.refresh(order)
        await db.refresh(payment)
        return PaymentVerifyResponse(
            verified=True,
            is_test_payment=True,
            order=OrderResponse.model_validate(order, from_attributes=True),
            payment=PaymentResponse.model_validate(payment, from_attributes=True),
        )

    # Real gateway verification (Razorpay / FakeTest) using server-stored provider_order_id
    if not request.signature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment signature is required.",
        )

    sig_valid = await provider.verify_payment(
        provider_order_id=str(payment.provider_order_id),
        provider_payment_id=request.provider_payment_id,
        signature=request.signature,
    )
    if not sig_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid payment signature.",
        )

    details = await provider.fetch_payment_details(
        provider_payment_id=request.provider_payment_id
    )
    if (
        details.provider_order_id is not None
        and details.provider_order_id != payment.provider_order_id
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Gateway payment does not belong to this order.",
        )
    if (
        details.amount_minor_units is not None
        and details.amount_minor_units != payment.amount_minor_units
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Gateway payment amount mismatch.",
        )
    if details.currency is not None and details.currency.upper() != payment.currency.upper():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Gateway payment currency mismatch.",
        )

    payment.provider_payment_id = request.provider_payment_id
    if details.status == "captured":
        payment.payment_status = "captured"
        order.payment_status = "captured"
        if order.order_status == "pending":
            order.order_status = "confirmed"
        if user_id is not None:
            await _clear_user_active_cart(db, user_id)
        verified = True
    elif details.status == "authorized":
        payment.payment_status = "authorized"
        order.payment_status = "authorized"
        verified = False
    else:
        payment.payment_status = details.status
        payment.failure_reason_code = details.failure_reason_code
        order.payment_status = details.status
        verified = False

    await db.commit()
    await db.refresh(order)
    await db.refresh(payment)
    return PaymentVerifyResponse(
        verified=verified,
        is_test_payment=False,
        order=OrderResponse.model_validate(order, from_attributes=True),
        payment=PaymentResponse.model_validate(payment, from_attributes=True),
    )


async def process_payment_webhook(
    db: AsyncSession,
    *,
    provider_name: str,
    headers: dict[str, str],
    raw_body: bytes,
    provider: PaymentProvider,
) -> WebhookAckResponse:
    """Verify, deduplicate, and apply a payment gateway webhook event."""
    if not provider.verify_webhook_signature(headers=headers, raw_body=raw_body):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid payment webhook signature.",
        )

    event = provider.parse_webhook_event(raw_body=raw_body, headers=headers)
    payload_hash = hashlib.sha256(raw_body).hexdigest()

    # Duplicate event check
    dup_stmt = select(PaymentWebhookEvent).where(
        PaymentWebhookEvent.provider == provider_name,
        PaymentWebhookEvent.provider_event_id == event.provider_event_id,
    )
    if (await db.execute(dup_stmt)).scalar_one_or_none():
        return WebhookAckResponse(
            received=True,
            status="duplicate_ignored",
            event_id=event.provider_event_id,
        )

    webhook_row = PaymentWebhookEvent(
        provider=provider_name,
        provider_event_id=event.provider_event_id,
        event_type=event.event_type,
        processing_status="received",
        payload_hash=payload_hash,
    )
    db.add(webhook_row)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        return WebhookAckResponse(
            received=True,
            status="duplicate_ignored",
            event_id=event.provider_event_id,
        )

    # Locate Payment row by provider_payment_id OR provider_order_id
    match_filters = []
    if event.provider_payment_id:
        match_filters.append(Payment.provider_payment_id == event.provider_payment_id)
    if event.provider_order_id:
        match_filters.append(Payment.provider_order_id == event.provider_order_id)

    pay_stmt = select(Payment).where(Payment.provider == provider_name)
    if match_filters:
        pay_stmt = pay_stmt.where(or_(*match_filters))
    else:
        pay_stmt = pay_stmt.where(Payment.id.is_(None))

    payment = (await db.execute(pay_stmt.with_for_update())).scalar_one_or_none()
    if not payment:
        webhook_row.processing_status = "ignored"
        webhook_row.processed_at = datetime.now(UTC)
        await db.commit()
        return WebhookAckResponse(
            received=True,
            status="ignored_unknown_payment",
            event_id=event.provider_event_id,
        )

    if (
        event.amount_minor_units is not None
        and event.amount_minor_units != payment.amount_minor_units
    ):
        webhook_row.processing_status = "failed"
        webhook_row.processed_at = datetime.now(UTC)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Webhook payment amount mismatch.",
        )

    if event.provider_payment_id and not payment.provider_payment_id:
        payment.provider_payment_id = event.provider_payment_id

    # Idempotent / out-of-order handling (e.g. stale authorized/failed/cancelled arriving after captured)
    if payment.payment_status == event.target_payment_status or (
        payment.payment_status == "captured"
        and event.target_payment_status in {"authorized", "failed", "cancelled"}
    ):
        webhook_row.processing_status = "ignored"
        webhook_row.processed_at = datetime.now(UTC)
        await db.commit()
        return WebhookAckResponse(
            received=True,
            status="out_of_order_ignored",
            event_id=event.provider_event_id,
        )

    allowed_targets = ALLOWED_PAYMENT_TRANSITIONS.get(payment.payment_status, set())
    if event.target_payment_status not in allowed_targets:
        webhook_row.processing_status = "failed"
        webhook_row.processed_at = datetime.now(UTC)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Invalid payment status transition from '{payment.payment_status}' "
                f"to '{event.target_payment_status}'."
            ),
        )

    payment.payment_status = event.target_payment_status
    if event.failure_reason_code:
        payment.failure_reason_code = event.failure_reason_code

    order_stmt = select(Order).where(Order.id == payment.order_id).with_for_update()
    order = (await db.execute(order_stmt)).scalar_one()
    order.payment_status = event.target_payment_status
    if event.target_payment_status == "captured":
        if order.order_status == "pending":
            order.order_status = "confirmed"
        if order.user_id is not None:
            await _clear_user_active_cart(db, order.user_id)

    webhook_row.processing_status = "processed"
    webhook_row.processed_at = datetime.now(UTC)
    await db.commit()

    return WebhookAckResponse(
        received=True,
        status="processed",
        event_id=event.provider_event_id,
    )
