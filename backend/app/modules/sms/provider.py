"""SMS and WhatsApp provider abstractions for phone verification and urgent scan alerts.

Supports:
- Development logging provider (masks numbers, never logs plaintext OTP/messages in production).
- In-memory provider for unit/integration testing.
- Configurable production hook for Twilio / AWS SNS / Infobip / WhatsApp Business.
"""

import asyncio
import logging
from abc import ABC, abstractmethod

import httpx

logger = logging.getLogger(__name__)


def mask_phone_number(phone: str) -> str:
    """Mask phone number for safe logging (e.g. +91*****3210)."""
    if len(phone) <= 6:
        return "***"
    return f"{phone[:3]}*****{phone[-4:]}"


class SMSProvider(ABC):
    """Abstract SMS provider interface."""

    @abstractmethod
    async def send_verification_otp(
        self,
        *,
        to_phone: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        """Send a one-time verification passcode to the specified phone.

        Returns True if the message was accepted for delivery.
        """
        ...

    @abstractmethod
    async def send_scan_alert_sms(
        self,
        *,
        to_phone: str,
        message: str,
    ) -> bool:
        """Send an urgent scan alert SMS to the pet owner.

        Returns True if the message was accepted for delivery.
        """
        ...


class LoggingSMSProvider(SMSProvider):
    """Development SMS provider that logs delivery metadata without exposing plaintext OTP."""

    async def send_verification_otp(
        self,
        *,
        to_phone: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        masked = mask_phone_number(to_phone)
        logger.info(
            "DEV SMS: Verification OTP dispatched to %s | challenge_id=%s",
            masked,
            challenge_id,
        )
        return True

    async def send_scan_alert_sms(
        self,
        *,
        to_phone: str,
        message: str,
    ) -> bool:
        masked = mask_phone_number(to_phone)
        logger.info(
            "DEV SMS: Scan alert dispatched to %s | message=%s",
            masked,
            message,
        )
        return True


class InMemorySMSProvider(SMSProvider):
    """In-memory test SMS provider that stores sent messages for test assertions."""

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, str]] = []

    async def send_verification_otp(
        self,
        *,
        to_phone: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        self.sent_messages.append(
            {
                "to_phone": to_phone,
                "challenge_id": challenge_id,
                "otp_code": otp_code,
                "type": "otp",
            }
        )
        return True

    async def send_scan_alert_sms(
        self,
        *,
        to_phone: str,
        message: str,
    ) -> bool:
        self.sent_messages.append(
            {
                "to_phone": to_phone,
                "message": message,
                "type": "scan_alert",
            }
        )
        return True

    def clear(self) -> None:
        self.sent_messages.clear()


class TwilioSMSProvider(SMSProvider):
    """Production Twilio SMS provider adapter with HTTP client, timeouts, callbacks and bounded retries.

    Fails safely (returns False) if credentials or sender configuration are missing.
    """

    def __init__(
        self,
        account_sid: str | None = None,
        auth_token: str | None = None,
        from_number: str | None = None,
        messaging_service_sid: str | None = None,
        status_callback_url: str | None = None,
    ) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.messaging_service_sid = messaging_service_sid
        self.status_callback_url = status_callback_url
        self.last_message_sid: str | None = None
        self.last_status: str | None = None

    async def _post_message(self, to_phone: str, body: str) -> bool:
        if not self.account_sid or not self.auth_token:
            logger.warning("[DEV SIMULATED] Twilio SMS provider is unconfigured. Returning False safely.")
            return False
        if not self.from_number and not self.messaging_service_sid:
            logger.warning("[DEV SIMULATED] Twilio SMS sender is unconfigured. Returning False safely.")
            return False

        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        data: dict[str, str] = {
            "To": to_phone,
            "Body": body,
        }
        if self.from_number:
            data["From"] = self.from_number
        elif self.messaging_service_sid:
            data["MessagingServiceSid"] = self.messaging_service_sid

        if self.status_callback_url:
            data["StatusCallback"] = self.status_callback_url

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
                    resp = await client.post(
                        url,
                        data=data,
                        auth=(self.account_sid, self.auth_token),
                    )
                    if resp.status_code in (200, 201):
                        resp_data = resp.json()
                        self.last_message_sid = resp_data.get("sid")
                        self.last_status = resp_data.get("status")
                        logger.info(
                            "TWILIO SMS: Accepted | MessageSid=%s | Status=%s | To=%s",
                            self.last_message_sid,
                            self.last_status,
                            mask_phone_number(to_phone),
                        )
                        return True
                    if 400 <= resp.status_code < 500:
                        logger.error("TWILIO SMS client error %s: %s", resp.status_code, resp.text)
                        return False
            except (httpx.RequestError, httpx.TimeoutException) as exc:
                if attempt == max_attempts:
                    logger.error("TWILIO SMS failed after %d attempts: %s", max_attempts, exc)
                    return False
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
        return False

    async def send_verification_otp(
        self,
        *,
        to_phone: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        body = f"Your Furrever security code is: {otp_code}. Valid for 10 minutes. Never share this code."
        return await self._post_message(to_phone, body)

    async def send_scan_alert_sms(
        self,
        *,
        to_phone: str,
        message: str,
    ) -> bool:
        return await self._post_message(to_phone, message)


# Default singleton instance (lazily initialized from configuration)
_sms_provider: SMSProvider | None = None


def get_sms_provider() -> SMSProvider:
    """Return the active SMS provider based on application configuration."""
    global _sms_provider
    if _sms_provider is None:
        from app.core.config import settings

        provider_type = (getattr(settings, "SMS_PROVIDER", None) or "logging").lower()
        if provider_type == "twilio":
            _sms_provider = TwilioSMSProvider(
                account_sid=getattr(settings, "TWILIO_ACCOUNT_SID", None),
                auth_token=getattr(settings, "TWILIO_AUTH_TOKEN", None),
                from_number=getattr(settings, "TWILIO_FROM_NUMBER", None),
                messaging_service_sid=getattr(settings, "TWILIO_MESSAGING_SERVICE_SID", None),
                status_callback_url=getattr(settings, "TWILIO_STATUS_CALLBACK_URL", None),
            )
        elif provider_type in ("in_memory", "memory"):
            _sms_provider = InMemorySMSProvider()
        else:
            _sms_provider = LoggingSMSProvider()
    return _sms_provider


def set_sms_provider(provider: SMSProvider | None) -> None:
    """Override SMS provider (used in tests)."""
    global _sms_provider
    _sms_provider = provider


# WhatsApp Provider Abstraction

class WhatsAppProvider(ABC):
    """Abstract WhatsApp provider interface."""

    @abstractmethod
    async def send_verification_otp(
        self,
        *,
        to_phone: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        """Send a one-time phone verification passcode over WhatsApp.

        Returns True if the message was accepted for delivery.
        """
        ...

    @abstractmethod
    async def send_scan_alert_whatsapp(
        self,
        *,
        to_phone: str,
        message: str,
        content_variables: dict[str, str] | None = None,
        media_url: str | None = None,
    ) -> bool:
        """Send an urgent scan alert WhatsApp message to the pet owner.

        Returns True if the message was accepted for delivery.
        """
        ...


class LoggingWhatsAppProvider(WhatsAppProvider):
    """Development WhatsApp provider that logs delivery metadata without exposing OTP."""

    async def send_verification_otp(
        self,
        *,
        to_phone: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        masked = mask_phone_number(to_phone)
        logger.info(
            "DEV WHATSAPP: Verification OTP dispatched to %s | challenge_id=%s",
            masked,
            challenge_id,
        )
        return True

    async def send_scan_alert_whatsapp(
        self,
        *,
        to_phone: str,
        message: str,
        content_variables: dict[str, str] | None = None,
        media_url: str | None = None,
    ) -> bool:
        masked = mask_phone_number(to_phone)
        logger.info(
            "DEV WHATSAPP: Scan alert dispatched to %s | message=%s | variables=%s | media_url=%s",
            masked,
            message,
            content_variables,
            media_url,
        )
        return True


class InMemoryWhatsAppProvider(WhatsAppProvider):
    """In-memory test WhatsApp provider that stores sent messages for assertions."""

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, str]] = []

    async def send_verification_otp(
        self,
        *,
        to_phone: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        self.sent_messages.append(
            {
                "to_phone": to_phone,
                "challenge_id": challenge_id,
                "otp_code": otp_code,
                "type": "phone_verification_otp",
            }
        )
        return True

    async def send_scan_alert_whatsapp(
        self,
        *,
        to_phone: str,
        message: str,
        content_variables: dict[str, str] | None = None,
        media_url: str | None = None,
    ) -> bool:
        entry: dict[str, str] = {
            "to_phone": to_phone,
            "message": message,
            "type": "scan_alert",
        }
        if media_url:
            entry["media_url"] = media_url
        self.sent_messages.append(entry)
        return True

    def clear(self) -> None:
        self.sent_messages.clear()


class TwilioWhatsAppProvider(WhatsAppProvider):
    """Production Twilio WhatsApp provider adapter with HTTP client, templates, callbacks and bounded retries.

    Fails safely (returns False) if credentials, sender configuration, or required templates are missing.
    """

    def __init__(
        self,
        account_sid: str | None = None,
        auth_token: str | None = None,
        from_number: str | None = None,
        messaging_service_sid: str | None = None,
        content_sid: str | None = None,
        auth_content_sid: str | None = None,
        status_callback_url: str | None = None,
    ) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.messaging_service_sid = messaging_service_sid
        self.content_sid = content_sid
        self.auth_content_sid = auth_content_sid
        self.status_callback_url = status_callback_url
        self.last_message_sid: str | None = None
        self.last_status: str | None = None

    async def send_verification_otp(
        self,
        *,
        to_phone: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        import json

        if not self.account_sid or not self.auth_token:
            logger.warning("Twilio WhatsApp credentials unconfigured for OTP dispatch. Returning False.")
            return False
        if not self.from_number and not self.messaging_service_sid:
            logger.warning("Twilio WhatsApp sender unconfigured for OTP dispatch. Returning False.")
            return False
        if not self.auth_content_sid:
            logger.warning("Twilio WhatsApp auth template (TWILIO_WHATSAPP_AUTH_CONTENT_SID) unconfigured. Returning False.")
            return False

        to_formatted = to_phone if to_phone.startswith("whatsapp:") else f"whatsapp:{to_phone}"
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        data: dict[str, str] = {
            "To": to_formatted,
            "ContentSid": self.auth_content_sid,
            "ContentVariables": json.dumps({"1": otp_code}),
        }
        if self.from_number:
            from_formatted = self.from_number if self.from_number.startswith("whatsapp:") else f"whatsapp:{self.from_number}"
            data["From"] = from_formatted
        elif self.messaging_service_sid:
            data["MessagingServiceSid"] = self.messaging_service_sid
        if self.status_callback_url:
            data["StatusCallback"] = self.status_callback_url

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
                    resp = await client.post(
                        url,
                        data=data,
                        auth=(self.account_sid, self.auth_token),
                    )
                    if resp.status_code in (200, 201):
                        resp_data = resp.json()
                        self.last_message_sid = resp_data.get("sid")
                        self.last_status = resp_data.get("status")
                        logger.info(
                            "TWILIO WHATSAPP OTP: Accepted | MessageSid=%s | Status=%s | To=%s | challenge_id=%s",
                            self.last_message_sid,
                            self.last_status,
                            mask_phone_number(to_phone),
                            challenge_id,
                        )
                        return True
                    if 400 <= resp.status_code < 500:
                        logger.error("TWILIO WHATSAPP OTP client error %s", resp.status_code)
                        return False
            except (httpx.RequestError, httpx.TimeoutException) as exc:
                if attempt == max_attempts:
                    logger.error("TWILIO WHATSAPP OTP failed after %d attempts: %s", max_attempts, type(exc).__name__)
                    return False
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
        return False

    async def send_scan_alert_whatsapp(
        self,
        *,
        to_phone: str,
        message: str,
        content_variables: dict[str, str] | None = None,
        media_url: str | None = None,
    ) -> bool:
        if not self.account_sid or not self.auth_token:
            logger.warning("[DEV SIMULATED] Twilio WhatsApp provider credentials unconfigured. Returning False safely.")
            return False
        if not self.from_number and not self.messaging_service_sid:
            logger.warning("[DEV SIMULATED] Twilio WhatsApp sender unconfigured. Returning False safely.")
            return False

        to_formatted = to_phone if to_phone.startswith("whatsapp:") else f"whatsapp:{to_phone}"

        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        data: dict[str, str] = {
            "To": to_formatted,
        }

        if self.from_number:
            from_formatted = self.from_number if self.from_number.startswith("whatsapp:") else f"whatsapp:{self.from_number}"
            data["From"] = from_formatted
        elif self.messaging_service_sid:
            data["MessagingServiceSid"] = self.messaging_service_sid

        # Support Twilio Content API template messages outside 24-hr window
        if self.content_sid:
            import json
            data["ContentSid"] = self.content_sid
            if content_variables:
                data["ContentVariables"] = json.dumps(content_variables)
        else:
            data["Body"] = message
            if media_url:
                data["MediaUrl"] = media_url

        if self.status_callback_url:
            data["StatusCallback"] = self.status_callback_url

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
                    resp = await client.post(
                        url,
                        data=data,
                        auth=(self.account_sid, self.auth_token),
                    )
                    if resp.status_code in (200, 201):
                        resp_data = resp.json()
                        self.last_message_sid = resp_data.get("sid")
                        self.last_status = resp_data.get("status")
                        logger.info(
                            "TWILIO WHATSAPP: Accepted | MessageSid=%s | Status=%s | To=%s",
                            self.last_message_sid,
                            self.last_status,
                            mask_phone_number(to_phone),
                        )
                        return True
                    if 400 <= resp.status_code < 500:
                        logger.error("TWILIO WHATSAPP client error %s: %s", resp.status_code, resp.text)
                        return False
            except (httpx.RequestError, httpx.TimeoutException) as exc:
                if attempt == max_attempts:
                    logger.error("TWILIO WHATSAPP failed after %d attempts: %s", max_attempts, exc)
                    return False
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
        return False


# Default singleton instance (lazily initialized from configuration)
_whatsapp_provider: WhatsAppProvider | None = None


def get_whatsapp_provider() -> WhatsAppProvider:
    """Return the active WhatsApp provider based on application configuration."""
    global _whatsapp_provider
    if _whatsapp_provider is None:
        from app.core.config import settings

        provider_type = (getattr(settings, "WHATSAPP_PROVIDER", None) or "logging").lower()
        if provider_type == "twilio":
            from_num = getattr(settings, "TWILIO_WHATSAPP_FROM_NUMBER", None) or getattr(settings, "TWILIO_FROM_NUMBER", None)
            _whatsapp_provider = TwilioWhatsAppProvider(
                account_sid=getattr(settings, "TWILIO_ACCOUNT_SID", None),
                auth_token=getattr(settings, "TWILIO_AUTH_TOKEN", None),
                from_number=from_num,
                messaging_service_sid=getattr(settings, "TWILIO_MESSAGING_SERVICE_SID", None),
                content_sid=getattr(settings, "TWILIO_WHATSAPP_CONTENT_SID", None),
                auth_content_sid=getattr(settings, "TWILIO_WHATSAPP_AUTH_CONTENT_SID", None),
                status_callback_url=getattr(settings, "TWILIO_STATUS_CALLBACK_URL", None),
            )
        elif provider_type in ("in_memory", "memory"):
            _whatsapp_provider = InMemoryWhatsAppProvider()
        else:
            _whatsapp_provider = LoggingWhatsAppProvider()
    return _whatsapp_provider


def set_whatsapp_provider(provider: WhatsAppProvider | None) -> None:
    """Override WhatsApp provider (used in tests)."""
    global _whatsapp_provider
    _whatsapp_provider = provider
