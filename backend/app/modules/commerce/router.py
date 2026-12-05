"""FastAPI router for commerce endpoints: products, cart, orders, payments, webhooks."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infrastructure.cloudflare import extract_client_ip
from app.infrastructure.db import get_db
from app.infrastructure.rate_limiter import check_rate_limit, hmac_identifier
from app.infrastructure.redis import redis_client
from app.modules.auth.security import (
    TokenData,
    get_current_user,
    get_optional_current_user,
    validate_cookie_origin,
)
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
    create_order_with_guest_token,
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
# Orders (Authenticated & Guest)
# ---------------------------------------------------------------------------

_GUEST_ORDER_COOKIE_PREFIX = "pg_guest_order_"
_GUEST_ORDER_COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # 30 days


def _guest_cookie_name(order_id: uuid.UUID) -> str:
    return f"{_GUEST_ORDER_COOKIE_PREFIX}{order_id.hex}"


def _extract_guest_token(
    request: Request,
    order_id: uuid.UUID,
    x_guest_order_token: str | None,
) -> tuple[str | None, bool]:
    if x_guest_order_token and x_guest_order_token.strip():
        return x_guest_order_token.strip(), False
    cookie_val = request.cookies.get(_guest_cookie_name(order_id))
    if cookie_val and cookie_val.strip():
        return cookie_val.strip(), True
    return None, False


@router.post(
    "/orders",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an order from the active shopping cart or guest items",
)
async def post_order(
    request_body: OrderCreateRequest,
    request: Request,
    response: Response,
    x_guest_order_token: str | None = Header(default=None, alias="X-Guest-Order-Token"),
    current_user: TokenData | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    """Transactionally create an authenticated or guest order with immutable snapshots."""
    if current_user is None:
        client_ip = extract_client_ip(request)
        await check_rate_limit(
            redis_client,
            key=f"rl:commerce:guest_order_create:{hmac_identifier(client_ip)}",
            limit=20,
            window_seconds=60,
        )
    order_res, raw_guest_token = await create_order_with_guest_token(
        db,
        user_id=current_user.user_id if current_user else None,
        request=request_body,
        guest_token=x_guest_order_token,
    )
    if raw_guest_token is not None:
        response.set_cookie(
            key=_guest_cookie_name(order_res.id),
            value=raw_guest_token,
            path=f"/api/v1/orders/{order_res.id}",
            httponly=True,
            samesite="lax",
            secure=(settings.ENVIRONMENT == "production"),
            max_age=_GUEST_ORDER_COOKIE_MAX_AGE,
        )
    return order_res


@router.get(
    "/orders",
    response_model=OrderListResponse,
    summary="List orders for the authenticated customer",
)
async def get_orders(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    order_status: str | None = Query(default=None, max_length=20),
    payment_status: str | None = Query(default=None, max_length=30),
    created_after: datetime | None = Query(default=None),
    created_before: datetime | None = Query(default=None),
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderListResponse:
    """Return paginated order history owned by the authenticated user."""
    items, total = await list_orders(
        db,
        user_id=current_user.user_id,
        limit=limit,
        offset=offset,
        order_status=order_status,
        payment_status=payment_status,
        created_after=created_after,
        created_before=created_before,
    )
    return OrderListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/orders/{order_id}",
    response_model=OrderResponse,
    summary="Get order details by ID",
)
async def get_order_detail(
    order_id: uuid.UUID,
    request: Request,
    x_guest_order_token: str | None = Header(default=None, alias="X-Guest-Order-Token"),
    current_user: TokenData | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    """Return a single order for its authenticated owner or authorized guest."""
    if current_user is None:
        client_ip = extract_client_ip(request)
        await check_rate_limit(
            redis_client,
            key=f"rl:commerce:guest_order_read:{hmac_identifier(client_ip)}:{order_id.hex}",
            limit=60,
            window_seconds=60,
        )
    guest_token, _ = _extract_guest_token(request, order_id, x_guest_order_token)
    return await get_order(
        db,
        user_id=current_user.user_id if current_user else None,
        order_id=order_id,
        guest_token=guest_token,
    )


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
    request_body: PaymentInitiateRequest,
    request: Request,
    x_guest_order_token: str | None = Header(default=None, alias="X-Guest-Order-Token"),
    current_user: TokenData | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> PaymentInitiateResponse:
    """Initiate payment with the configured gateway (returns 503 if unconfigured)."""
    guest_token, used_cookie = _extract_guest_token(request, order_id, x_guest_order_token)
    if current_user is None and used_cookie:
        validate_cookie_origin(request)
    return await initiate_order_payment(
        db,
        user_id=current_user.user_id if current_user else None,
        order_id=order_id,
        idempotency_key=request_body.idempotency_key,
        provider=provider,
        guest_token=guest_token,
    )


@router.post(
    "/orders/{order_id}/payments/verify",
    response_model=PaymentVerifyResponse,
    summary="Verify checkout payment callback and reconcile order status",
)
async def post_verify_payment(
    order_id: uuid.UUID,
    request_body: PaymentVerifyRequest,
    request: Request,
    x_guest_order_token: str | None = Header(default=None, alias="X-Guest-Order-Token"),
    current_user: TokenData | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
    provider: PaymentProvider = Depends(get_payment_provider),
) -> PaymentVerifyResponse:
    """Verify Razorpay signature (or local mock outcome) and confirm capture."""
    guest_token, used_cookie = _extract_guest_token(request, order_id, x_guest_order_token)
    if current_user is None and used_cookie:
        validate_cookie_origin(request)
    return await verify_order_payment(
        db,
        user_id=current_user.user_id if current_user else None,
        order_id=order_id,
        request=request_body,
        provider=provider,
        guest_token=guest_token,
    )


@router.get(
    "/orders/{order_id}/payments",
    response_model=list[PaymentResponse],
    summary="List payment attempts for an order",
)
async def get_order_payments(
    order_id: uuid.UUID,
    request: Request,
    x_guest_order_token: str | None = Header(default=None, alias="X-Guest-Order-Token"),
    current_user: TokenData | None = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PaymentResponse]:
    """List all payment attempts associated with an authorized order."""
    guest_token, _ = _extract_guest_token(request, order_id, x_guest_order_token)
    return await list_order_payments(
        db,
        user_id=current_user.user_id if current_user else None,
        order_id=order_id,
        guest_token=guest_token,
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
