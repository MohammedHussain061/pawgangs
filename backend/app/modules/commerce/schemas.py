"""Pydantic v2 request and response schemas for Furever commerce API."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)


class ProductVariantResponse(BaseModel):
    """Public representation of a purchasable product SKU/variant."""

    id: uuid.UUID
    sku: str
    size: str
    colour: str
    price_minor_units: int = Field(ge=0, description="Price in minor currency units (e.g. paise).")
    currency: str = Field(default="INR", max_length=3)
    inventory_tracking_enabled: bool
    stock_quantity: int | None = None
    in_stock: bool
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class ProductSummaryResponse(BaseModel):
    """Catalogue product summary for storefront listing."""

    id: uuid.UUID
    slug: str
    name: str
    tagline: str | None = None
    description: str
    category: str
    image_url: str | None = None
    gallery_urls: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    available_sizes: list[str] = Field(default_factory=list)
    available_colours: list[str] = Field(default_factory=list)
    min_price_minor_units: int = Field(ge=0)
    currency: str = "INR"
    variants: list[ProductVariantResponse] = Field(default_factory=list)


class ProductListResponse(BaseModel):
    """Paginated product catalogue response."""

    items: list[ProductSummaryResponse]
    total: int
    limit: int
    offset: int


class ProductDetailResponse(BaseModel):
    """Detailed product response including all active variants and media."""

    id: uuid.UUID
    slug: str
    name: str
    tagline: str | None = None
    description: str
    category: str
    image_url: str | None = None
    gallery_urls: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    available_sizes: list[str] = Field(default_factory=list)
    available_colours: list[str] = Field(default_factory=list)
    variants: list[ProductVariantResponse] = Field(default_factory=list)


class CartItemAddRequest(BaseModel):
    """Request to add a product variant to the authenticated user's cart."""

    product_variant_id: uuid.UUID
    quantity: Annotated[int, Field(ge=1, le=99)] = 1


class CartItemUpdateRequest(BaseModel):
    """Request to update quantity of an existing cart line item."""

    quantity: Annotated[int, Field(ge=1, le=99)]


class CartItemResponse(BaseModel):
    """Line item inside a shopping cart with server-computed pricing."""

    id: uuid.UUID
    product_variant_id: uuid.UUID
    product_id: uuid.UUID
    product_slug: str
    product_name: str
    product_image_url: str | None = None
    sku: str
    size: str
    colour: str
    quantity: int
    unit_price_minor_units: int
    line_total_minor_units: int
    currency: str
    in_stock: bool


class CartResponse(BaseModel):
    """Authenticated user's active shopping cart with server-calculated totals."""

    id: uuid.UUID
    status: str
    currency: str
    item_count: int
    subtotal_minor_units: int
    items: list[CartItemResponse]
    updated_at: datetime


_NO_POSTAL_CODE_COUNTRIES = frozenset({
    "AE", "AG", "AO", "AW", "BF", "BI", "BJ", "BS", "BW", "BZ", "CD", "CF",
    "CG", "CI", "CK", "CM", "DJ", "DM", "ER", "FJ", "GA", "GD", "GH", "GM",
    "GN", "GQ", "GY", "HK", "JM", "KI", "KM", "KN", "KP", "LC", "ML", "MO",
    "MR", "MW", "NR", "NU", "PA", "QA", "RW", "SB", "SC", "SL", "SO", "SR",
    "ST", "SY", "TD", "TG", "TK", "TO", "TT", "TV", "UG", "VU", "YE", "ZW",
})

_POSTAL_PATTERNS: dict[str, re.Pattern[str]] = {
    "IN": re.compile(r"^\d{6}$"),
    "US": re.compile(r"^\d{5}(?:-\d{4})?$"),
    "CA": re.compile(r"^[A-Za-z]\d[A-Za-z][ -]?\d[A-Za-z]\d$"),
    "GB": re.compile(r"^[A-Za-z]{1,2}\d[A-Za-z\d]?\s?\d[A-Za-z]{2}$"),
    "DE": re.compile(r"^\d{5}$"),
    "AU": re.compile(r"^\d{4}$"),
}


