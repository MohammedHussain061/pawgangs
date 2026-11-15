"""Email provider interface for sending verification emails.

This is a stub implementation for development. Production should integrate
with a real email service (SendGrid, SES, Mailgun, etc.) once approved.
"""

import logging
from abc import ABC, abstractmethod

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
    ) -> bool:
        """Send a password reset email. Returns True if sent successfully."""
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
    ) -> bool:
        logger.info(
            "DEV EMAIL: Password reset to %s | token=%s",
            to_email,
            reset_token[:16] + "...",
        )
        return True


class InMemoryEmailProvider(EmailProvider):
    """In-memory email provider for testing that records sent OTPs without logging."""

    def __init__(self) -> None:
        self.sent_challenges: dict[str, dict[str, str]] = {}
        self.latest_otp: str | None = None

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
    ) -> bool:
        return True

    def clear(self) -> None:
        self.sent_challenges.clear()
        self.latest_otp = None



# Global provider instance
_email_provider: EmailProvider | None = None


def get_email_provider() -> EmailProvider:
    """Get the current email provider."""
    global _email_provider
    if _email_provider is None:
        _email_provider = LoggingEmailProvider()
    return _email_provider


def set_email_provider(provider: EmailProvider) -> None:
    """Set the email provider (for testing or production configuration)."""
    global _email_provider
    _email_provider = provider