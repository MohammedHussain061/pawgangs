"""Unit tests for email providers: Logging, InMemory, and SendGrid adapters."""

from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.modules.email.provider import (
    InMemoryEmailProvider,
    LoggingEmailProvider,
    SendGridEmailProvider,
    get_email_provider,
    set_email_provider,
)


@pytest.mark.asyncio
async def test_logging_email_provider(caplog: pytest.LogCaptureFixture) -> None:
    """LoggingEmailProvider logs safe messages and returns True without logging secrets."""
    provider = LoggingEmailProvider()

    # Verification email
    assert await provider.send_verification_email("user@example.com", "chal-123", "999888") is True
    assert "chal-123" in caplog.text
    assert "999888" not in caplog.text  # OTP never logged

    # Password reset email
    secret_token = "ultra-secret-reset-token-xyz-123"
    assert (
        await provider.send_password_reset_email(
            "user@example.com",
            secret_token,
            f"http://localhost:8000/reset-password.html#token={secret_token}",
        )
        is True
    )
    assert secret_token not in caplog.text  # Reset token never logged
    assert "token redacted" in caplog.text

    # Scan alert email
    assert (
        await provider.send_scan_alert_email(
            "owner@example.com",
            "Bella",
            "2026-11-19 14:00 UTC",
            "Near Hyde Park",
            "http://localhost:8000/dashboard",
        )
        is True
    )
    assert "Bella" in caplog.text


@pytest.mark.asyncio
async def test_in_memory_email_provider() -> None:
    """InMemoryEmailProvider records dispatched messages in memory for test inspections."""
    provider = InMemoryEmailProvider()

    assert await provider.send_verification_email("alice@example.com", "chal-1", "123456") is True
    assert len(provider.sent_challenges) == 1
    assert provider.sent_challenges["chal-1"]["to_email"] == "alice@example.com"
    assert provider.latest_otp == "123456"

    assert await provider.send_password_reset_email("bob@example.com", "token-abc", "http://reset#token-abc") is True
    assert len(provider.sent_resets) == 1
    assert provider.sent_resets["bob@example.com"]["token"] == "token-abc"
    assert provider.latest_reset_token == "token-abc"
    assert provider.latest_reset_url == "http://reset#token-abc"

    assert (
        await provider.send_scan_alert_email(
            "bob@example.com", "Milo", "2026-11-19", None, "http://dash"
        )
        is True
    )

    provider.clear()
    assert len(provider.sent_challenges) == 0
    assert provider.latest_otp is None
    assert len(provider.sent_resets) == 0
    assert provider.latest_reset_token is None


@pytest.mark.asyncio
async def test_sendgrid_missing_api_key(caplog: pytest.LogCaptureFixture) -> None:
    """SendGrid provider safely returns False when API key is missing."""
    provider = SendGridEmailProvider(api_key=None)
    result = await provider._send_mail("test@example.com", "Subject", "Body")
    assert result is False
    assert "unconfigured" in caplog.text


@pytest.mark.asyncio
async def test_sendgrid_successful_dispatch() -> None:
    """SendGrid provider sends correct payload and returns True on HTTP 202."""
    provider = SendGridEmailProvider(
        api_key="SG.fake-test-key-for-unit-test",
        from_email="alerts@furever.pet",
        from_name="Furrever Pets",
    )

    mock_response = httpx.Response(202, request=httpx.Request("POST", "https://api.sendgrid.com/v3/mail/send"))

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_response

        res = await provider.send_password_reset_email(
            "recipient@example.com",
            "test-token-123456",
            "http://localhost:8000/reset-password.html#token=test-token-123456",
        )
        assert res is True
        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args.kwargs
        assert call_kwargs["headers"]["Authorization"] == "Bearer SG.fake-test-key-for-unit-test"
        payload = call_kwargs["json"]
        assert payload["personalizations"][0]["to"][0]["email"] == "recipient@example.com"
        assert payload["from"]["email"] == "alerts@furever.pet"
        assert payload["from"]["name"] == "Furrever Pets"
        assert payload["subject"] == "Reset your Furrever Password"
        assert len(payload["content"]) == 2  # Plain text and HTML


@pytest.mark.asyncio
async def test_sendgrid_client_error_no_retry() -> None:
    """SendGrid 4xx client errors fail immediately without retrying."""
    provider = SendGridEmailProvider(api_key="SG.fake-key")

    mock_response = httpx.Response(
        401,
        text="The provided authorization grant is invalid",
        request=httpx.Request("POST", "https://api.sendgrid.com/v3/mail/send"),
    )

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_response

        res = await provider.send_verification_email("user@example.com", "chal-1", "123456")
        assert res is False
        # Client error must NOT retry
        assert mock_post.call_count == 1


