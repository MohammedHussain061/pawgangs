"""FastAPI router for commerce endpoints: products, cart, orders, payments, webhooks."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db import get_db
from app.modules.auth.security import TokenData, get_current_user
from app.modules.commerce.payment_provider import PaymentProvider, get_payment_provider
from app.modules.commerce.schemas import (
    CartItemAddRequest,
    CartItemUpdateRequest,
    CartResponse,
    CommerceConfigResponse,
    OrderCreateRequest,
    OrderListResponse,
    OrderResponse,
    PaymentInitiateRequest,
    PaymentInitiateResponse,
    PaymentResponse,
    PaymentVerifyRequest,
    PaymentVerifyResponse,
    ProductDetailResponse,
    ProductListResponse,
    WebhookAckResponse,
)
from app.modules.commerce.services import (
    add_cart_item,
    build_cart_response,
    clear_cart,
    create_order_from_cart,
    get_commerce_config,
    get_or_create_active_cart,
    get_order,
    get_published_product_by_slug,
    initiate_order_payment,
    list_order_payments,
    list_orders,
    list_published_products,
    process_payment_webhook,
    remove_cart_item,
    update_cart_item,
    verify_order_payment,
)

router = APIRouter(tags=["commerce"])


# ---------------------------------------------------------------------------
# Commerce Config & Product Catalogue (Public)
# ---------------------------------------------------------------------------


@router.get(
    "/commerce/config",
    response_model=CommerceConfigResponse,
    summary="Get public checkout and payment mode configuration",
)
async def get_public_commerce_config(
    provider: PaymentProvider = Depends(get_payment_provider),
) -> CommerceConfigResponse:
    """Return non-sensitive checkout status, shipping, tax, and payment mode."""
    return get_commerce_config(provider)


@router.get(
    "/products",
    response_model=ProductListResponse,
    summary="List published and active products",
)
async def get_products(
    category: str | None = Query(default=None, max_length=50),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> ProductListResponse:
    """Return paginated published & active products with their active variants."""
    return await list_published_products(
        db, category=category, limit=limit, offset=offset
    )


@router.get(
    "/products/{slug}",
    response_model=ProductDetailResponse,
    summary="Get full public product detail by slug",
)
async def get_product_detail(
    slug: str,
    db: AsyncSession = Depends(get_db),
) -> ProductDetailResponse:
    """Return complete public product details, gallery, sizes, colours, and variants."""
    return await get_published_product_by_slug(db, slug=slug)


# ---------------------------------------------------------------------------
# Shopping Cart (Authenticated)
# ---------------------------------------------------------------------------


@router.get(
    "/cart",
    response_model=CartResponse,
    summary="Get authenticated customer's active cart",
)
async def get_cart(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartResponse:
    """Retrieve (or initialize) the authenticated user's active shopping cart."""
    cart = await get_or_create_active_cart(db, user_id=current_user.user_id)
    return build_cart_response(cart)


@router.post(
    "/cart/items",
    response_model=CartResponse,
    status_code=status.HTTP_200_OK,
    summary="Add a product variant to the active cart",
)
async def post_cart_item(
    request: CartItemAddRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartResponse:
    """Add a variant or increment its quantity in the active cart."""
    return await add_cart_item(
        db,
        user_id=current_user.user_id,
        product_variant_id=request.product_variant_id,
        quantity=request.quantity,
    )


@router.patch(
    "/cart/items/{item_id}",
    response_model=CartResponse,
    summary="Update quantity of a cart line item",
)
async def patch_cart_item(
    item_id: uuid.UUID,
    request: CartItemUpdateRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartResponse:
    """Update the quantity of an existing item in the authenticated user's cart."""
    return await update_cart_item(
        db,
        user_id=current_user.user_id,
        item_id=item_id,
        quantity=request.quantity,
    )


@router.delete(
    "/cart/items/{item_id}",
    response_model=CartResponse,
    summary="Remove an item from the active cart",
)
async def delete_cart_item(
    item_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartResponse:
    """Delete a single item from the authenticated user's active cart."""
    return await remove_cart_item(db, user_id=current_user.user_id, item_id=item_id)


@router.delete(
    "/cart",
    response_model=CartResponse,
    summary="Clear all items from the active cart",
)
async def delete_cart(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CartResponse:
    """Remove all items from the authenticated user's active cart."""
    return await clear_cart(db, user_id=current_user.user_id)


# ---------------------------------------------------------------------------
# Orders (Authenticated)
# ---------------------------------------------------------------------------


@router.post(
    "/orders",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an order from the active shopping cart",
)
async def post_order(
    request: OrderCreateRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    """Transactionally convert the active cart into an order with immutable snapshots."""
    return await create_order_from_cart(
        db, user_id=current_user.user_id, request=request
    )


@router.get(
    "/orders",
    response_model=OrderListResponse,
    summary="List orders for the authenticated customer",
)
async def get_orders(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderListResponse:
    """Return paginated order history owned by the authenticated user."""
    items, total = await list_orders(
        db, user_id=current_user.user_id, limit=limit, offset=offset
    )
    return OrderListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/orders/{order_id}",
    response_model=OrderResponse,
    summary="Get order details by ID",
)
async def get_order_detail(
    order_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    """Return a single order owned by the authenticated customer."""
    return await get_order(db, user_id=current_user.user_id, order_id=order_id)


# ---------------------------------------------------------------------------
# Payments & Webhooks
# ---------------------------------------------------------------------------


@router.post(
    "/orders/{order_id}/payments",
    response_model=PaymentInitiateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initiate a payment attempt for an order",
)
async def post_initiate_payment(
    order_id: uuid.UUID,
    request: PaymentInitiateRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> PaymentInitiateResponse:
    """Initiate payment with the configured gateway (returns 503 if unconfigured)."""
    return await initiate_order_payment(
        db,
        user_id=current_user.user_id,
        order_id=order_id,
        idempotency_key=request.idempotency_key,
        provider=provider,
    )


@router.post(
    "/orders/{order_id}/payments/verify",
    response_model=PaymentVerifyResponse,
    summary="Verify checkout payment callback and reconcile order status",
)
async def post_verify_payment(
    order_id: uuid.UUID,
    request: PaymentVerifyRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> PaymentVerifyResponse:
    """Verify Razorpay signature (or local mock outcome) and confirm capture."""
    return await verify_order_payment(
        db,
        user_id=current_user.user_id,
        order_id=order_id,
        request=request,
        provider=provider,
    )


@router.get(
    "/orders/{order_id}/payments",
    response_model=list[PaymentResponse],
    summary="List payment attempts for an order",
)
async def get_order_payments(
    order_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PaymentResponse]:
    """List all payment attempts associated with an owned order."""
    return await list_order_payments(
        db, user_id=current_user.user_id, order_id=order_id
    )


@router.post(
    "/webhooks/payments/{provider_name}",
    response_model=WebhookAckResponse,
    summary="Receive and verify payment gateway webhooks",
)
async def post_payment_webhook(
    provider_name: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> WebhookAckResponse:
    """Verify gateway signature, deduplicate event, and update payment/order status."""
    raw_body = await request.body()
    headers = dict(request.headers)
    return await process_payment_webhook(
        db,
        provider_name=provider_name,
        headers=headers,
        raw_body=raw_body,
        provider=provider,
    )
