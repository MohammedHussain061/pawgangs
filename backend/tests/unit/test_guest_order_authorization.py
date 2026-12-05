"""Unit tests for secure guest order token generation, authorization, and payment retry."""

import hashlib
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.modules.commerce.models import Order, OrderItem, Payment
from app.modules.commerce.payment_provider import MockPaymentProvider
from app.modules.commerce.schemas import OrderResponse, PaymentVerifyRequest
from app.modules.commerce.services import (
    generate_guest_access_token,
    get_order,
    initiate_order_payment,
    verify_guest_access_token,
    verify_order_payment,
)


def _make_order(
    *,
    user_id: uuid.UUID | None,
    guest_token_hash: str | None = None,
    order_status: str = "pending",
    payment_status: str = "pending",
) -> Order:
    now = datetime.now(UTC)
    order_id = uuid.uuid4()
    return Order(
        id=order_id,
        user_id=user_id,
        guest_email="guest@example.in" if user_id is None else None,
        guest_phone="+919876543210" if user_id is None else None,
        guest_access_token_hash=guest_token_hash,
        order_number=f"FUR-20261203-{order_id.hex[:6].upper()}",
        order_status=order_status,
        payment_status=payment_status,
        subtotal_minor_units=249900,
        shipping_minor_units=0,
        discount_minor_units=0,
        tax_minor_units=0,
        total_minor_units=249900,
        currency="INR",
        shipping_address_snapshot={
            "full_name": "Guest Customer",
            "address_line1": "12 Besant Ave",
            "city": "Chennai",
            "state": "Tamil Nadu",
            "postal_code": "600020",
            "country": "IN",
        },
        items=[
            OrderItem(
                id=uuid.uuid4(),
                order_id=order_id,
                product_id=uuid.uuid4(),
                product_variant_id=uuid.uuid4(),
                product_name_snapshot="Sky Collar",
                sku_snapshot="PG-SKY-M",
                selected_size="M",
                selected_colour="Sky",
                quantity=1,
                unit_price_minor_units=249900,
                total_minor_units=249900,
            )
        ],
        payments=[],
        created_at=now,
        updated_at=now,
    )


def _mock_db_returning(obj: object) -> AsyncMock:
    db = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = obj
    db.execute = AsyncMock(return_value=result)
    return db


def test_guest_token_generation_entropy_and_constant_time_verify() -> None:
    raw1, hash1 = generate_guest_access_token()
    raw2, hash2 = generate_guest_access_token()

    assert len(raw1) >= 32
    assert raw1 != raw2
    assert hash1 != hash2
    assert hash1 == hashlib.sha256(raw1.encode("utf-8")).hexdigest()
    assert verify_guest_access_token(raw1, hash1) is True
    assert verify_guest_access_token("wrong-token", hash1) is False
    assert verify_guest_access_token(None, hash1) is False
    assert verify_guest_access_token(raw1, None) is False


