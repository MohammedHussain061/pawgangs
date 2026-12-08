"""Email provider interface for sending verification emails.

This is a stub implementation for development. Production should integrate
with a real email service (SendGrid, SES, Mailgun, etc.) once approved.
"""

import asyncio
import base64
import hashlib
import logging
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from functools import lru_cache
from typing import Any

import httpx
from pydantic import SecretStr

from app.modules.email.templates import (
    PAW_BADGE_ASSET_PATH,
    PAW_BADGE_CID,
    build_password_reset_email,
    build_password_reset_otp_email,
    build_scan_alert_email,
    build_verification_otp_email,
)


@lru_cache(maxsize=1)
def _load_paw_badge_bytes() -> bytes:
    """Load the Pawgangs header paw-badge PNG asset for inline CID embedding."""
    return PAW_BADGE_ASSET_PATH.read_bytes()

logger = logging.getLogger(__name__)


class EmailProvider(ABC):
    """Abstract email provider interface."""

    @abstractmethod
    async def send_verification_email(
        self,
        to_email: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        """Send an email verification challenge. Returns True if sent successfully."""
        ...

    @abstractmethod
    async def send_password_reset_email(
        self,
        to_email: str,
        reset_token: str,
        reset_url: str | None = None,
    ) -> bool:
        """Send a password reset email. Returns True if sent successfully."""
        ...

    @abstractmethod
    async def send_password_reset_otp_email(
        self,
        to_email: str,
        otp_code: str,
        expires_minutes: int = 15,
    ) -> bool:
        """Send a password reset OTP email. Returns True if sent successfully."""
        ...

    @abstractmethod
    async def send_scan_alert_email(
        self,
        to_email: str,
        pet_name: str,
        scan_time: str,
        coarse_location: str | None,
        dashboard_url: str,
    ) -> bool:
        """Send an urgent alert email to the owner that their pet's tag was scanned."""
        ...


class LoggingEmailProvider(EmailProvider):
    """Development email provider that logs to stdout."""

    async def send_verification_email(
        self,
        to_email: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        # SECURITY: Never log plaintext OTP code!
        logger.info(
            "DEV EMAIL: Verification email to %s | challenge_id=%s",
            to_email,
            challenge_id,
        )
        return True

    async def send_password_reset_email(
        self,
        to_email: str,
        reset_token: str,
        reset_url: str | None = None,
    ) -> bool:
        # SECURITY: Never log plaintext or partial password reset tokens!
        logger.info(
            "DEV EMAIL: Password reset requested for %s (token redacted)",
            to_email,
        )
        return True

    async def send_password_reset_otp_email(
        self,
        to_email: str,
        otp_code: str,
        expires_minutes: int = 15,
    ) -> bool:
        # SECURITY: Never log plaintext OTP codes!
        logger.info(
            "DEV EMAIL: Password reset OTP requested for %s (expires_minutes=%d, otp redacted)",
            to_email,
            expires_minutes,
        )
        return True

    async def send_scan_alert_email(
        self,
        to_email: str,
        pet_name: str,
        scan_time: str,
        coarse_location: str | None,
        dashboard_url: str,
    ) -> bool:
        logger.info(
            "DEV EMAIL: Scan Alert to %s | Pet: %s | Time: %s | Location: %s | Dashboard: %s",
            to_email,
            pet_name,
            scan_time,
            coarse_location or "Location not shared",
            dashboard_url,
        )
        return True


class InMemoryEmailProvider(EmailProvider):
    """In-memory email provider for testing that records sent OTPs without logging."""

    def __init__(self) -> None:
        self.sent_challenges: dict[str, dict[str, str]] = {}
        self.latest_otp: str | None = None
        self.sent_resets: dict[str, dict[str, str | None]] = {}
        self.latest_reset_token: str | None = None
        self.latest_reset_url: str | None = None
        self.sent_reset_otps: dict[str, dict[str, str | int]] = {}
        self.latest_reset_otp: str | None = None

    async def send_verification_email(
        self,
        to_email: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        self.sent_challenges[challenge_id] = {
            "to_email": to_email,
            "otp_code": otp_code,
        }
        self.latest_otp = otp_code
        return True

    async def send_password_reset_email(
        self,
        to_email: str,
        reset_token: str,
        reset_url: str | None = None,
    ) -> bool:
        self.sent_resets[to_email] = {
            "token": reset_token,
            "url": reset_url,
        }
        self.latest_reset_token = reset_token
        self.latest_reset_url = reset_url
        return True

    async def send_password_reset_otp_email(
        self,
        to_email: str,
        otp_code: str,
        expires_minutes: int = 15,
    ) -> bool:
        self.sent_reset_otps[to_email] = {
            "otp_code": otp_code,
            "expires_minutes": expires_minutes,
        }
        self.latest_reset_otp = otp_code
        return True

    async def send_scan_alert_email(
        self,
        to_email: str,
        pet_name: str,
        scan_time: str,
        coarse_location: str | None,
        dashboard_url: str,
    ) -> bool:
        self.sent_challenges[f"scan_alert_{len(self.sent_challenges)}"] = {
            "to_email": to_email,
            "pet_name": pet_name,
            "scan_time": scan_time,
            "coarse_location": coarse_location or "Location not shared",
            "dashboard_url": dashboard_url,
        }
        return True

    def clear(self) -> None:
        self.sent_challenges.clear()
        self.latest_otp = None
        self.sent_resets.clear()
        self.latest_reset_token = None
        self.latest_reset_url = None
        self.sent_reset_otps.clear()
        self.latest_reset_otp = None



class SendGridEmailProvider(EmailProvider):
    """Production SendGrid Email provider using async HTTP client with retries and timeouts."""

    def __init__(
        self,
        api_key: str | None = None,
        from_email: str = "alerts@furever.pet",
        from_name: str = "Furrever Pet Recovery",
        frontend_base_url: str = "http://localhost:3000",
    ) -> None:
        self.api_key = api_key
        self.from_email = from_email
        self.from_name = from_name
        self.frontend_base_url = frontend_base_url.rstrip("/")

    async def _send_mail(
        self,
        to_email: str,
        subject: str,
        text_content: str,
        html_content: str | None = None,
    ) -> bool:
        if not self.api_key:
            logger.warning("[DEV SIMULATED] SendGrid email provider is unconfigured (SENDGRID_API_KEY missing). Returning False safely.")
            return False

        url = "https://api.sendgrid.com/v3/mail/send"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        content_items = [{"type": "text/plain", "value": text_content}]
        if html_content:
            content_items.append({"type": "text/html", "value": html_content})

        payload: dict[str, Any] = {
            "personalizations": [{"to": [{"email": to_email}]}],
            "from": {"email": self.from_email, "name": self.from_name},
            "subject": subject,
            "content": content_items,
        }
        if html_content and f"cid:{PAW_BADGE_CID}" in html_content:
            payload["attachments"] = [
                {
                    "content": base64.b64encode(_load_paw_badge_bytes()).decode("ascii"),
                    "type": "image/png",
                    "filename": PAW_BADGE_ASSET_PATH.name,
                    "disposition": "inline",
                    "content_id": PAW_BADGE_CID,
                }
            ]

        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
                    resp = await client.post(url, json=payload, headers=headers)
                    if resp.status_code in (200, 202):
                        logger.info("SENDGRID: Email accepted by provider for %s (status=%s)", to_email, resp.status_code)
                        return True
                    if 400 <= resp.status_code < 500:
                        logger.error("SENDGRID client error %s: %s", resp.status_code, resp.text)
                        return False
                    logger.warning("SENDGRID server error %s (attempt %d/%d): %s", resp.status_code, attempt, max_attempts, resp.text)
            except httpx.RequestError as exc:
                if attempt == max_attempts:
                    logger.error("SENDGRID network failure after %d attempts: %s", max_attempts, exc)
                    return False
                logger.warning("SENDGRID retryable exception on attempt %d/%d: %s", attempt, max_attempts, exc)
            if attempt < max_attempts:
                await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
        return False

    async def send_verification_email(
        self,
        to_email: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        verify_url = f"{self.frontend_base_url}/sign-in?mode=verify&challenge_id={challenge_id}"
        subject, text, html = build_verification_otp_email(
            otp_code=otp_code,
            challenge_id=challenge_id,
            verify_url=verify_url,
            expires_minutes=10,
        )
        return await self._send_mail(to_email, subject, text, html)

    async def send_password_reset_email(
        self,
        to_email: str,
        reset_token: str,
        reset_url: str | None = None,
    ) -> bool:
        target_url = reset_url or f"{self.frontend_base_url}/sign-in?mode=reset#token={reset_token}"
        subject, text, html = build_password_reset_email(
            reset_url=target_url,
            expires_minutes=15,
        )
        return await self._send_mail(to_email, subject, text, html)

    async def send_password_reset_otp_email(
        self,
        to_email: str,
        otp_code: str,
        expires_minutes: int = 15,
    ) -> bool:
        subject, text, html = build_password_reset_otp_email(
            otp_code=otp_code,
            expires_minutes=expires_minutes,
        )
        return await self._send_mail(to_email, subject, text, html)

    async def send_scan_alert_email(
        self,
        to_email: str,
        pet_name: str,
        scan_time: str,
        coarse_location: str | None,
        dashboard_url: str,
    ) -> bool:
        subject, text, html = build_scan_alert_email(
            pet_name=pet_name,
            scan_time=scan_time,
            coarse_location=coarse_location,
            dashboard_url=dashboard_url,
        )
        return await self._send_mail(to_email, subject, text, html)


def _attach_inline_paw_badge(msg: EmailMessage) -> None:
    """Attach the inline CID paw badge to the HTML EmailMessage part safely."""
    badge_bytes = _load_paw_badge_bytes()
    payload = msg.get_payload()
    if isinstance(payload, str):
        if msg.get_content_type() == "text/html":
            msg.add_related(
                badge_bytes,
                maintype="image",
                subtype="png",
                cid=f"<{PAW_BADGE_CID}>",
                disposition="inline",
                filename=PAW_BADGE_ASSET_PATH.name,
            )
        return
    if not isinstance(payload, list):
        return
    for part in reversed(payload):
        if isinstance(part, EmailMessage) and part.get_content_type() == "text/html":
            part.add_related(
                badge_bytes,
                maintype="image",
                subtype="png",
                cid=f"<{PAW_BADGE_CID}>",
                disposition="inline",
                filename=PAW_BADGE_ASSET_PATH.name,
            )
            return


def _build_smtp_message(
    *,
    from_header: str,
    to_email: str,
    subject: str,
    text_content: str,
    html_content: str | None = None,
) -> EmailMessage:
    """Build a properly nested EmailMessage with optional HTML alternative and inline CID image."""
    msg = EmailMessage()
    msg["From"] = from_header
    msg["To"] = to_email
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    _, from_addr = parseaddr(from_header)
    msg_domain = from_addr.split("@", 1)[1] if "@" in from_addr else None
    msg["Message-ID"] = make_msgid(domain=msg_domain)
    if html_content and not text_content:
        msg.set_content(html_content, subtype="html")
    else:
        msg.set_content(text_content)
        if html_content:
            msg.add_alternative(html_content, subtype="html")
    if html_content and f"cid:{PAW_BADGE_CID}" in html_content:
        _attach_inline_paw_badge(msg)
    return msg


class SmtpEmailProvider(EmailProvider):
    """SMTP email provider supporting local Mailpit and authenticated STARTTLS (e.g. Gmail)."""

    def __init__(
        self,
        host: str = "mailpit",
        port: int = 1025,
        from_email: str = "noreply@pawgangs.local",
        from_name: str = "Pawgangs",
        use_tls: bool = False,
        username: str | None = None,
        password: str | SecretStr | None = None,
        frontend_base_url: str = "http://localhost:8787",
    ) -> None:
        normalized_username = username.strip() if isinstance(username, str) and username.strip() else None
        if isinstance(password, SecretStr):
            normalized_password: SecretStr | None = (
                password if password.get_secret_value().strip() else None
            )
        elif isinstance(password, str) and password.strip():
            normalized_password = SecretStr(password)
        else:
            normalized_password = None

        normalized_host = host.strip().lower()
        requires_auth = normalized_host in {"smtp.gmail.com", "smtp.googlemail.com"}

        if (normalized_username is None) != (normalized_password is None):
            raise ValueError("SMTP_USERNAME and SMTP_PASSWORD must both be configured or both be absent")
        if requires_auth and (normalized_username is None or normalized_password is None):
            raise ValueError("Gmail SMTP requires both SMTP_USERNAME and SMTP_PASSWORD to be configured")
        if (normalized_username is not None or requires_auth) and not use_tls:
            raise ValueError("SMTP_USE_TLS must be enabled when SMTP authentication is configured")

        self.host = host
        self.port = port
        self.from_email = from_email
        self.from_name = from_name
        self.use_tls = use_tls
        self.username = normalized_username
        self._password = normalized_password
        self.frontend_base_url = frontend_base_url.rstrip("/")

    def _send_sync(self, msg: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=10.0) as client:
            if self.use_tls:
                if hasattr(client, "ehlo"):
                    client.ehlo()
                client.starttls()
                if hasattr(client, "ehlo"):
                    client.ehlo()
            if self.username is not None and self._password is not None:
                client.login(self.username, self._password.get_secret_value())
            refused = client.send_message(msg)
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)

    async def _send_mail(
        self,
        to_email: str,
        subject: str,
        text_content: str,
        html_content: str | None = None,
    ) -> bool:
        msg = _build_smtp_message(
            from_header=f"{self.from_name} <{self.from_email}>",
            to_email=to_email,
            subject=subject,
            text_content=text_content,
            html_content=html_content,
        )

        try:
            await asyncio.to_thread(self._send_sync, msg)
            logger.info(
                "SMTP: Email accepted by %s:%s for %s (message_id=%s)",
                self.host,
                self.port,
                to_email,
                msg["Message-ID"],
            )
            return True
        except smtplib.SMTPAuthenticationError:
            logger.error(
                "SMTP authentication failed for %s:%s (credentials and server response redacted)",
                self.host,
                self.port,
            )
            return False
        except smtplib.SMTPSenderRefused as exc:
            logger.error(
                "SMTP sender rejected for %s via %s:%s (code=%s)",
                to_email,
                self.host,
                self.port,
                exc.smtp_code,
            )
            return False
        except smtplib.SMTPRecipientsRefused:
            logger.error(
                "SMTP recipient rejected for %s via %s:%s",
                to_email,
                self.host,
                self.port,
            )
            return False
        except smtplib.SMTPDataError as exc:
            logger.error(
                "SMTP message submission rejected for %s via %s:%s (code=%s)",
                to_email,
                self.host,
                self.port,
                exc.smtp_code,
            )
            return False
        except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected) as exc:
            logger.error(
                "SMTP connection failed to %s:%s (%s)",
                self.host,
                self.port,
                type(exc).__name__,
            )
            return False
        except smtplib.SMTPException as exc:
            logger.error(
                "SMTP delivery failed to %s via %s:%s (%s)",
                to_email,
                self.host,
                self.port,
                type(exc).__name__,
            )
            return False
        except (TimeoutError, OSError) as exc:
            logger.error(
                "SMTP connection failed to %s:%s (%s)",
                self.host,
                self.port,
                type(exc).__name__,
            )
            return False

    async def send_verification_email(
        self,
        to_email: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        verify_url = f"{self.frontend_base_url}/sign-in?mode=verify&challenge_id={challenge_id}"
        subject, text, html = build_verification_otp_email(
            otp_code=otp_code,
            challenge_id=challenge_id,
            verify_url=verify_url,
            expires_minutes=10,
        )
        return await self._send_mail(to_email, subject, text, html)

    async def send_password_reset_email(
        self,
        to_email: str,
        reset_token: str,
        reset_url: str | None = None,
    ) -> bool:
        target_url = reset_url or f"{self.frontend_base_url}/sign-in?mode=reset#token={reset_token}"
        subject, text, html = build_password_reset_email(
            reset_url=target_url,
            expires_minutes=15,
        )
        return await self._send_mail(to_email, subject, text, html)

    async def send_password_reset_otp_email(
        self,
        to_email: str,
        otp_code: str,
        expires_minutes: int = 15,
    ) -> bool:
        subject, text, html = build_password_reset_otp_email(
            otp_code=otp_code,
            expires_minutes=expires_minutes,
        )
        return await self._send_mail(to_email, subject, text, html)

    async def send_scan_alert_email(
        self,
        to_email: str,
        pet_name: str,
        scan_time: str,
        coarse_location: str | None,
        dashboard_url: str,
    ) -> bool:
        subject, text, html = build_scan_alert_email(
            pet_name=pet_name,
            scan_time=scan_time,
            coarse_location=coarse_location,
            dashboard_url=dashboard_url,
        )
        return await self._send_mail(to_email, subject, text, html)


# Global provider instance and config fingerprint
_email_provider: EmailProvider | None = None
_email_provider_manual: bool = False
_email_provider_config_key: tuple[object, ...] | None = None


def _fingerprint_secret(value: object) -> str | None:
    """Return a SHA-256 hex digest for a SecretStr or str secret, or None when absent/empty."""
    if value is None:
        return None
    raw = value.get_secret_value() if isinstance(value, SecretStr) else value
    if not isinstance(raw, str) or not raw.strip():
        return None
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _current_email_config_key(settings: object) -> tuple[object, ...]:
    pw_digest = _fingerprint_secret(getattr(settings, "SMTP_PASSWORD", None))
    return (
        getattr(settings, "ENVIRONMENT", None),
        getattr(settings, "EMAIL_PROVIDER", None),
        getattr(settings, "SMTP_HOST", None),
        getattr(settings, "SMTP_PORT", None),
        getattr(settings, "SMTP_FROM_EMAIL", None),
        getattr(settings, "SMTP_FROM_NAME", None),
        getattr(settings, "SMTP_USE_TLS", None),
        getattr(settings, "SMTP_USERNAME", None),
        pw_digest,
        getattr(settings, "FRONTEND_BASE_URL", None),
        getattr(settings, "SENDGRID_API_KEY", None),
        getattr(settings, "SENDGRID_FROM_EMAIL", None),
        getattr(settings, "SENDGRID_FROM_NAME", None),
    )


def get_email_provider() -> EmailProvider:
    """Get the current email provider based on application configuration."""
    global _email_provider, _email_provider_config_key
    if _email_provider is not None and _email_provider_manual:
        return _email_provider

    from app.core.config import settings

    config_key = _current_email_config_key(settings)
    if _email_provider is None or _email_provider_config_key != config_key:
        provider_type = (settings.EMAIL_PROVIDER or "logging").lower()
        is_deployed = settings.ENVIRONMENT.lower() in {"staging", "production"}
        if provider_type == "smtp":
            if is_deployed:
                smtp_issues = settings.production_smtp_issues()
                if smtp_issues:
                    raise RuntimeError(
                        f"Local SMTP/Mailpit email provider is disabled in {settings.ENVIRONMENT.lower()}: {smtp_issues[0]}"
                    )
            _email_provider = SmtpEmailProvider(
                host=settings.SMTP_HOST or "mailpit",
                port=settings.SMTP_PORT,
                from_email=settings.SMTP_FROM_EMAIL,
                from_name=settings.SMTP_FROM_NAME,
                use_tls=settings.SMTP_USE_TLS,
                username=settings.SMTP_USERNAME,
                password=settings.SMTP_PASSWORD,
                frontend_base_url=settings.FRONTEND_BASE_URL,
            )
        elif provider_type == "sendgrid":
            if is_deployed and not (settings.SENDGRID_API_KEY and settings.SENDGRID_API_KEY.strip()):
                raise RuntimeError("SENDGRID_API_KEY must be configured in deployed environments")
            _email_provider = SendGridEmailProvider(
                api_key=settings.SENDGRID_API_KEY,
                from_email=settings.SENDGRID_FROM_EMAIL,
                from_name=settings.SENDGRID_FROM_NAME,
                frontend_base_url=settings.FRONTEND_BASE_URL,
            )
        elif provider_type in ("in_memory", "memory"):
            if is_deployed:
                raise RuntimeError(
                    f"{settings.ENVIRONMENT.title()} requires an explicit real email provider (e.g. 'smtp' with Gmail or 'sendgrid'); dev sinks are disabled"
                )
            _email_provider = InMemoryEmailProvider()
        else:
            if is_deployed:
                raise RuntimeError(
                    f"{settings.ENVIRONMENT.title()} requires an explicit real email provider (e.g. 'smtp' with Gmail or 'sendgrid'); dev sinks are disabled"
                )
            _email_provider = LoggingEmailProvider()
        _email_provider_config_key = config_key
    return _email_provider


def set_email_provider(provider: EmailProvider | None) -> None:
    """Set the email provider (for testing or production configuration)."""
    global _email_provider, _email_provider_manual, _email_provider_config_key
    _email_provider = provider
    _email_provider_manual = provider is not None
    if provider is None:
        _email_provider_config_key = None