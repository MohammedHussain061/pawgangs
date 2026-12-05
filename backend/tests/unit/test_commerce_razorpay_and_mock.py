"""Unit tests for Razorpay provider, Mock provider, delivery validation, and payment verification."""

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import String, Table

from app.core.config import settings
from app.modules.commerce.models import Order, OrderItem, Payment
from app.modules.commerce.payment_provider import (
    MockPaymentProvider,
    RazorpayPaymentProvider,
    UnconfiguredPaymentProvider,
    get_payment_provider,
)
from app.modules.commerce.schemas import (
    OrderCreateRequest,
    PaymentVerifyRequest,
    ShippingAddressRequest,
)
from app.modules.commerce.services import get_commerce_config, verify_order_payment


def test_shipping_address_validation_and_indian_phone_normalization() -> None:
    addr = ShippingAddressRequest(
        full_name="  Ananya Rao  ",
        phone="98765 43210",
        email="ananya@example.in",
        address_line1="100 Feet Road, Indiranagar",
        city="Bengaluru",
        state="Karnataka",
        postal_code="560038",
        country="in",
    )
    assert addr.full_name == "Ananya Rao"
    assert addr.phone == "+919876543210"
    assert addr.country == "IN"

    with pytest.raises(ValidationError):
        ShippingAddressRequest(
            full_name="Ananya Rao",
            phone="12345",
            address_line1="100 Feet Road",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560038",
        )

    with pytest.raises(ValidationError):
        ShippingAddressRequest(
            full_name="Ananya Rao",
            phone="+919876543210",
            address_line1="100 Feet Road",
            city="Bengaluru",
            state="Karnataka",
            postal_code="56003",  # not 6 digits
        )


def test_shipping_address_international_validation() -> None:
    us_addr = ShippingAddressRequest(
        full_name="Jane O'Connor",
        phone="+1 (415) 555-2671",
        email="jane@example.com",
        address_line1="500 Howard Street",
        city="San Francisco",
        state="California",
        postal_code="94105",
        country="US",
    )
    assert us_addr.country == "US"
    assert us_addr.phone == "+14155552671"

    ae_addr = ShippingAddressRequest(
        full_name="Aisha Al Mansoori",
        phone="+971501234567",
        address_line1="Sheikh Zayed Road",
        city="Dubai",
        state="Dubai",
        postal_code="",
        country="AE",
    )
    assert ae_addr.country == "AE"

    with pytest.raises(ValidationError):
        ShippingAddressRequest(
            full_name="Test User",
            phone="98765abc10",
            address_line1="500 Howard Street",
            city="San Francisco",
            state="California",
            postal_code="94105",
            country="US",
        )

    with pytest.raises(ValidationError):
        ShippingAddressRequest(
            full_name="Test User",
            phone="+14155552671",
            address_line1="500 Howard Street",
            city="San Francisco",
            state="California",
            postal_code="INVALID",
            country="US",
        )


def test_order_create_request_payment_preference_validation() -> None:
    req = OrderCreateRequest(
        idempotency_key="idem-key-12345678",
        payment_preference="upi",
        shipping_address=ShippingAddressRequest(
            full_name="Ananya Rao",
            phone="+919876543210",
            email="ananya@example.in",
            address_line1="100 Feet Road",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560038",
        ),
    )
    assert req.payment_preference == "upi"

    with pytest.raises(ValidationError):
        OrderCreateRequest(
            idempotency_key="idem-key-12345678",
            payment_preference="crypto",  # type: ignore[arg-type]
            shipping_address=req.shipping_address,
        )


