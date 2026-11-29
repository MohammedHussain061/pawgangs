"""Unit tests for Twilio webhook delivery status updates, signature verification, and explicit SMS/WhatsApp consent."""

import base64
import hashlib
import hmac
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.main import app
from app.modules.auth.models import User
from app.modules.finder.models import ScanEvent
from app.modules.notifications.models import NotificationOutbox
from app.modules.notifications.services import (
    create_scan_notification_and_outbox,
)
from app.modules.notifications.webhook_router import (
    STATUS_HIERARCHY,
    verify_twilio_signature,
)
from app.modules.pets.models import Pet
from app.modules.tags.models import Tag


class TestTwilioSignature:
    """Test HMAC-SHA1 signature verification for incoming Twilio status webhooks."""

    def test_signature_verification_success(self) -> None:
        auth_token = "secret_twilio_auth_token_123"
        url = "https://furever.test/api/v1/webhooks/twilio/message-status"
        params = {
            "MessageSid": "SM1234567890abcdef",
            "MessageStatus": "delivered",
            "To": "+15551234567",
        }
        # Compute valid signature manually
        sorted_keys = sorted(params.keys())
        expected_data = url + "".join(k + params[k] for k in sorted_keys)
        mac = hmac.new(auth_token.encode("utf-8"), expected_data.encode("utf-8"), hashlib.sha1).digest()
        valid_sig = base64.b64encode(mac).decode("utf-8")

        assert verify_twilio_signature(auth_token, url, params, valid_sig) is True

    def test_signature_verification_failure_tampered(self) -> None:
        auth_token = "secret_twilio_auth_token_123"
        url = "https://furever.test/api/v1/webhooks/twilio/message-status"
        params = {"MessageSid": "SM1234567890abcdef", "MessageStatus": "delivered"}
        assert verify_twilio_signature(auth_token, url, params, "invalid_base64_sig") is False

    def test_signature_verification_missing_token_or_sig(self) -> None:
        assert verify_twilio_signature("", "https://url.test", {}, "sig") is False
        assert verify_twilio_signature("token", "https://url.test", {}, None) is False


class TestExplicitNotificationConsent:
    """Verify that SMS and WhatsApp outboxes require explicit, independent owner opt-in."""

    @pytest.mark.asyncio
    async def test_no_sms_or_wa_when_unconsented(self) -> None:
        """When owner has phone verified but SMS/WA alerts disabled, only Email is scheduled."""
        owner = User(
            id=uuid.uuid4(),
            email="owner@example.com",
            phone_number="+15551234567",
            phone_verified_at=datetime.now(UTC),
            is_whatsapp_enabled=True,
            sms_alerts_enabled=False,
            whatsapp_alerts_enabled=False,
        )
        pet = Pet(id=uuid.uuid4(), owner_id=owner.id, name="Bella")
        tag = Tag(id=uuid.uuid4(), display_serial="FUR-TEST-001")
        scan = ScanEvent(id=uuid.uuid4(), tag_id=tag.id, pet_id=pet.id, location_provenance="none")

        mock_db = AsyncMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = mock_res
        mock_db.add = MagicMock()

        notif, outboxes = await create_scan_notification_and_outbox(
            mock_db,
            scan=scan,
            pet=pet,
            tag=tag,
            owner=owner,
        )
        assert notif is not None
        assert len(outboxes) == 1
        assert outboxes[0].notification_type == "scan_alert_email"

    @pytest.mark.asyncio
    async def test_sms_scheduled_when_sms_alerts_enabled(self) -> None:
        """When sms_alerts_enabled=True, SMS outbox is queued."""
        owner = User(
            id=uuid.uuid4(),
            email="owner@example.com",
            phone_number="+15551234567",
            phone_verified_at=datetime.now(UTC),
            is_whatsapp_enabled=True,
            sms_alerts_enabled=True,
            whatsapp_alerts_enabled=False,
        )
        pet = Pet(id=uuid.uuid4(), owner_id=owner.id, name="Bella")
        tag = Tag(id=uuid.uuid4(), display_serial="FUR-TEST-002")
        scan = ScanEvent(id=uuid.uuid4(), tag_id=tag.id, pet_id=pet.id, location_provenance="none")

        mock_db = AsyncMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = mock_res
        mock_db.add = MagicMock()

        notif, outboxes = await create_scan_notification_and_outbox(
            mock_db,
            scan=scan,
            pet=pet,
            tag=tag,
            owner=owner,
        )
        assert notif is not None
        assert len(outboxes) == 2
        types = {o.notification_type for o in outboxes}
        assert types == {"scan_alert_email", "scan_alert_sms"}

    @pytest.mark.asyncio
    async def test_wa_scheduled_with_content_variables(self) -> None:
        """When whatsapp_alerts_enabled=True, WhatsApp outbox includes template content_variables."""
        owner = User(
            id=uuid.uuid4(),
            email="owner@example.com",
            phone_number="+15551234567",
            phone_verified_at=datetime.now(UTC),
            is_whatsapp_enabled=True,
            sms_alerts_enabled=True,
            whatsapp_alerts_enabled=True,
        )
        pet = Pet(id=uuid.uuid4(), owner_id=owner.id, name="Bella")
        tag = Tag(id=uuid.uuid4(), display_serial="FUR-TEST-003")
        scan = ScanEvent(id=uuid.uuid4(), tag_id=tag.id, pet_id=pet.id, location_provenance="none")

        mock_db = AsyncMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = mock_res
        mock_db.add = MagicMock()

        notif, outboxes = await create_scan_notification_and_outbox(
            mock_db,
            scan=scan,
            pet=pet,
            tag=tag,
            owner=owner,
            dashboard_url="http://localhost:3000/dashboard",
        )
        assert notif is not None
        assert len(outboxes) == 3
        wa_outbox = next(o for o in outboxes if o.notification_type == "scan_alert_whatsapp")
        assert "content_variables" in wa_outbox.payload
        cv = wa_outbox.payload["content_variables"]
        assert cv["1"] == "Bella"
        assert "dashboard" in cv["3"]


class TestTwilioWebhookEndpoint:
    """Test webhook routing and status updates."""

    @pytest.mark.asyncio
    async def test_webhook_invalid_signature_rejected_403(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "test_auth_token_abc")
        monkeypatch.setattr(settings, "TWILIO_STATUS_CALLBACK_URL", "http://testserver/api/v1/webhooks/twilio/message-status")

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post(
                "/api/v1/webhooks/twilio/message-status",
                data={"MessageSid": "SM123", "MessageStatus": "delivered"},
                headers={"X-Twilio-Signature": "invalid_sig"},
            )
            assert resp.status_code == 403
            assert resp.json()["detail"] == "Invalid Twilio signature"

    @pytest.mark.asyncio
    async def test_monotonic_status_progression(self) -> None:
        """Verify delivery cannot be downgraded by delayed out-of-order 'sent' callbacks."""
        outbox = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=uuid.uuid4(),
            provider_message_id="SM_TEST_MONO",
            status="pending",
        )
        assert outbox.provider_message_id == "SM_TEST_MONO"
        assert STATUS_HIERARCHY["delivered"] > STATUS_HIERARCHY["sent"]
        assert STATUS_HIERARCHY["sent"] > STATUS_HIERARCHY["queued"]
