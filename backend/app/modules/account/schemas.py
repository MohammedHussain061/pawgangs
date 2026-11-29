"""Pydantic v2 schemas for authenticated user personal data export."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ExportedOAuthIdentity(BaseModel):
    provider: str
    email: str | None = None
    email_verified: bool
    created_at: datetime


class ExportedAccountProfile(BaseModel):
    user_id: uuid.UUID
    email: str
    status: str
    email_verified_at: datetime | None = None
    phone_number: str | None = None
    phone_verified_at: datetime | None = None
    is_whatsapp_enabled: bool
    sms_alerts_enabled: bool
    sms_alerts_enabled_at: datetime | None = None
    whatsapp_alerts_enabled: bool
    whatsapp_alerts_enabled_at: datetime | None = None
    public_disclosure_acknowledged_at: datetime | None = None
    has_password: bool
    linked_oauth_providers: list[ExportedOAuthIdentity] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ExportedConsentRecord(BaseModel):
    id: uuid.UUID
    purpose: str
    policy_version: str
    decision: str
    occurred_at: datetime
    metadata: dict[str, Any] | None = None


class ExportedMediaMetadata(BaseModel):
    photo_url: str | None = None
    storage_backend: str
    accessible_via_authorized_endpoint: bool
    local_file_present: bool | None = None
    file_size_bytes: int | None = None


class ExportedPetRecord(BaseModel):
    id: uuid.UUID
    name: str
    species: str
    breed: str | None = None
    age_display: str | None = None
    gender: str | None = None
    coat_colour: str | None = None
    medical_information: str | None = None
    care_instructions: str | None = None
    temperament: str | None = None
    feeding_warnings: str | None = None
    collar_colour: str | None = None
    distinguishing_features: str | None = None
    responds_to_names: str | None = None
    status: str
    lost_message: str | None = None
    photo_url: str | None = None
    media: ExportedMediaMetadata
    visibility_settings: dict[str, bool] = Field(default_factory=dict)
    is_deleted: bool
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ExportedTagClaim(BaseModel):
    claim_id: uuid.UUID
    tag_id: uuid.UUID
    display_serial: str
    tag_state: str
    claim_status: str
    claimed_at: datetime
    released_at: datetime | None = None


class ExportedTagAssignment(BaseModel):
    assignment_id: uuid.UUID
    tag_id: uuid.UUID
    pet_id: uuid.UUID
    assigned_at: datetime
    unassigned_at: datetime | None = None


class ExportedScanEvent(BaseModel):
    id: uuid.UUID
    pet_id: uuid.UUID
    tag_id: uuid.UUID
    location_provenance: str
    coarse_area: str | None = None
    generalized_latitude: float | None = None
    generalized_longitude: float | None = None
    uncertainty_radius_meters: int | None = None
    location_consent_status: str
    disclosure_version: str
    location_consent_at: datetime | None = None
    created_at: datetime


class ExportedNotificationDelivery(BaseModel):
    id: uuid.UUID
    scan_event_id: uuid.UUID
    notification_type: str
    recipient: str
    status: str
    attempts: int
    created_at: datetime
    sent_at: datetime | None = None
    delivered_at: datetime | None = None


class ExportedNotification(BaseModel):
    id: uuid.UUID
    pet_id: uuid.UUID
    tag_id: uuid.UUID
    scan_event_id: uuid.UUID
    title: str
    message: str
    coarse_location: str | None = None
    location_shared: bool
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class ExportedCartItem(BaseModel):
    id: uuid.UUID
    product_variant_id: uuid.UUID
    quantity: int
    created_at: datetime


class ExportedCart(BaseModel):
    id: uuid.UUID
    status: str
    items: list[ExportedCartItem] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ExportedOrderItem(BaseModel):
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


class ExportedPayment(BaseModel):
    id: uuid.UUID
    provider: str
    provider_payment_id: str | None = None
    provider_order_id: str | None = None
    amount_minor_units: int
    currency: str
    payment_status: str
    failure_reason_code: str | None = None
    created_at: datetime
    updated_at: datetime


class ExportedOrder(BaseModel):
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
    shipping_address: dict[str, Any]
    items: list[ExportedOrderItem] = Field(default_factory=list)
    payments: list[ExportedPayment] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class UserDataExportResponse(BaseModel):
    """Complete self-service personal data export for the authenticated user."""

    export_version: str = "1.0"
    exported_at: datetime
    account: ExportedAccountProfile
    consents: list[ExportedConsentRecord] = Field(default_factory=list)
    pets: list[ExportedPetRecord] = Field(default_factory=list)
    smart_tags: list[ExportedTagClaim] = Field(default_factory=list)
    tag_assignments: list[ExportedTagAssignment] = Field(default_factory=list)
    recovery_scans: list[ExportedScanEvent] = Field(default_factory=list)
    notifications: list[ExportedNotification] = Field(default_factory=list)
    notification_deliveries: list[ExportedNotificationDelivery] = Field(default_factory=list)
    carts: list[ExportedCart] = Field(default_factory=list)
    orders: list[ExportedOrder] = Field(default_factory=list)
    shipping_addresses: list[dict[str, Any]] = Field(default_factory=list)