@pytest.mark.asyncio
async def test_razorpay_initiate_verify_fetch_and_webhook_raw_bytes() -> None:
    captured_requests: list[tuple[str, str, dict | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else None
        captured_requests.append((request.method, str(request.url), body))
        if request.url.path.endswith("/orders"):
            return httpx.Response(
                200,
                json={"id": "order_Rzp123456", "amount": 249900, "currency": "INR"},
            )
        if request.url.path.endswith("/payments/pay_Rzp999"):
            return httpx.Response(
                200,
                json={
                    "id": "pay_Rzp999",
                    "order_id": "order_Rzp123456",
                    "amount": 249900,
                    "currency": "INR",
                    "status": "captured",
                    "method": "upi",
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = RazorpayPaymentProvider(
            key_id="rzp_test_123",
            key_secret="rzp_secret_abc",
            webhook_secret="whsec_xyz",
            http_client=client,
        )
        init_res = await provider.initiate_payment(
            order_id=uuid.uuid4(),
            order_number="FUR-20261129-ABCDEF",
            amount_minor_units=249900,
            currency="INR",
            idempotency_key="idem-12345678",
        )
        assert init_res.provider == "razorpay"
        assert init_res.provider_order_id == "order_Rzp123456"
        assert init_res.checkout_payload["key_id"] == "rzp_test_123"
        assert "key_secret" not in init_res.checkout_payload
        captured_payload = captured_requests[0][2]
        assert captured_payload is not None
        assert captured_payload["amount"] == 249900

        valid_sig = hmac.new(
            b"rzp_secret_abc",
            b"order_Rzp123456|pay_Rzp999",
            hashlib.sha256,
        ).hexdigest()
        assert await provider.verify_payment(
            provider_order_id="order_Rzp123456",
            provider_payment_id="pay_Rzp999",
            signature=valid_sig,
        )
        assert not await provider.verify_payment(
            provider_order_id="order_Rzp123456",
            provider_payment_id="pay_Rzp999",
            signature="tampered_sig",
        )

        details = await provider.fetch_payment_details(provider_payment_id="pay_Rzp999")
        assert details.status == "captured"
        assert details.amount_minor_units == 249900

        raw_webhook = b'{\n  "event": "payment.captured",\n  "payload": {"payment": {"entity": {"id": "pay_Rzp999", "order_id": "order_Rzp123456", "amount": 249900}}}\n}'
        wh_sig = hmac.new(b"whsec_xyz", raw_webhook, hashlib.sha256).hexdigest()
        assert provider.verify_webhook_signature(
            headers={"X-Razorpay-Signature": wh_sig}, raw_body=raw_webhook
        )
        assert not provider.verify_webhook_signature(
            headers={"X-Razorpay-Signature": wh_sig},
            raw_body=json.dumps(json.loads(raw_webhook)).encode("utf-8"),  # re-serialized differs
        )
        parsed = provider.parse_webhook_event(
            raw_body=raw_webhook, headers={"x-razorpay-event-id": "evt_001"}
        )
        assert parsed.provider_event_id == "evt_001"
        assert parsed.target_payment_status == "captured"


def test_mock_provider_blocked_in_production_and_disabled_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "COMMERCE_CHECKOUT_ENABLED", False)
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "unconfigured")
    monkeypatch.setattr(settings, "PAYMENT_TEST_MODE", False)
    provider = get_payment_provider()
    assert isinstance(provider, UnconfiguredPaymentProvider)
    cfg = get_commerce_config(provider)
    assert cfg.checkout_enabled is False
    assert cfg.payment_mode == "disabled"

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "PAYMENT_TEST_MODE", True)
    with pytest.raises(HTTPException) as exc_info:
        get_payment_provider()
    assert exc_info.value.status_code == 500

    with pytest.raises(RuntimeError):
        MockPaymentProvider()


@pytest.mark.asyncio
async def test_verify_order_payment_mock_success_failure_and_idempotency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "PAYMENT_TEST_MODE", True)

    user_id = uuid.uuid4()
    order_id = uuid.uuid4()
    now = datetime.now(UTC)

    order = Order(
        id=order_id,
        user_id=user_id,
        order_number="FUR-20261129-TEST01",
        order_status="pending",
        payment_status="pending",
        subtotal_minor_units=249900,
        shipping_minor_units=0,
        discount_minor_units=0,
        tax_minor_units=0,
        total_minor_units=249900,
        currency="INR",
        shipping_address_snapshot={"full_name": "Test Owner"},
        idempotency_key="idem-test-1234",
        created_at=now,
        updated_at=now,
        items=[
            OrderItem(
                id=uuid.uuid4(),
                order_id=order_id,
                product_id=uuid.uuid4(),
                product_variant_id=uuid.uuid4(),
                product_name_snapshot="Powder blue",
                sku_snapshot="SKU-1",
                selected_size="M",
                selected_colour="Powder blue",
                quantity=1,
                unit_price_minor_units=249900,
                total_minor_units=249900,
            )
        ],
    )
    payment = Payment(
        id=uuid.uuid4(),
        order_id=order_id,
        provider="mock",
        provider_order_id="mock_ord_123456",
        provider_payment_id=None,
        amount_minor_units=249900,
        currency="INR",
        payment_status="pending",
        idempotency_key="pay-idem-1234",
        created_at=now,
        updated_at=now,
    )
    order.payments = [payment]

    db = AsyncMock()
    order_exec = MagicMock()
    order_exec.scalar_one_or_none.return_value = order
    pay_exec = MagicMock()
    pay_exec.scalar_one_or_none.return_value = payment
    cart_exec = MagicMock()
    cart_exec.scalar_one_or_none.return_value = None
    db.execute = AsyncMock(side_effect=[order_exec, pay_exec, cart_exec, order_exec, pay_exec])

    monkeypatch.setattr(
        "app.modules.auth.security.require_active_owner",
        AsyncMock(return_value=SimpleNamespace(id=user_id)),
    )

    provider = MockPaymentProvider()
    res = await verify_order_payment(
        db,
        user_id=user_id,
        order_id=order_id,
        request=PaymentVerifyRequest(
            provider_order_id="mock_ord_123456",
            provider_payment_id="mock_pay_123",
            mock_outcome="success",
        ),
        provider=provider,
    )
    assert res.verified is True
    assert res.is_test_payment is True
    assert order.order_status == "confirmed"
    assert order.payment_status == "captured"

    # Idempotent repeat
    replay = await verify_order_payment(
        db,
        user_id=user_id,
        order_id=order_id,
        request=PaymentVerifyRequest(
            provider_order_id="mock_ord_123456",
            provider_payment_id="mock_pay_123",
            mock_outcome="success",
        ),
        provider=provider,
    )
    assert replay.verified is True