class ShippingAddressRequest(BaseModel):
    """Customer shipping address provided at checkout."""

    full_name: Annotated[str, Field(min_length=2, max_length=120)]
    phone: Annotated[str, Field(min_length=7, max_length=25)]
    email: EmailStr | None = None
    address_line1: Annotated[str, Field(min_length=3, max_length=200)]
    address_line2: str | None = Field(default=None, max_length=200)
    city: Annotated[str, Field(min_length=2, max_length=100)]
    state: str = Field(default="", max_length=100)
    postal_code: str = Field(default="", max_length=20)
    country: Annotated[str, Field(min_length=2, max_length=2)] = "IN"

    @field_validator("full_name", "address_line1", "city")
    @classmethod
    def _strip_required_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("address_line2", mode="before")
    @classmethod
    def _strip_optional_line2(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @field_validator("email", mode="before")
    @classmethod
    def _strip_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None

    @field_validator("state", "postal_code")
    @classmethod
    def _strip_region_postal(cls, v: str) -> str:
        return v.strip()

    @field_validator("phone")
    @classmethod
    def _normalize_phone(cls, v: str) -> str:
        raw = v.strip()
        if re.search(r"[A-Za-z]", raw):
            raise ValueError("Phone number cannot contain letters.")
        digits = re.sub(r"[\s\-().]+", "", raw)
        if re.fullmatch(r"\+91[6-9]\d{9}", digits):
            return digits
        if re.fullmatch(r"91[6-9]\d{9}", digits):
            return f"+{digits}"
        if re.fullmatch(r"0?[6-9]\d{9}", digits):
            return f"+91{digits[-10:]}"
        if re.fullmatch(r"\+[1-9]\d{6,14}", digits):
            return digits
        if re.fullmatch(r"\d{7,15}", digits):
            return digits
        raise ValueError("Enter a valid phone number.")

    @model_validator(mode="after")
    def _validate_country_and_postal(self) -> "ShippingAddressRequest":
        self.country = self.country.strip().upper()
        if not re.fullmatch(r"[A-Z]{2}", self.country):
            raise ValueError("Country must be a valid 2-letter ISO code.")

        if (
            self.country == "IN"
            and re.fullmatch(r"\d{7,15}", self.phone)
            and not re.fullmatch(r"\+91[6-9]\d{9}", self.phone)
        ):
            raise ValueError("Enter a valid 10-digit Indian mobile number.")

        if self.country not in _NO_POSTAL_CODE_COUNTRIES:
            if not self.postal_code:
                raise ValueError("Postal / ZIP code is required for the selected country.")
            pattern = _POSTAL_PATTERNS.get(self.country)
            if pattern is not None and not pattern.fullmatch(self.postal_code):
                if self.country == "IN":
                    raise ValueError("PIN code must be exactly 6 digits.")
                raise ValueError("Enter a valid postal / ZIP code for the selected country.")
            if pattern is None and len(self.postal_code) < 2:
                raise ValueError("Enter a valid postal / ZIP code.")

        return self


class DirectOrderItemRequest(BaseModel):
    """Item reference submitted at checkout; prices are always resolved from DB."""

    product_variant_id: uuid.UUID | None = None
    slug: str | None = Field(default=None, max_length=100)
    size: str | None = Field(default=None, max_length=20)
    quantity: Annotated[int, Field(ge=1, le=99)]

    @model_validator(mode="after")
    def _validate_target(self) -> "DirectOrderItemRequest":
        if self.product_variant_id is None and not (self.slug and self.size):
            raise ValueError("Provide either product_variant_id or both slug and size.")
        return self


class OrderCreateRequest(BaseModel):
    """Checkout request to convert the active cart into a durable order."""
    """Checkout request to convert the active cart or validated items into a durable order."""

    shipping_address: ShippingAddressRequest
    idempotency_key: Annotated[str, Field(min_length=8, max_length=100)]
    payment_preference: Literal["upi", "card", "netbanking", "wallet"] | None = None
    items: list[DirectOrderItemRequest] | None = Field(default=None, max_length=25)


class OrderItemResponse(BaseModel):
    """Immutable purchase-time snapshot of an ordered item."""

    id: uuid.UUID
    product_id: uuid.UUID | None = None
    product_variant_id: uuid.UUID | None = None
    product_name_snapshot: str
    sku_snapshot: str
    selected_size: str
    selected_colour: str
    quantity: int
    unit_price_minor_units: int
    total_minor_units: int

    model_config = ConfigDict(from_attributes=True)


class PaymentResponse(BaseModel):
    """Payment attempt representation."""

    id: uuid.UUID
    order_id: uuid.UUID
    provider: str
    provider_payment_id: str | None = None
    provider_order_id: str | None = None
    amount_minor_units: int
    currency: str
    payment_status: str
    failure_reason_code: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderResponse(BaseModel):
    """Customer order representation including item snapshots and payments."""

    id: uuid.UUID
    order_number: str
    order_status: str
    payment_status: str
    subtotal_minor_units: int
    shipping_minor_units: int
    discount_minor_units: int
    tax_minor_units: int
    total_minor_units: int
    currency: str
    shipping_address_snapshot: dict[str, Any]
    tax_inclusive: bool | None = None
    items: list[OrderItemResponse]
    payments: list[PaymentResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def _derive_tax_inclusive(self) -> "OrderResponse":
        if self.tax_inclusive is None:
            snapshot_flag = (self.shipping_address_snapshot or {}).get("tax_inclusive")
            if isinstance(snapshot_flag, bool):
                self.tax_inclusive = snapshot_flag
            elif self.tax_minor_units > 0:
                inclusive_total = (
                    self.subtotal_minor_units
                    + self.shipping_minor_units
                    - self.discount_minor_units
                )
                exclusive_total = inclusive_total + self.tax_minor_units
                if self.total_minor_units == inclusive_total:
                    self.tax_inclusive = True
                elif self.total_minor_units == exclusive_total:
                    self.tax_inclusive = False
        return self


class OrderListResponse(BaseModel):
    """Paginated list of orders owned by the authenticated customer."""

    items: list[OrderResponse]
    total: int
    limit: int
    offset: int


class PaymentInitiateRequest(BaseModel):
    """Request to initiate a payment attempt for an existing order."""

    idempotency_key: Annotated[str, Field(min_length=8, max_length=100)]


class PaymentInitiateResponse(BaseModel):
    """Response returned when a payment attempt is initiated with a configured gateway."""

    payment: PaymentResponse
    provider_checkout_payload: dict[str, Any] = Field(default_factory=dict)


class WebhookAckResponse(BaseModel):
    """Acknowledgement returned to payment gateway webhooks."""

    received: bool
    status: str
    event_id: str


class CommerceConfigResponse(BaseModel):
    """Public checkout and payment mode configuration (never contains secrets)."""

    checkout_enabled: bool
    payment_mode: str  # "disabled", "mock", "razorpay", "fake_test"
    currency: str = "INR"
    shipping_minor_units: int | None = None
    tax_basis_points: int | None = None
    tax_inclusive: bool = False
    supported_methods: list[str] = Field(default_factory=lambda: ["upi", "card", "netbanking", "wallet"])


class PaymentVerifyRequest(BaseModel):
    """Callback payload submitted after Razorpay or mock checkout completion."""

    provider_order_id: str = Field(min_length=3, max_length=100)
    provider_payment_id: str = Field(min_length=3, max_length=100)
    signature: str | None = Field(default=None, max_length=256)
    mock_outcome: Literal["success", "failed", "cancelled"] | None = None


class PaymentVerifyResponse(BaseModel):
    """Authoritative order and payment verification result."""

    verified: bool
    is_test_payment: bool = False
    order: OrderResponse
    payment: PaymentResponse