@pytest.mark.asyncio
async def test_guest_and_authenticated_order_authorization_matrix() -> None:
    raw_token, token_hash = generate_guest_access_token()
    _, other_hash = generate_guest_access_token()
    guest_order = _make_order(user_id=None, guest_token_hash=token_hash)

    owner_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    auth_order = _make_order(user_id=owner_id, guest_token_hash=None)

    # 1. Valid guest credential retrieves its own order & never exposes token hash
    res = await get_order(
        _mock_db_returning(guest_order),
        user_id=None,
        order_id=guest_order.id,
        guest_token=raw_token,
    )
    assert res.id == guest_order.id
    dumped = res.model_dump()
    assert "guest_access_token_hash" not in dumped
    assert token_hash not in str(dumped)

    # 2. Guest retrieval without credentials is rejected (404)
    with pytest.raises(HTTPException) as exc_no_cred:
        await get_order(
            _mock_db_returning(guest_order),
            user_id=None,
            order_id=guest_order.id,
            guest_token=None,
        )
    assert exc_no_cred.value.status_code == 404

    # 3. Invalid guest credentials are rejected (404)
    with pytest.raises(HTTPException) as exc_bad_cred:
        await get_order(
            _mock_db_returning(guest_order),
            user_id=None,
            order_id=guest_order.id,
            guest_token="invalid-token",
        )
    assert exc_bad_cred.value.status_code == 404

    # 4. Credential belonging to another order is rejected (404)
    other_guest_order = _make_order(user_id=None, guest_token_hash=other_hash)
    with pytest.raises(HTTPException) as exc_wrong_order:
        await get_order(
            _mock_db_returning(other_guest_order),
            user_id=None,
            order_id=other_guest_order.id,
            guest_token=raw_token,
        )
    assert exc_wrong_order.value.status_code == 404

    # 5. Authenticated customer can retrieve their own order
    auth_res = await get_order(
        _mock_db_returning(auth_order),
        user_id=owner_id,
        order_id=auth_order.id,
    )
    assert auth_res.id == auth_order.id

    # 6. Authenticated customer cannot retrieve another customer's order
    with pytest.raises(HTTPException) as exc_other_user:
        await get_order(
            _mock_db_returning(auth_order),
            user_id=other_user_id,
            order_id=auth_order.id,
        )
    assert exc_other_user.value.status_code == 404

    # 7. Guest credentials cannot access authenticated orders
    with pytest.raises(HTTPException) as exc_guest_on_auth:
        await get_order(
            _mock_db_returning(auth_order),
            user_id=None,
            order_id=auth_order.id,
            guest_token=raw_token,
        )
    assert exc_guest_on_auth.value.status_code == 404

    # 8. Order ID alone never authorizes
    assert OrderResponse.model_fields.get("guest_access_token_hash") is None


