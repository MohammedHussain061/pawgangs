"""Provider-independent payment gateway abstraction.

Supports future integration with Razorpay, Cashfree, or Stripe without coupling
order or payment persistence to a specific vendor SDK.

By default (PAYMENT_PROVIDER='unconfigured'), real payment initiation is safely
disabled and returns HTTP 503 until a gateway is approved and configured.
Supports Razorpay Standard Checkout & Webhooks, a safe local MockPaymentProvider
for development testing (blocked in production), FakeTestPaymentProvider for
automated tests, and UnconfiguredPaymentProvider as the safe default.
"""

import hashlib
import hmac
import json
import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

import httpx
from fastapi import HTTPException, status

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class PaymentInitiationResult:
    """Provider response from creating a payment intent or gateway order."""

    provider: str
    provider_order_id: str
    provider_payment_id: str | None = None
    payment_status: str = "pending"
    checkout_payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class PaymentDetails:
    """Normalized payment status & amount details fetched from gateway."""

    provider_payment_id: str
    provider_order_id: str | None
    status: str  # pending, authorized, captured, failed, cancelled, refunded
    amount_minor_units: int | None = None
    currency: str | None = None
    method: str | None = None
    failure_reason_code: str | None = None


@dataclass
class ParsedWebhookEvent:
    """Normalized webhook event extracted from a verified gateway payload."""

    provider_event_id: str
    event_type: str
    provider_order_id: str | None
    provider_payment_id: str | None
    target_payment_status: str  # authorized, captured, failed, cancelled, refunded, partially_refunded
    amount_minor_units: int | None = None
    failure_reason_code: str | None = None


@dataclass
class RefundResult:
    """Normalized refund result from a payment provider."""

    provider_refund_id: str
    status: str


class PaymentProvider(ABC):
    """Abstract payment provider interface."""

    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @abstractmethod
    async def initiate_payment(
        self,
        *,
        order_id: uuid.UUID,
        order_number: str,
        amount_minor_units: int,
        currency: str,
        idempotency_key: str,
    ) -> PaymentInitiationResult: ...

    @abstractmethod
    async def get_payment_status(self, *, provider_payment_id: str) -> str: ...

    async def fetch_payment_details(self, *, provider_payment_id: str) -> PaymentDetails:
        """Fetch detailed payment record; defaults to wrapping get_payment_status."""
        st = await self.get_payment_status(provider_payment_id=provider_payment_id)
        return PaymentDetails(
            provider_payment_id=provider_payment_id,
            provider_order_id=None,
            status=st,
        )

    @abstractmethod
    async def verify_payment(
        self, *, provider_order_id: str, provider_payment_id: str, signature: str
    ) -> bool: ...

    @abstractmethod
    def verify_webhook_signature(
        self, *, headers: dict[str, str], raw_body: bytes
    ) -> bool: ...

    @abstractmethod
    def parse_webhook_event(
        self, *, raw_body: bytes, headers: dict[str, str] | None = None
    ) -> ParsedWebhookEvent: ...

    @abstractmethod
    async def refund_payment(
        self, *, provider_payment_id: str, amount_minor_units: int
    ) -> RefundResult: ...


class UnconfiguredPaymentProvider(PaymentProvider):
    """Safe default provider when no payment gateway has been approved/configured."""

    @property
    def provider_name(self) -> str:
        return "unconfigured"

    def _raise_unavailable(self) -> None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Payment gateway is not configured or approved yet. Online payments are currently disabled.",
        )

    async def initiate_payment(
        self,
        *,
        order_id: uuid.UUID,
        order_number: str,
        amount_minor_units: int,
        currency: str,
        idempotency_key: str,
    ) -> PaymentInitiationResult:
        self._raise_unavailable()
        raise AssertionError("unreachable")

    async def get_payment_status(self, *, provider_payment_id: str) -> str:
        self._raise_unavailable()
        raise AssertionError("unreachable")

    async def verify_payment(
        self, *, provider_order_id: str, provider_payment_id: str, signature: str
    ) -> bool:
        self._raise_unavailable()
        raise AssertionError("unreachable")

    def verify_webhook_signature(
        self, *, headers: dict[str, str], raw_body: bytes
    ) -> bool:
        return False

    def parse_webhook_event(
        self, *, raw_body: bytes, headers: dict[str, str] | None = None
    ) -> ParsedWebhookEvent:
        self._raise_unavailable()
        raise AssertionError("unreachable")

    async def refund_payment(
        self, *, provider_payment_id: str, amount_minor_units: int
    ) -> RefundResult:
        self._raise_unavailable()
        raise AssertionError("unreachable")