@pytest.mark.asyncio
async def test_sendgrid_server_error_bounded_retry() -> None:
    """SendGrid 5xx server errors retry up to 3 times before failing."""
    provider = SendGridEmailProvider(api_key="SG.fake-key")

    mock_response = httpx.Response(
        500,
        text="Internal Server Error",
        request=httpx.Request("POST", "https://api.sendgrid.com/v3/mail/send"),
    )

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_response

        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            res = await provider._send_mail("test@example.com", "Sub", "Txt")
            assert res is False
            assert mock_post.call_count == 3
            assert mock_sleep.call_count == 2


@pytest.mark.asyncio
async def test_sendgrid_recovers_on_retry() -> None:
    """SendGrid transient failure succeeds on second attempt without sending duplicates."""
    provider = SendGridEmailProvider(api_key="SG.fake-key")

    resp_fail = httpx.Response(503, text="Service Unavailable", request=httpx.Request("POST", "https://api.sendgrid.com/v3/mail/send"))
    resp_success = httpx.Response(202, text="", request=httpx.Request("POST", "https://api.sendgrid.com/v3/mail/send"))

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.side_effect = [resp_fail, resp_success]

        with patch("asyncio.sleep", new_callable=AsyncMock):
            res = await provider._send_mail("test@example.com", "Sub", "Txt")
            assert res is True
            assert mock_post.call_count == 2


@pytest.mark.asyncio
async def test_sendgrid_network_timeout_retry() -> None:
    """SendGrid network timeout retries up to 3 times."""
    provider = SendGridEmailProvider(api_key="SG.fake-key")

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.side_effect = httpx.ConnectTimeout("Connection timed out")

        with patch("asyncio.sleep", new_callable=AsyncMock):
            res = await provider._send_mail("test@example.com", "Sub", "Txt")
            assert res is False
            assert mock_post.call_count == 3


def test_email_provider_factory_configuration() -> None:
    """get_email_provider respects settings.EMAIL_PROVIDER."""
    # Reset global provider
    set_email_provider(None)  # type: ignore[arg-type]

    with patch("app.core.config.settings.EMAIL_PROVIDER", "logging"):
        set_email_provider(None)  # type: ignore[arg-type]
        p = get_email_provider()
        assert isinstance(p, LoggingEmailProvider)

    with patch("app.core.config.settings.EMAIL_PROVIDER", "in_memory"):
        set_email_provider(None)  # type: ignore[arg-type]
        p = get_email_provider()
        assert isinstance(p, InMemoryEmailProvider)

    with (
        patch("app.core.config.settings.EMAIL_PROVIDER", "sendgrid"),
        patch("app.core.config.settings.SENDGRID_API_KEY", "SG.test-key"),
        patch("app.core.config.settings.SENDGRID_FROM_EMAIL", "test@furever.pet"),
        patch("app.core.config.settings.SENDGRID_FROM_NAME", "Test Sender"),
    ):
        set_email_provider(None)  # type: ignore[arg-type]
        p = get_email_provider()
        assert isinstance(p, SendGridEmailProvider)
        assert p.api_key == "SG.test-key"
        assert p.from_email == "test@furever.pet"
        assert p.from_name == "Test Sender"

    # Clean up by setting back to logging provider
    set_email_provider(LoggingEmailProvider())


@pytest.mark.asyncio
async def test_smtp_email_provider_delivers_and_handles_failure() -> None:
    """SmtpEmailProvider formats OTP/reset links and returns False on SMTP transport errors."""
    from typing import Self

    from app.modules.email.provider import SmtpEmailProvider

    provider = SmtpEmailProvider(
        host="mailpit",
        port=1025,
        frontend_base_url="http://localhost:3000",
    )

    sent_messages = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: float = 5.0) -> None:
            self.host = host
            self.port = port

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def send_message(self, msg: object) -> None:
            sent_messages.append(msg)

    with patch("smtplib.SMTP", FakeSMTP):
        ok_verify = await provider.send_verification_email("u@example.in", "chal-1", "654321")
        ok_reset = await provider.send_password_reset_email("u@example.in", "tok-abc")
        assert ok_verify is True
        assert ok_reset is True
        assert len(sent_messages) == 2
        assert "654321" in sent_messages[0].get_body(preferencelist=("plain",)).get_content()
        assert (
            "http://localhost:3000/sign-in?mode=verify&challenge_id=chal-1"
            in sent_messages[0].get_body(preferencelist=("plain",)).get_content()
        )
        assert (
            "http://localhost:3000/sign-in?mode=reset#token=tok-abc"
            in sent_messages[1].get_body(preferencelist=("plain",)).get_content()
        )

    with patch("smtplib.SMTP", side_effect=OSError("Connection refused")):
        failed = await provider.send_verification_email("u@example.in", "chal-2", "111222")
        assert failed is False


def test_smtp_provider_blocked_in_production() -> None:
    """Local SMTP/Mailpit provider must fail closed when ENVIRONMENT=production."""
    with (
        patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
        patch("app.core.config.settings.ENVIRONMENT", "production"),
    ):
        set_email_provider(None)  # type: ignore[arg-type]
        with pytest.raises(RuntimeError, match="disabled in production"):
            get_email_provider()
    set_email_provider(LoggingEmailProvider())