@pytest.mark.asyncio
async def test_guest_payment_retry_requires_valid_token_and_reuses_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "PAYMENT_TEST_MODE", True)

    raw_token, token_hash = generate_guest_access_token()
    guest_order = _make_order(
        user_id=None,
        guest_token_hash=token_hash,
        order_status="pending",
        payment_status="failed",
    )
    provider = MockPaymentProvider()

    # Missing guest token rejected on initiate
    with pytest.raises(HTTPException) as exc_init:
        await initiate_order_payment(
            _mock_db_returning(guest_order),
            user_id=None,
            order_id=guest_order.id,
            idempotency_key="retry-idem-1234",
            provider=provider,
            guest_token=None,
        )
    assert exc_init.value.status_code == 404

    # Valid guest token initiates retry on the same order
    db = AsyncMock()
    r1 = MagicMock()
    r1.scalar_one_or_none.return_value = guest_order
    r2 = MagicMock()
    r2.scalar_one_or_none.return_value = None  # no existing payment for this idem key
    db.execute = AsyncMock(side_effect=[r1, r2])
    db.add = MagicMock()
    db.commit = AsyncMock()

    async def _mock_refresh(obj: Payment) -> None:
        now = datetime.now(UTC)
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if getattr(obj, "created_at", None) is None:
            obj.created_at = now
        if getattr(obj, "updated_at", None) is None:
            obj.updated_at = now

    db.refresh = AsyncMock(side_effect=_mock_refresh)

    init_res = await initiate_order_payment(
        db,
        user_id=None,
        order_id=guest_order.id,
        idempotency_key="retry-idem-1234",
        provider=provider,
        guest_token=raw_token,
    )
    assert init_res.payment.order_id == guest_order.id

    # Valid guest token verifies payment on the same order
    payment = Payment(
        id=uuid.uuid4(),
        order_id=guest_order.id,
        provider="mock",
        provider_order_id=init_res.provider_checkout_payload["provider_order_id"],
        amount_minor_units=249900,
        currency="INR",
        payment_status="pending",
        idempotency_key="retry-idem-1234",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db_verify = AsyncMock()
    v1 = MagicMock()
    v1.scalar_one_or_none.return_value = guest_order
    v2 = MagicMock()
    v2.scalar_one_or_none.return_value = payment
    db_verify.execute = AsyncMock(side_effect=[v1, v2])
    db_verify.commit = AsyncMock()
    db_verify.refresh = AsyncMock()

    verify_res = await verify_order_payment(
        db_verify,
        user_id=None,
        order_id=guest_order.id,
        request=PaymentVerifyRequest(
            provider_order_id=str(payment.provider_order_id),
            provider_payment_id="mock_pay_retry_1",
            mock_outcome="success",
        ),
        provider=provider,
        guest_token=raw_token,
    )
    assert verify_res.verified is True
    assert verify_res.order.id == guest_order.id
    assert verify_res.order.payment_status == "captured"


@pytest.mark.asyncio
async def test_stale_failure_webhook_cannot_overwrite_captured_payment() -> None:
    from app.modules.commerce.payment_provider import ParsedWebhookEvent
    from app.modules.commerce.services import process_payment_webhook

    order = _make_order(
        user_id=uuid.uuid4(),
        order_status="confirmed",
        payment_status="captured",
    )
    payment = Payment(
        id=uuid.uuid4(),
        order_id=order.id,
        provider="razorpay",
        provider_order_id="order_Rzp123",
        provider_payment_id="pay_Rzp123",
        amount_minor_units=249900,
        currency="INR",
        payment_status="captured",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    provider = MagicMock()
    provider.verify_webhook_signature.return_value = True
    provider.parse_webhook_event.return_value = ParsedWebhookEvent(
        provider_event_id="evt_stale_fail",
        event_type="payment.failed",
        target_payment_status="failed",
        provider_order_id="order_Rzp123",
        provider_payment_id="pay_Rzp123",
        amount_minor_units=249900,
        failure_reason_code="BAD_REQUEST_ERROR",
    )

    db = AsyncMock()
    dup_res = MagicMock()
    dup_res.scalar_one_or_none.return_value = None
    pay_res = MagicMock()
    pay_res.scalar_one_or_none.return_value = payment
    db.execute = AsyncMock(side_effect=[dup_res, pay_res])
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()

    ack = await process_payment_webhook(
        db,
        provider_name="razorpay",
        headers={"X-Razorpay-Signature": "sig"},
        raw_body=b"{}",
        provider=provider,
    )
    assert ack.status == "out_of_order_ignored"
    assert payment.payment_status == "captured"
    assert order.payment_status == "captured"


@pytest.mark.asyncio
async def test_list_orders_normalizes_filters_and_rejects_invalid_status() -> None:
    from app.modules.commerce.services import list_orders

    user_id = uuid.uuid4()
    matched = _make_order(
        user_id=user_id,
        order_status="pending",
        payment_status="failed",
    )

    db = AsyncMock()
    count_res = MagicMock()
    count_res.scalar.return_value = 1
    list_res = MagicMock()
    list_res.scalars.return_value.all.return_value = [matched]
    db.execute = AsyncMock(side_effect=[count_res, list_res])

    items, total = await list_orders(
        db,
        user_id=user_id,
        order_status="  PENDING ",
        payment_status=" Failed ",
        created_after=datetime(2026, 12, 3, 0, 0, tzinfo=UTC),
        created_before=datetime(2026, 12, 4, 0, 0, tzinfo=UTC),
    )
    assert total == 1
    assert len(items) == 1
    assert items[0].order_status == "pending"
    assert items[0].payment_status == "failed"

    with pytest.raises(HTTPException) as exc_bad:
        await list_orders(db, user_id=user_id, order_status="not_a_status")
    assert exc_bad.value.status_code == 422


def test_order_response_derives_tax_inclusive_from_snapshot_and_amounts() -> None:
    inclusive_order = _make_order(user_id=uuid.uuid4())
    inclusive_order.subtotal_minor_units = 249900
    inclusive_order.tax_minor_units = 38120
    inclusive_order.total_minor_units = 249900
    res_inc = OrderResponse.model_validate(inclusive_order, from_attributes=True)
    assert res_inc.tax_inclusive is True

    exclusive_order = _make_order(user_id=uuid.uuid4())
    exclusive_order.subtotal_minor_units = 249900
    exclusive_order.tax_minor_units = 38120
    exclusive_order.total_minor_units = 288020
    res_exc = OrderResponse.model_validate(exclusive_order, from_attributes=True)
    assert res_exc.tax_inclusive is False