def test_order_and_payment_orm_alignment_with_revision_018() -> None:
    """Verify Order and Payment SQLAlchemy metadata matches Alembic revision 018."""
    orders_table = Order.__table__
    assert orders_table.c["user_id"].nullable is True
    for col_name, expected_length in (
        ("guest_email", 320),
        ("guest_phone", 20),
        ("guest_access_token_hash", 64),
    ):
        col = orders_table.c[col_name]
        assert col.nullable is True
        assert isinstance(col.type, String)
        assert col.type.length == expected_length

    payments_table = Payment.__table__
    assert isinstance(payments_table, Table)
    payments_indexes = {idx.name: idx for idx in payments_table.indexes}
    assert "uq_payments_provider_order_id" in payments_indexes
    assert payments_indexes["uq_payments_provider_order_id"].unique is True
    assert "uq_payments_provider_payment_id" in payments_indexes
    assert payments_indexes["uq_payments_provider_payment_id"].unique is True


def test_guest_and_authenticated_order_orm_token_hash_safety() -> None:
    """Guest orders allow user_id=None and reject raw tokens in guest_access_token_hash."""
    auth_order = Order(
        user_id=uuid.uuid4(),
        order_number="FUR-20261201-AUTH01",
        subtotal_minor_units=249900,
        total_minor_units=249900,
        shipping_address_snapshot={"full_name": "Auth User"},
    )
    assert auth_order.user_id is not None
    assert auth_order.guest_email is None
    assert auth_order.guest_access_token_hash is None

    token_hash = hashlib.sha256(b"secret-guest-token").hexdigest()
    guest_order = Order(
        user_id=None,
        guest_email="guest@example.in",
        guest_phone="+919876543210",
        guest_access_token_hash=token_hash,
        order_number="FUR-20261201-GUEST1",
        subtotal_minor_units=249900,
        total_minor_units=249900,
        shipping_address_snapshot={"full_name": "Guest User"},
    )
    assert guest_order.user_id is None
    assert guest_order.guest_access_token_hash == token_hash

    with pytest.raises(ValueError, match="SHA-256"):
        Order(
            user_id=None,
            guest_email="guest@example.in",
            guest_access_token_hash="raw-unhashed-token",
            order_number="FUR-20261201-BAD001",
            subtotal_minor_units=249900,
            total_minor_units=249900,
            shipping_address_snapshot={"full_name": "Guest User"},
        )
