"""Email provider interface for sending verification emails.

This is a stub implementation for development. Production should integrate
with a real email service (SendGrid, SES, Mailgun, etc.) once approved.
"""

import asyncio
import logging
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage

import httpx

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



class SendGridEmailProvider(EmailProvider):
    """Production SendGrid Email provider using async HTTP client with retries and timeouts."""

    def __init__(
        self,
        api_key: str | None = None,
        from_email: str = "alerts@furever.pet",
        from_name: str = "Furrever Pet Recovery",
    ) -> None:
        self.api_key = api_key
        self.from_email = from_email
        self.from_name = from_name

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

        payload = {
            "personalizations": [{"to": [{"email": to_email}]}],
            "from": {"email": self.from_email, "name": self.from_name},
            "subject": subject,
            "content": content_items,
        }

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
            except (httpx.RequestError, httpx.TimeoutException) as exc:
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
        subject = "Verify your Furrever Account"
        text = f"Your email verification code is: {otp_code}. Valid for 15 minutes."
        html = f"<p>Your email verification code is: <strong>{otp_code}</strong>. Valid for 15 minutes.</p>"
        return await self._send_mail(to_email, subject, text, html)

    async def send_password_reset_email(
        self,
        to_email: str,
        reset_token: str,
        reset_url: str | None = None,
    ) -> bool:
        subject = "Reset your Furrever Password"
        target_url = reset_url or f"http://localhost:8000/reset-password.html#token={reset_token}"
        text = (
            f"Hello,\n\n"
            f"We received a request to reset the password for your Furrever account.\n\n"
            f"To reset your password, visit the link below (valid for 15 minutes):\n"
            f"{target_url}\n\n"
            f"If you did not request a password reset, you can safely disregard this email.\n\n"
            f"Warmly,\nThe Furrever Team\nhttps://furever.pet"
        )
        html = (
            f"<div style='font-family:sans-serif;max-width:560px;margin:0 auto;padding:20px;'>"
            f"<h2 style='color:#b8486b;'>Reset Your Furrever Password</h2>"
            f"<p>We received a request to reset the password for your Furrever account.</p>"
            f"<p><a href='{target_url}' style='background:#b8486b;color:#fff;padding:12px 24px;"
            f"text-decoration:none;border-radius:8px;font-weight:600;display:inline-block;'>Reset Password</a></p>"
            f"<p style='color:#7b6a72;font-size:13px;'>This link is valid for 15 minutes. "
            f"If the button doesn't work, copy and paste this link:<br>{target_url}</p>"
            f"<p style='color:#7b6a72;font-size:12px;'>If you did not request a password reset, please disregard this email.</p>"
            f"</div>"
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
        subject = f"URGENT: {pet_name}'s tag was scanned!"
        loc = coarse_location or "Location not shared"
        text = f"Urgent: {pet_name}'s tag was scanned at {scan_time}.\nLocation: {loc}\nView Dashboard: {dashboard_url}"
        html = f"<h2>Urgent Alert</h2><p><strong>{pet_name}</strong>'s tag was scanned at {scan_time}.</p><p>Coarse Area: {loc}</p><p><a href='{dashboard_url}'>Open Dashboard</a></p>"
        return await self._send_mail(to_email, subject, text, html)


class SmtpEmailProvider(EmailProvider):
    """Local development SMTP email provider (e.g., Mailpit on mailpit:1025)."""

    def __init__(
        self,
        host: str = "mailpit",
        port: int = 1025,
        from_email: str = "noreply@pawgangs.local",
        from_name: str = "Pawgangs",
        use_tls: bool = False,
        frontend_base_url: str = "http://localhost:8787",
    ) -> None:
        self.host = host
        self.port = port
        self.from_email = from_email
        self.from_name = from_name
        self.use_tls = use_tls
        self.frontend_base_url = frontend_base_url.rstrip("/")

    def _send_sync(self, msg: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=5.0) as client:
            if self.use_tls:
                client.starttls()
            client.send_message(msg)

    async def _send_mail(
        self,
        to_email: str,
        subject: str,
        text_content: str,
        html_content: str | None = None,
    ) -> bool:
        msg = EmailMessage()
        msg["From"] = f"{self.from_name} <{self.from_email}>"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(text_content)
        if html_content:
            msg.add_alternative(html_content, subtype="html")

        try:
            await asyncio.to_thread(self._send_sync, msg)
            logger.info("SMTP: Email delivered to %s via %s:%s", to_email, self.host, self.port)
            return True
        except (smtplib.SMTPException, OSError) as exc:
            logger.error(
                "SMTP delivery failed to %s via %s:%s: %s",
                to_email,
                self.host,
                self.port,
                exc,
            )
            return False

    async def send_verification_email(
        self,
        to_email: str,
        challenge_id: str,
        otp_code: str,
    ) -> bool:
        verify_url = f"{self.frontend_base_url}/sign-in?mode=verify&challenge_id={challenge_id}"
        subject = "Verify your Pawgangs account"
        text = (
            f"Welcome to Pawgangs!\n\n"
            f"Your 6-digit email verification code is: {otp_code}\n"
            f"Verification Challenge ID: {challenge_id}\n\n"
            f"Open the verification page here (valid for 10 minutes):\n"
            f"{verify_url}\n"
        )
        html = (
            f"<div style='font-family:sans-serif;max-width:560px;margin:0 auto;padding:20px;'>"
            f"<h2>Verify your Pawgangs account</h2>"
            f"<p>Your 6-digit email verification code is:</p>"
            f"<p style='font-size:28px;font-weight:700;letter-spacing:4px;'>{otp_code}</p>"
            f"<p>Challenge ID: <code>{challenge_id}</code></p>"
            f"<p><a href='{verify_url}'>Verify your email address</a> (valid for 10 minutes).</p>"
            f"</div>"
        )
        return await self._send_mail(to_email, subject, text, html)

    async def send_password_reset_email(
        self,
        to_email: str,
        reset_token: str,
        reset_url: str | None = None,
    ) -> bool:
        target_url = reset_url or f"{self.frontend_base_url}/sign-in?mode=reset#token={reset_token}"
        subject = "Reset your Pawgangs password"
        text = (
            f"Hello,\n\n"
            f"We received a request to reset the password for your Pawgangs account.\n\n"
            f"To reset your password, open this link (valid for 15 minutes):\n"
            f"{target_url}\n\n"
            f"If you did not request a password reset, you can safely ignore this email.\n"
        )
        html = (
            f"<div style='font-family:sans-serif;max-width:560px;margin:0 auto;padding:20px;'>"
            f"<h2>Reset Your Pawgangs Password</h2>"
            f"<p>We received a request to reset the password for your Pawgangs account.</p>"
            f"<p><a href='{target_url}'>Reset Password</a></p>"
            f"<p style='font-size:13px;'>Valid for 15 minutes. Link:<br>{target_url}</p>"
            f"</div>"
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
        subject = f"URGENT: {pet_name}'s tag was scanned!"
        loc = coarse_location or "Location not shared"
        text = f"Urgent: {pet_name}'s tag was scanned at {scan_time}.\nLocation: {loc}\nView Dashboard: {dashboard_url}"
        html = f"<h2>Urgent Alert</h2><p><strong>{pet_name}</strong>'s tag was scanned at {scan_time}.</p><p>Coarse Area: {loc}</p><p><a href='{dashboard_url}'>Open Dashboard</a></p>"
        return await self._send_mail(to_email, subject, text, html)


# Global provider instance
_email_provider: EmailProvider | None = None


def get_email_provider() -> EmailProvider:
    """Get the current email provider based on application configuration."""
    global _email_provider
    if _email_provider is None:
        from app.core.config import settings

        provider_type = (settings.EMAIL_PROVIDER or "logging").lower()
        if provider_type == "smtp":
            if settings.ENVIRONMENT.lower() == "production":
                raise RuntimeError("Local SMTP/Mailpit email provider is disabled in production")
            _email_provider = SmtpEmailProvider(
                host=settings.SMTP_HOST or "mailpit",
                port=settings.SMTP_PORT,
                from_email=settings.SMTP_FROM_EMAIL,
                from_name=settings.SMTP_FROM_NAME,
                use_tls=settings.SMTP_USE_TLS,
                frontend_base_url=settings.FRONTEND_BASE_URL,
            )
        elif provider_type == "sendgrid":
            _email_provider = SendGridEmailProvider(
                api_key=settings.SENDGRID_API_KEY,
                from_email=settings.SENDGRID_FROM_EMAIL,
                from_name=settings.SENDGRID_FROM_NAME,
            )
        elif provider_type in ("in_memory", "memory"):
            _email_provider = InMemoryEmailProvider()
        else:
            _email_provider = LoggingEmailProvider()
    return _email_provider


def set_email_provider(provider: EmailProvider) -> None:
    """Set the email provider (for testing or production configuration)."""
    global _email_provider
    _email_provider = provider