class FakeTestPaymentProvider(PaymentProvider):
    """Deterministic fake payment provider exclusively for automated tests.

    Never enabled in production. Uses HMAC-SHA256 with a test webhook secret.
    """

    def __init__(self, webhook_secret: str = "test-webhook-secret") -> None:
        if settings.is_production:
            raise RuntimeError("FakeTestPaymentProvider cannot be enabled in production.")
        self._webhook_secret = webhook_secret

    @property
    def provider_name(self) -> str:
        return "fake_test"

    async def initiate_payment(
        self,
        *,
        order_id: uuid.UUID,
        order_number: str,
        amount_minor_units: int,
        currency: str,
        idempotency_key: str,
    ) -> PaymentInitiationResult:
        suffix = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:12]
        return PaymentInitiationResult(
            provider=self.provider_name,
            provider_order_id=f"fake_ord_{suffix}",
            provider_payment_id=f"fake_pay_{suffix}",
            payment_status="pending",
            checkout_payload={
                "provider": self.provider_name,
                "provider_order_id": f"fake_ord_{suffix}",
                "amount_minor_units": amount_minor_units,
                "currency": currency,
            },
        )

    async def get_payment_status(self, *, provider_payment_id: str) -> str:
        if "fail" in provider_payment_id:
            return "failed"
        if "cancel" in provider_payment_id:
            return "cancelled"
        return "captured"

    async def verify_payment(
        self, *, provider_order_id: str, provider_payment_id: str, signature: str
    ) -> bool:
        expected = hmac.new(
            self._webhook_secret.encode(),
            f"{provider_order_id}|{provider_payment_id}".encode(),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def verify_webhook_signature(
        self, *, headers: dict[str, str], raw_body: bytes
    ) -> bool:
        lower_headers = {k.lower(): v for k, v in headers.items()}
        sig = lower_headers.get("x-test-signature")
        if not sig:
            return False
        expected = hmac.new(
            self._webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, sig)

    def parse_webhook_event(
        self, *, raw_body: bytes, headers: dict[str, str] | None = None
    ) -> ParsedWebhookEvent:
        data = json.loads(raw_body.decode("utf-8"))
        return ParsedWebhookEvent(
            provider_event_id=str(data["event_id"]),
            event_type=str(data["event_type"]),
            provider_order_id=data.get("provider_order_id"),
            provider_payment_id=data.get("provider_payment_id"),
            target_payment_status=str(data["payment_status"]),
            amount_minor_units=data.get("amount_minor_units"),
            failure_reason_code=data.get("failure_reason_code"),
        )

    async def refund_payment(
        self, *, provider_payment_id: str, amount_minor_units: int
    ) -> RefundResult:
        return RefundResult(
            provider_refund_id=f"fake_ref_{uuid.uuid4().hex[:10]}",
            status="refunded",
        )


class MockPaymentProvider(PaymentProvider):
    """Explicit local development mock provider when Razorpay credentials are unavailable.

    Impossible to enable in production. Never creates real Razorpay orders.
    """

    def __init__(self, webhook_secret: str = "mock-local-dev-secret") -> None:
        if settings.is_production:
            raise RuntimeError("MockPaymentProvider cannot be enabled in production.")
        self._webhook_secret = webhook_secret

    @property
    def provider_name(self) -> str:
        return "mock"

    async def initiate_payment(
        self,
        *,
        order_id: uuid.UUID,
        order_number: str,
        amount_minor_units: int,
        currency: str,
        idempotency_key: str,
    ) -> PaymentInitiationResult:
        suffix = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:12]
        provider_order_id = f"mock_ord_{suffix}"
        return PaymentInitiationResult(
            provider=self.provider_name,
            provider_order_id=provider_order_id,
            provider_payment_id=None,
            payment_status="pending",
            checkout_payload={
                "provider": self.provider_name,
                "is_test_payment": True,
                "provider_order_id": provider_order_id,
                "order_number": order_number,
                "amount_minor_units": amount_minor_units,
                "currency": currency,
            },
        )

    async def get_payment_status(self, *, provider_payment_id: str) -> str:
        if "fail" in provider_payment_id:
            return "failed"
        if "cancel" in provider_payment_id:
            return "cancelled"
        return "captured"

    async def verify_payment(
        self, *, provider_order_id: str, provider_payment_id: str, signature: str
    ) -> bool:
        expected = hmac.new(
            self._webhook_secret.encode("utf-8"),
            f"{provider_order_id}|{provider_payment_id}".encode(),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def sign_checkout_callback(self, *, provider_order_id: str, provider_payment_id: str) -> str:
        return hmac.new(
            self._webhook_secret.encode("utf-8"),
            f"{provider_order_id}|{provider_payment_id}".encode(),
            hashlib.sha256,
        ).hexdigest()

    def verify_webhook_signature(
        self, *, headers: dict[str, str], raw_body: bytes
    ) -> bool:
        lower_headers = {k.lower(): v for k, v in headers.items()}
        sig = lower_headers.get("x-mock-signature") or lower_headers.get("x-razorpay-signature")
        if not sig:
            return False
        expected = hmac.new(
            self._webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, sig)

    def parse_webhook_event(
        self, *, raw_body: bytes, headers: dict[str, str] | None = None
    ) -> ParsedWebhookEvent:
        data = json.loads(raw_body.decode("utf-8"))
        return ParsedWebhookEvent(
            provider_event_id=str(data["event_id"]),
            event_type=str(data["event_type"]),
            provider_order_id=data.get("provider_order_id"),
            provider_payment_id=data.get("provider_payment_id"),
            target_payment_status=str(data["payment_status"]),
            amount_minor_units=data.get("amount_minor_units"),
            failure_reason_code=data.get("failure_reason_code"),
        )

    async def refund_payment(
        self, *, provider_payment_id: str, amount_minor_units: int
    ) -> RefundResult:
        return RefundResult(
            provider_refund_id=f"mock_ref_{uuid.uuid4().hex[:10]}",
            status="refunded",
        )


class RazorpayPaymentProvider(PaymentProvider):
    """Server-side Razorpay Orders, Standard Checkout signature, and Webhook provider."""

    _STATUS_MAP: ClassVar[dict[str, str]] = {
        "created": "pending",
        "authorized": "authorized",
        "captured": "captured",
        "failed": "failed",
        "refunded": "refunded",
    }

    def __init__(
        self,
        *,
        key_id: str,
        key_secret: str,
        webhook_secret: str | None = None,
        base_url: str = "https://api.razorpay.com/v1",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        if not key_id or not key_secret:
            raise ValueError("RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET are required.")
        self._key_id = key_id
        self._key_secret = key_secret
        self._webhook_secret = webhook_secret
        self._base_url = base_url.rstrip("/")
        self._http_client = http_client

    @property
    def provider_name(self) -> str:
        return "razorpay"

    async def _request(
        self, method: str, path: str, *, json_body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        url = f"{self._base_url}{path}"
        auth = (self._key_id, self._key_secret)
        try:
            if self._http_client is not None:
                resp = await self._http_client.request(
                    method, url, auth=auth, json=json_body, timeout=15.0
                )
            else:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.request(method, url, auth=auth, json=json_body)
        except httpx.HTTPError as exc:
            logger.warning("Razorpay HTTP request error for %s %s: %s", method, path, type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Payment gateway communication failed. Please try again.",
            ) from exc

        if resp.status_code >= 400:
            logger.warning("Razorpay API returned status %s for %s %s", resp.status_code, method, path)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Payment gateway rejected the request.",
            )
        return dict(resp.json())

    async def initiate_payment(
        self,
        *,
        order_id: uuid.UUID,
        order_number: str,
        amount_minor_units: int,
        currency: str,
        idempotency_key: str,
    ) -> PaymentInitiationResult:
        if amount_minor_units <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Order amount must be positive.",
            )
        payload = {
            "amount": amount_minor_units,
            "currency": currency.upper(),
            "receipt": order_number[:40],
            "notes": {
                "order_id": str(order_id),
                "order_number": order_number,
            },
        }
        data = await self._request("POST", "/orders", json_body=payload)
        provider_order_id = str(data["id"])
        return PaymentInitiationResult(
            provider=self.provider_name,
            provider_order_id=provider_order_id,
            provider_payment_id=None,
            payment_status="pending",
            checkout_payload={
                "provider": self.provider_name,
                "is_test_payment": False,
                "key_id": self._key_id,
                "provider_order_id": provider_order_id,
                "order_number": order_number,
                "amount_minor_units": int(data.get("amount", amount_minor_units)),
                "currency": str(data.get("currency", currency)).upper(),
            },
        )

    async def fetch_payment_details(self, *, provider_payment_id: str) -> PaymentDetails:
        data = await self._request("GET", f"/payments/{provider_payment_id}")
        raw_status = str(data.get("status", "pending")).lower()
        normalized_status = self._STATUS_MAP.get(raw_status, "pending")
        amount = data.get("amount")
        return PaymentDetails(
            provider_payment_id=str(data.get("id", provider_payment_id)),
            provider_order_id=data.get("order_id"),
            status=normalized_status,
            amount_minor_units=int(amount) if amount is not None else None,
            currency=str(data["currency"]).upper() if data.get("currency") else None,
            method=data.get("method"),
            failure_reason_code=data.get("error_code"),
        )

    async def get_payment_status(self, *, provider_payment_id: str) -> str:
        details = await self.fetch_payment_details(provider_payment_id=provider_payment_id)
        return details.status

    async def verify_payment(
        self, *, provider_order_id: str, provider_payment_id: str, signature: str
    ) -> bool:
        if not provider_order_id or not provider_payment_id or not signature:
            return False
        message = f"{provider_order_id}|{provider_payment_id}".encode()
        expected = hmac.new(
            self._key_secret.encode("utf-8"),
            message,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def verify_webhook_signature(
        self, *, headers: dict[str, str], raw_body: bytes
    ) -> bool:
        if not self._webhook_secret:
            return False
        lower_headers = {k.lower(): v for k, v in headers.items()}
        sig = lower_headers.get("x-razorpay-signature")
        if not sig:
            return False
        expected = hmac.new(
            self._webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, sig)

    def parse_webhook_event(
        self, *, raw_body: bytes, headers: dict[str, str] | None = None
    ) -> ParsedWebhookEvent:
        data = json.loads(raw_body.decode("utf-8"))
        lower_headers = {k.lower(): v for k, v in (headers or {}).items()}
        event_type = str(data.get("event", ""))
        payload = data.get("payload") or {}
        payment_entity = (payload.get("payment") or {}).get("entity") or {}
        order_entity = (payload.get("order") or {}).get("entity") or {}

        provider_payment_id = payment_entity.get("id")
        provider_order_id = payment_entity.get("order_id") or order_entity.get("id")
        amount_minor_units = payment_entity.get("amount") or order_entity.get("amount")
        failure_reason_code = payment_entity.get("error_code")

        event_id = (
            lower_headers.get("x-razorpay-event-id")
            or data.get("event_id")
            or f"{event_type}:{provider_payment_id or provider_order_id or hashlib.sha256(raw_body).hexdigest()[:16]}"
        )

        target_map = {
            "payment.authorized": "authorized",
            "payment.captured": "captured",
            "order.paid": "captured",
            "payment.failed": "failed",
            "refund.processed": "refunded",
        }
        target_status = target_map.get(event_type)
        if not target_status:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported Razorpay webhook event '{event_type}'.",
            )

        return ParsedWebhookEvent(
            provider_event_id=str(event_id),
            event_type=event_type,
            provider_order_id=provider_order_id,
            provider_payment_id=provider_payment_id,
            target_payment_status=target_status,
            amount_minor_units=int(amount_minor_units) if amount_minor_units is not None else None,
            failure_reason_code=failure_reason_code,
        )

    async def refund_payment(
        self, *, provider_payment_id: str, amount_minor_units: int
    ) -> RefundResult:
        data = await self._request(
            "POST",
            f"/payments/{provider_payment_id}/refund",
            json_body={"amount": amount_minor_units},
        )
        return RefundResult(
            provider_refund_id=str(data.get("id", "")),
            status=str(data.get("status", "refunded")),
        )


def get_payment_provider() -> PaymentProvider:
    """Return the configured payment provider. Defaults to UnconfiguredPaymentProvider."""
    if getattr(settings, "PAYMENT_TEST_MODE", False):
        if settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Mock payment test mode is forbidden in production.",
            )
        secret = getattr(settings, "PAYMENT_WEBHOOK_SECRET", None) or "mock-local-dev-secret"
        return MockPaymentProvider(webhook_secret=secret)

    provider_name = (getattr(settings, "PAYMENT_PROVIDER", "unconfigured") or "unconfigured").lower()
    if provider_name == "mock":
        if settings.is_production:
            return UnconfiguredPaymentProvider()
        secret = getattr(settings, "PAYMENT_WEBHOOK_SECRET", None) or "mock-local-dev-secret"
        return MockPaymentProvider(webhook_secret=secret)
    if provider_name == "fake_test" and not settings.is_production:
        secret = getattr(settings, "PAYMENT_WEBHOOK_SECRET", None) or "test-webhook-secret"
        return FakeTestPaymentProvider(webhook_secret=secret)
    if provider_name == "razorpay":
        key_id = getattr(settings, "RAZORPAY_KEY_ID", None)
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", None)
        if key_id and key_secret:
            return RazorpayPaymentProvider(
                key_id=key_id,
                key_secret=key_secret,
                webhook_secret=getattr(settings, "RAZORPAY_WEBHOOK_SECRET", None),
            )
    return UnconfiguredPaymentProvider()
