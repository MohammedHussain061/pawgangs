"""Unit tests for email providers: Logging, InMemory, and SendGrid adapters."""

from email.message import EmailMessage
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


def _extract_body_text(msg: EmailMessage, subtype: str) -> str:
    """Extract and decode a plain or html body part from an EmailMessage."""
    part = msg.get_body(preferencelist=(subtype,))
    assert isinstance(part, EmailMessage)
    return str(part.get_content())


def _assert_in_memory_cleared(provider: InMemoryEmailProvider) -> None:
    """Verify InMemoryEmailProvider state is reset without stale flow narrowing."""
    assert len(provider.sent_challenges) == 0
    assert provider.latest_otp is None
    assert len(provider.sent_resets) == 0
    assert provider.latest_reset_token is None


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
    _assert_in_memory_cleared(provider)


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
        assert payload["subject"] == "Reset your Pawgangs password"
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
    set_email_provider(None)

    with patch("app.core.config.settings.EMAIL_PROVIDER", "logging"):
        set_email_provider(None)
        p = get_email_provider()
        assert isinstance(p, LoggingEmailProvider)

    with patch("app.core.config.settings.EMAIL_PROVIDER", "in_memory"):
        set_email_provider(None)
        p = get_email_provider()
        assert isinstance(p, InMemoryEmailProvider)

    with (
        patch("app.core.config.settings.EMAIL_PROVIDER", "sendgrid"),
        patch("app.core.config.settings.SENDGRID_API_KEY", "SG.test-key"),
        patch("app.core.config.settings.SENDGRID_FROM_EMAIL", "test@furever.pet"),
        patch("app.core.config.settings.SENDGRID_FROM_NAME", "Test Sender"),
    ):
        set_email_provider(None)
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

    sent_messages: list[EmailMessage] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: float = 5.0) -> None:
            self.host = host
            self.port = port

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def send_message(self, msg: EmailMessage) -> None:
            sent_messages.append(msg)

    with patch("smtplib.SMTP", FakeSMTP):
        ok_verify = await provider.send_verification_email("u@example.in", "chal-1", "654321")
        ok_reset = await provider.send_password_reset_email("u@example.in", "tok-abc")
        assert ok_verify is True
        assert ok_reset is True
        assert len(sent_messages) == 2
        assert "654321" in _extract_body_text(sent_messages[0], "plain")
        assert (
            "http://localhost:3000/sign-in?mode=verify&challenge_id=chal-1"
            in _extract_body_text(sent_messages[0], "plain")
        )
        assert (
            "http://localhost:3000/sign-in?mode=reset#token=tok-abc"
            in _extract_body_text(sent_messages[1], "plain")
        )

    with patch("smtplib.SMTP", side_effect=OSError("Connection refused")):
        failed = await provider.send_verification_email("u@example.in", "chal-2", "111222")
        assert failed is False


def test_smtp_provider_blocked_in_production() -> None:
    """Local SMTP/Mailpit provider must fail closed when ENVIRONMENT=production."""
    with (
        patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
        patch("app.core.config.settings.ENVIRONMENT", "production"),
        patch("app.core.config.settings.SMTP_HOST", "mailpit"),
    ):
        set_email_provider(None)
        with pytest.raises(RuntimeError, match="disabled in production"):
            get_email_provider()
    set_email_provider(LoggingEmailProvider())


@pytest.mark.asyncio
async def test_gmail_smtp_starttls_before_login_and_scan_alert() -> None:
    """Gmail SMTP connects to smtp.gmail.com:587, runs STARTTLS before login, and sends emails."""
    from typing import Self

    from pydantic import SecretStr

    from app.modules.email.provider import SmtpEmailProvider

    provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        from_email="alerts@pawgangs.test",
        use_tls=True,
        username="pawgangs.test@gmail.com",
        password=SecretStr("app-pass-16chars"),
        frontend_base_url="http://localhost:3000",
    )

    events: list[tuple[str, object]] = []

    class FakeGmailSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            events.append(("connect", (host, port)))

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> tuple[int, bytes]:
            events.append(("ehlo", None))
            return (250, b"OK")

        def starttls(self) -> tuple[int, bytes]:
            events.append(("starttls", None))
            return (220, b"Ready")

        def login(self, user: str, password: str) -> tuple[int, bytes]:
            events.append(("login", (user, password)))
            return (235, b"Accepted")

        def send_message(self, msg: EmailMessage) -> None:
            events.append(("send_message", msg))

    with patch("smtplib.SMTP", FakeGmailSMTP):
        ok_otp = await provider.send_verification_email("owner@example.in", "chal-gmail", "123456")
        ok_scan = await provider.send_scan_alert_email(
            "owner@example.in",
            "Milo",
            "2026-12-05T14:00:00Z",
            "Indiranagar, Bengaluru",
            "http://localhost:3000/dashboard",
        )

    assert ok_otp is True
    assert ok_scan is True

    # Verify exact Gmail SMTP sequence: connect -> ehlo -> starttls -> ehlo -> login -> send_message
    first_send_ops = [op for op, _ in events[:6]]
    assert first_send_ops == ["connect", "ehlo", "starttls", "ehlo", "login", "send_message"]
    assert ("connect", ("smtp.gmail.com", 587)) in events
    assert ("login", ("pawgangs.test@gmail.com", "app-pass-16chars")) in events


@pytest.mark.asyncio
async def test_mailpit_unauthenticated_compatibility() -> None:
    """Mailpit continues working on mailpit:1025 without STARTTLS or SMTP login."""
    from typing import Self

    from app.modules.email.provider import SmtpEmailProvider

    provider = SmtpEmailProvider(host="mailpit", port=1025, use_tls=False)
    calls: list[str] = []

    class FakeMailpitSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            calls.append(f"connect:{host}:{port}")

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            calls.append("starttls")

        def login(self, user: str, password: str) -> None:
            calls.append("login")

        def send_message(self, msg: EmailMessage) -> None:
            calls.append("send_message")

    with patch("smtplib.SMTP", FakeMailpitSMTP):
        ok = await provider.send_password_reset_email("owner@example.in", "reset-tok")

    assert ok is True
    assert calls == ["connect:mailpit:1025", "send_message"]


@pytest.mark.asyncio
async def test_smtp_auth_failure_redacts_password_and_server_response(caplog: pytest.LogCaptureFixture) -> None:
    """Authentication failures return False and never log passwords or SMTP auth responses."""
    import smtplib
    from typing import Self

    from pydantic import SecretStr

    from app.modules.email.provider import SmtpEmailProvider

    secret_app_pw = "super-secret-gmail-app-pw"
    auth_response_text = b"535-5.7.8 Username and Password not accepted sensitive-response"

    provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        use_tls=True,
        username="pawgangs.test@gmail.com",
        password=SecretStr(secret_app_pw),
    )

    class FailingAuthSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> tuple[int, bytes]:
            return (250, b"OK")

        def starttls(self) -> tuple[int, bytes]:
            return (220, b"Ready")

        def login(self, user: str, password: str) -> None:
            raise smtplib.SMTPAuthenticationError(535, auth_response_text)

    with caplog.at_level("ERROR"), patch("smtplib.SMTP", FailingAuthSMTP):
        ok = await provider.send_verification_email("owner@example.in", "chal-fail", "999888")

    assert ok is False
    assert secret_app_pw not in caplog.text
    assert "sensitive-response" not in caplog.text
    assert "535-5.7.8" not in caplog.text
    assert "SMTP authentication failed" in caplog.text


def test_smtp_auth_validation_rules() -> None:
    """Username/password must be paired and TLS is required when auth is enabled."""
    from pydantic import SecretStr

    from app.core.config import Settings
    from app.modules.email.provider import SmtpEmailProvider

    with pytest.raises(ValueError, match="both be configured or both be absent"):
        SmtpEmailProvider(host="smtp.gmail.com", port=587, use_tls=True, username="u@gmail.com")

    with pytest.raises(ValueError, match="both be configured or both be absent"):
        SmtpEmailProvider(host="smtp.gmail.com", port=587, use_tls=True, password="secret")

    with pytest.raises(ValueError, match="SMTP_USE_TLS must be enabled"):
        SmtpEmailProvider(
            host="smtp.gmail.com",
            port=587,
            use_tls=False,
            username="u@gmail.com",
            password="secret",
        )

    with pytest.raises(ValueError, match="both be configured or both be absent"):
        Settings(SMTP_USE_TLS=True, SMTP_USERNAME="u@gmail.com", SMTP_PASSWORD=None)

    with pytest.raises(ValueError, match="SMTP_USE_TLS must be enabled"):
        Settings(SMTP_USE_TLS=False, SMTP_USERNAME="u@gmail.com", SMTP_PASSWORD=SecretStr("secret"))

    # Empty strings from compose/env normalize cleanly to None for unauthenticated Mailpit
    mailpit_settings = Settings.model_validate(
        {
            "SMTP_HOST": "mailpit",
            "SMTP_PORT": 1025,
            "SMTP_USE_TLS": False,
            "SMTP_USERNAME": "",
            "SMTP_PASSWORD": "",
        }
    )
    assert mailpit_settings.SMTP_USERNAME is None
    assert mailpit_settings.SMTP_PASSWORD is None


def test_get_email_provider_wires_smtp_credentials() -> None:
    """get_email_provider passes SMTP_USERNAME/SMTP_PASSWORD to SmtpEmailProvider and blocks prod."""
    from pydantic import SecretStr

    from app.modules.email.provider import SmtpEmailProvider

    with (
        patch("app.core.config.settings.ENVIRONMENT", "development"),
        patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
        patch("app.core.config.settings.SMTP_HOST", "smtp.gmail.com"),
        patch("app.core.config.settings.SMTP_PORT", 587),
        patch("app.core.config.settings.SMTP_USE_TLS", True),
        patch("app.core.config.settings.SMTP_USERNAME", "pawgangs.test@gmail.com"),
        patch("app.core.config.settings.SMTP_PASSWORD", SecretStr("app-pass")),
    ):
        set_email_provider(None)
        p = get_email_provider()
        assert isinstance(p, SmtpEmailProvider)
        assert p.host == "smtp.gmail.com"
        assert p.port == 587
        assert p.use_tls is True
        assert p.username == "pawgangs.test@gmail.com"
        assert "app-pass" not in repr(p._password)

    with (
        patch("app.core.config.settings.ENVIRONMENT", "production"),
        patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
        patch("app.core.config.settings.SMTP_HOST", "mailpit"),
        patch("app.core.config.settings.SMTP_PORT", 1025),
        patch("app.core.config.settings.SMTP_USE_TLS", False),
        patch("app.core.config.settings.SMTP_USERNAME", None),
        patch("app.core.config.settings.SMTP_PASSWORD", None),
    ):
        set_email_provider(None)
        with pytest.raises(RuntimeError, match="disabled in production"):
            get_email_provider()

    set_email_provider(LoggingEmailProvider())


@pytest.mark.asyncio
async def test_smtp_server_disconnected_returns_false_safely(caplog: pytest.LogCaptureFixture) -> None:
    """SMTPServerDisconnected returns False without raising or exposing credentials."""
    import smtplib
    from typing import Self

    from pydantic import SecretStr

    from app.modules.email.provider import SmtpEmailProvider

    secret_app_pw = "secret-gmail-app-pw"
    provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        use_tls=True,
        username="pawgangs4@gmail.com",
        password=SecretStr(secret_app_pw),
    )

    class DisconnectingSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> tuple[int, bytes]:
            return (250, b"OK")

        def starttls(self) -> tuple[int, bytes]:
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

    with caplog.at_level("ERROR"), patch("smtplib.SMTP", DisconnectingSMTP):
        ok = await provider.send_password_reset_email("owner@example.in", "reset-tok")

    assert ok is False
    assert secret_app_pw not in caplog.text
    assert "SMTP connection failed" in caplog.text


def test_compose_api_and_worker_forward_identical_smtp_settings() -> None:
    """Both api and worker services in compose.yaml forward identical SMTP env vars."""
    from pathlib import Path

    compose_text = Path(__file__).resolve().parents[3].joinpath("compose.yaml").read_text(encoding="utf-8")
    expected_vars = [
        "EMAIL_PROVIDER=${EMAIL_PROVIDER:-smtp}",
        "SMTP_HOST=${SMTP_HOST:-mailpit}",
        "SMTP_PORT=${SMTP_PORT:-1025}",
        "SMTP_USE_TLS=${SMTP_USE_TLS:-false}",
        "SMTP_USERNAME=${SMTP_USERNAME:-}",
        "SMTP_PASSWORD=${SMTP_PASSWORD:-}",
        "SMTP_FROM_EMAIL=${SMTP_FROM_EMAIL:-noreply@pawgangs.local}",
        "SMTP_FROM_NAME=${SMTP_FROM_NAME:-Pawgangs}",
    ]
    for var_line in expected_vars:
        assert compose_text.count(var_line) == 2, f"Expected {var_line} in both api and worker"


@pytest.mark.asyncio
async def test_branded_registration_and_password_reset_otp_templates(caplog: pytest.LogCaptureFixture) -> None:
    """Registration and password-reset OTP emails render branded responsive HTML + plain text without logging OTPs."""
    from typing import Self

    from app.modules.email.provider import LoggingEmailProvider, SmtpEmailProvider

    sent_messages: list[EmailMessage] = []

    class CapturingSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> tuple[int, bytes]:
            return (250, b"OK")

        def starttls(self) -> tuple[int, bytes]:
            return (220, b"Ready")

        def login(self, user: str, password: str) -> tuple[int, bytes]:
            return (235, b"Accepted")

        def send_message(self, msg: EmailMessage) -> None:
            sent_messages.append(msg)

    provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        from_email="alerts@pawgangs.test",
        use_tls=True,
        username="alerts@pawgangs.test",
        password="app-pass-16chars",
        frontend_base_url="http://localhost:3000",
    )

    with caplog.at_level("INFO"), patch("smtplib.SMTP", CapturingSMTP):
        ok_reg = await provider.send_verification_email("new@example.com", "chal-reg-1", "482910")
        ok_reset = await provider.send_password_reset_otp_email("owner@example.com", "739104", expires_minutes=15)

    assert ok_reg is True
    assert ok_reset is True
    assert len(sent_messages) == 2
    assert "482910" not in caplog.text
    assert "739104" not in caplog.text

    reg_msg, reset_msg = sent_messages
    assert reg_msg["Subject"] == "Verify your Pawgangs account"
    reg_text = _extract_body_text(reg_msg, "plain")
    reg_html = _extract_body_text(reg_msg, "html")
    assert "482910" in reg_text and "10 minutes" in reg_text
    assert "Challenge ID" not in reg_text
    assert "482910" in reg_html and "viewport" in reg_html and "pawgangs" in reg_html
    assert "Welcome to Pawgangs!" in reg_html
    assert "#3B3E79" in reg_html and "#252E7A" in reg_html and "#F8B897" in reg_html
    assert "#F7EBD3" in reg_html and "#FDF8EE" in reg_html and "#FFFDF9" in reg_html
    assert "#E6D6B8" in reg_html
    assert "#b8486b" not in reg_html
    assert "Challenge ID" not in reg_html
    assert "/sign-in?mode=verify&amp;challenge_id=chal-reg-1" in reg_html
    assert "Verify your email address" in reg_html

    assert reset_msg["Subject"] == "Your Pawgangs password reset code"
    reset_text = _extract_body_text(reset_msg, "plain")
    reset_html = _extract_body_text(reset_msg, "html")
    assert "739104" in reset_text and "15 minutes" in reset_text and "don't share" in reset_text.lower()
    assert "739104" in reset_html and "viewport" in reset_html and "Let&#x27;s reset your password" in reset_html
    assert "#3B3E79" in reset_html and "#252E7A" in reset_html and "#F8B897" in reset_html
    assert "#b8486b" not in reset_html

    # LoggingEmailProvider must also redact password-reset OTP
    logging_provider = LoggingEmailProvider()
    with caplog.at_level("INFO"):
        assert await logging_provider.send_password_reset_otp_email("owner@example.com", "555666") is True
    assert "555666" not in caplog.text


@pytest.mark.asyncio
async def test_password_reset_link_email_brand_and_no_raw_url_in_html() -> None:
    """Password reset email uses Pawgangs indigo/peach/cream branding, friendly copy, and hides raw URL from HTML text."""
    from typing import Self

    from app.core.config import Settings
    from app.modules.email.provider import SmtpEmailProvider

    sent_messages: list[EmailMessage] = []

    class CapturingSMTP:
        def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> tuple[int, bytes]:
            return (250, b"OK")

        def starttls(self) -> tuple[int, bytes]:
            return (220, b"Ready")

        def login(self, user: str, password: str) -> tuple[int, bytes]:
            return (235, b"Accepted")

        def send_message(self, msg: EmailMessage) -> None:
            sent_messages.append(msg)

    provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        use_tls=True,
        username="pawgangs4@gmail.com",
        password="app-pass-16chars",
        frontend_base_url="https://pawgangs.example",
    )
    with patch("smtplib.SMTP", CapturingSMTP):
        ok = await provider.send_password_reset_email("owner@example.com", "secret-reset-tok")

    assert ok is True
    msg = sent_messages[0]
    assert msg["Subject"] == "Reset your Pawgangs password"
    plain = _extract_body_text(msg, "plain")
    html = _extract_body_text(msg, "html")

    expected_url = "https://pawgangs.example/sign-in?mode=reset#token=secret-reset-tok"
    assert expected_url in plain
    assert f'href="{expected_url}"' in html
    assert html.count(expected_url) == 1  # Only inside CTA href, not printed as raw body text
    assert "Reset my password" in html
    assert "Let&#x27;s reset your password" in html
    assert "#3B3E79" in html and "#252E7A" in html and "#F8B897" in html
    assert "#F7EBD3" in html and "#FDF8EE" in html and "#FFFDF9" in html and "#E6D6B8" in html
    assert "#b8486b" not in html
    assert "15 minutes" in html

    # Production readiness rejects localhost FRONTEND_BASE_URL
    prod_settings = Settings(FRONTEND_BASE_URL="http://localhost:8080")
    issues = prod_settings.production_readiness_issues()
    assert any("localhost" in issue for issue in issues)


def test_all_transactional_templates_share_unified_two_tier_header() -> None:
    """All 4 transactional HTML templates share the #3B3E79 top bar, #F7EBD3 logo band, and pawgangs. wordmark."""
    from app.modules.email.templates import (
        build_password_reset_email,
        build_password_reset_otp_email,
        build_scan_alert_email,
        build_verification_otp_email,
    )

    samples = [
        build_verification_otp_email(otp_code="123456", challenge_id="cid", verify_url="https://pawgangs.com/sign-in?mode=verify&challenge_id=cid"),
        build_password_reset_otp_email(otp_code="654321"),
        build_password_reset_email(reset_url="https://pawgangs.com/sign-in?mode=reset#token=tok"),
        build_scan_alert_email(pet_name="Milo", scan_time="2026-12-06 15:30 UTC", coarse_location="Indiranagar, Bengaluru", dashboard_url="https://pawgangs.com/dashboard/scans"),
    ]
    for _subj, text, html in samples:
        assert text.strip()
        assert "<!DOCTYPE html>" in html
        assert "<html lang=\"en\">" in html
        assert "<meta name=\"viewport\"" in html
        assert '<meta name="color-scheme" content="light only">' in html
        assert '<meta name="supported-color-schemes" content="light only">' in html
        assert "color-scheme:light only;" in html
        assert "max-width:600px;width:100%;" in html
        assert "background-color:#3B3E79;height:42px;" in html
        assert "background-color:#F7EBD3;padding:24px 28px;border-bottom:1px solid #E6D6B8;" in html
        assert 'src="cid:pawgangs-paw-badge"' in html
        assert html.count('src="cid:pawgangs-paw-badge"') == 1
        assert 'alt="Pawgangs official logo"' in html
        assert "width:14px;height:10px;background-color:#252E7A;" not in html
        assert "vertical-align:middle;" in html
        assert "background-color:#F7EBD3;border-top:1px solid #E6D6B8;" in html
        assert "padding:22px 28px 28px;" in html
        assert "overflow-wrap:break-word;" in html
        assert "pawgangs<span style=\"color:#F8B897;\">.</span>" in html
        assert "&zwnj;" not in html
        assert "PAWGANGS" not in html
        assert "#b8486b" not in html


def test_gmail_missing_credentials_and_tls_fail_safely() -> None:
    """Gmail SMTP fails clearly at init/config validation instead of silently sending unauthenticated."""
    from app.core.config import Settings
    from app.modules.email.provider import SmtpEmailProvider

    with pytest.raises(ValueError, match="Gmail SMTP requires both SMTP_USERNAME and SMTP_PASSWORD"):
        SmtpEmailProvider(host="smtp.gmail.com", port=587, use_tls=True)

    with pytest.raises(ValueError, match="Gmail SMTP requires both SMTP_USERNAME and SMTP_PASSWORD"):
        Settings.model_validate(
            {
                "EMAIL_PROVIDER": "smtp",
                "SMTP_HOST": "smtp.gmail.com",
                "SMTP_PORT": 587,
                "SMTP_USE_TLS": True,
                "SMTP_USERNAME": "",
                "SMTP_PASSWORD": "",
            }
        )

    with pytest.raises(ValueError, match="SMTP_USE_TLS must be enabled"):
        SmtpEmailProvider(
            host="smtp.gmail.com",
            port=587,
            use_tls=False,
            username="pawgangs4@gmail.com",
            password="app-pass-16chars",
        )


@pytest.mark.asyncio
async def test_smtp_sender_recipient_and_submission_failures(caplog: pytest.LogCaptureFixture) -> None:
    """Sender rejection, recipient rejection, connection errors, and data errors are distinguished without leaking secrets."""
    import smtplib
    from typing import Self

    from app.modules.email.provider import SmtpEmailProvider

    secret_pw = "super-secret-app-pw"
    provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        use_tls=True,
        username="pawgangs4@gmail.com",
        password=secret_pw,
    )

    def make_smtp(exc_to_raise: Exception) -> type:
        class FailingSendSMTP:
            def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
                pass

            def __enter__(self) -> Self:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def ehlo(self) -> tuple[int, bytes]:
                return (250, b"OK")

            def starttls(self) -> tuple[int, bytes]:
                return (220, b"Ready")

            def login(self, user: str, password: str) -> tuple[int, bytes]:
                return (235, b"Accepted")

            def send_message(self, msg: EmailMessage) -> None:
                raise exc_to_raise

        return FailingSendSMTP

    with caplog.at_level("ERROR"):
        with patch("smtplib.SMTP", make_smtp(smtplib.SMTPSenderRefused(550, b"sensitive-sender-err", "a@b.com"))):
            assert await provider.send_verification_email("u@example.com", "c1", "111222") is False
        assert "SMTP sender rejected" in caplog.text
        assert "sensitive-sender-err" not in caplog.text

        caplog.clear()
        with patch("smtplib.SMTP", make_smtp(smtplib.SMTPRecipientsRefused({"u@example.com": (550, b"sensitive-rcpt")}))):
            assert await provider.send_verification_email("u@example.com", "c2", "111222") is False
        assert "SMTP recipient rejected" in caplog.text
        assert "sensitive-rcpt" not in caplog.text

        caplog.clear()
        with patch("smtplib.SMTP", make_smtp(smtplib.SMTPDataError(554, b"sensitive-data-err"))):
            assert await provider.send_verification_email("u@example.com", "c3", "111222") is False
        assert "SMTP message submission rejected" in caplog.text
        assert "sensitive-data-err" not in caplog.text

        caplog.clear()
        with patch("smtplib.SMTP", side_effect=smtplib.SMTPConnectError(421, b"Service unavailable")):
            assert await provider.send_verification_email("u@example.com", "c4", "111222") is False
        assert "SMTP connection failed" in caplog.text

    assert secret_pw not in caplog.text


def test_email_provider_singleton_refreshes_on_config_change() -> None:
    """get_email_provider caches identical config and refreshes automatically when settings change."""
    from pydantic import SecretStr

    from app.modules.email.provider import SmtpEmailProvider

    set_email_provider(None)
    try:
        with (
            patch("app.core.config.settings.ENVIRONMENT", "development"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
            patch("app.core.config.settings.SMTP_HOST", "mailpit"),
            patch("app.core.config.settings.SMTP_PORT", 1025),
            patch("app.core.config.settings.SMTP_USE_TLS", False),
            patch("app.core.config.settings.SMTP_USERNAME", None),
            patch("app.core.config.settings.SMTP_PASSWORD", None),
        ):
            p1 = get_email_provider()
            p2 = get_email_provider()
            assert p1 is p2
            assert isinstance(p1, SmtpEmailProvider)
            assert p1.host == "mailpit"

        with (
            patch("app.core.config.settings.ENVIRONMENT", "development"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
            patch("app.core.config.settings.SMTP_HOST", "smtp.gmail.com"),
            patch("app.core.config.settings.SMTP_PORT", 587),
            patch("app.core.config.settings.SMTP_USE_TLS", True),
            patch("app.core.config.settings.SMTP_USERNAME", "pawgangs4@gmail.com"),
            patch("app.core.config.settings.SMTP_PASSWORD", SecretStr("app-pass-16chars")),
        ):
            p3 = get_email_provider()
            assert p3 is not p1
            assert isinstance(p3, SmtpEmailProvider)
            assert p3.host == "smtp.gmail.com"
            assert p3.username == "pawgangs4@gmail.com"
    finally:
        set_email_provider(LoggingEmailProvider())


def test_email_config_key_hashes_smtp_password_and_refreshes_on_change() -> None:
    """_current_email_config_key stores a SHA-256 digest instead of plaintext and refreshes on password change."""
    import hashlib
    from types import SimpleNamespace

    from pydantic import SecretStr

    import app.modules.email.provider as provider_mod
    from app.modules.email.provider import SmtpEmailProvider, _current_email_config_key

    base_kwargs = {
        "ENVIRONMENT": "development",
        "EMAIL_PROVIDER": "smtp",
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": 587,
        "SMTP_FROM_EMAIL": "alerts@pawgangs.test",
        "SMTP_FROM_NAME": "Pawgangs",
        "SMTP_USE_TLS": True,
        "SMTP_USERNAME": "pawgangs4@gmail.com",
        "FRONTEND_BASE_URL": "http://localhost:8080",
        "SENDGRID_API_KEY": None,
        "SENDGRID_FROM_EMAIL": "alerts@furever.pet",
        "SENDGRID_FROM_NAME": "Pawgangs",
    }

    secret_pw = "app-password-secret-1"
    expected_digest = hashlib.sha256(secret_pw.encode("utf-8")).hexdigest()

    key_secret = _current_email_config_key(SimpleNamespace(**base_kwargs, SMTP_PASSWORD=SecretStr(secret_pw)))
    key_plain = _current_email_config_key(SimpleNamespace(**base_kwargs, SMTP_PASSWORD=secret_pw))
    assert key_secret == key_plain
    assert secret_pw not in key_secret
    assert expected_digest in key_secret

    key_changed = _current_email_config_key(
        SimpleNamespace(**base_kwargs, SMTP_PASSWORD=SecretStr("app-password-secret-2"))
    )
    assert key_changed != key_secret

    key_none = _current_email_config_key(SimpleNamespace(**base_kwargs, SMTP_PASSWORD=None))
    key_empty_str = _current_email_config_key(SimpleNamespace(**base_kwargs, SMTP_PASSWORD=""))
    key_empty_secret = _current_email_config_key(SimpleNamespace(**base_kwargs, SMTP_PASSWORD=SecretStr("   ")))
    assert key_none == key_empty_str == key_empty_secret
    assert key_none[8] is None

    # Provider recreation on password change without storing plaintext in _email_provider_config_key
    set_email_provider(None)
    try:
        with (
            patch("app.core.config.settings.ENVIRONMENT", "development"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
            patch("app.core.config.settings.SMTP_HOST", "smtp.gmail.com"),
            patch("app.core.config.settings.SMTP_PORT", 587),
            patch("app.core.config.settings.SMTP_USE_TLS", True),
            patch("app.core.config.settings.SMTP_USERNAME", "pawgangs4@gmail.com"),
            patch("app.core.config.settings.SMTP_PASSWORD", SecretStr(secret_pw)),
        ):
            p1 = get_email_provider()
            assert isinstance(p1, SmtpEmailProvider)
            assert provider_mod._email_provider_config_key is not None
            assert secret_pw not in provider_mod._email_provider_config_key
            assert expected_digest in provider_mod._email_provider_config_key

        with (
            patch("app.core.config.settings.ENVIRONMENT", "development"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
            patch("app.core.config.settings.SMTP_HOST", "smtp.gmail.com"),
            patch("app.core.config.settings.SMTP_PORT", 587),
            patch("app.core.config.settings.SMTP_USE_TLS", True),
            patch("app.core.config.settings.SMTP_USERNAME", "pawgangs4@gmail.com"),
            patch("app.core.config.settings.SMTP_PASSWORD", SecretStr("app-password-secret-2")),
        ):
            p2 = get_email_provider()
            assert isinstance(p2, SmtpEmailProvider)
            assert p2 is not p1
    finally:
        set_email_provider(LoggingEmailProvider())


def test_email_preheader_is_clean_and_non_sensitive() -> None:
    """All transactional templates use minimal generic preheaders without whitespace hacks or secret leakage."""
    import re

    from app.modules.email.templates import (
        build_password_reset_email,
        build_password_reset_otp_email,
        build_scan_alert_email,
        build_verification_otp_email,
    )

    _, _, reset_html = build_password_reset_email(reset_url="https://pawgangs.test/reset?token=secret-tok-123")
    assert "Reset your Pawgangs password using the secure link inside." in reset_html
    assert "&zwnj;" not in reset_html

    _, _, verify_html = build_verification_otp_email(
        otp_code="482910",
        challenge_id="chal-1",
        verify_url="https://pawgangs.test/verify",
    )
    verify_preheader = re.search(r"<div style=\"display:none;[^\"]*\">(.*?)</div>", verify_html)
    assert verify_preheader is not None
    assert "482910" not in verify_preheader.group(1)
    assert "Verify your email address to activate your Pawgangs account." in verify_preheader.group(1)

    _, _, reset_otp_html = build_password_reset_otp_email(otp_code="739104")
    reset_otp_preheader = re.search(r"<div style=\"display:none;[^\"]*\">(.*?)</div>", reset_otp_html)
    assert reset_otp_preheader is not None
    assert "739104" not in reset_otp_preheader.group(1)
    assert "Use your one-time verification code to reset your Pawgangs password." in reset_otp_preheader.group(1)

    _, _, scan_html = build_scan_alert_email(
        pet_name="Milo",
        scan_time="2026-12-06 15:30 UTC",
        coarse_location="Indiranagar, Bengaluru",
        dashboard_url="https://pawgangs.test/dashboard",
    )
    assert "Milo&#x27;s Pawgangs tag was scanned." in scan_html


@pytest.mark.asyncio
async def test_smtp_and_sendgrid_embed_official_paw_logo_cid_inline() -> None:
    """All transactional emails attach pawgangs-official-logo-email-transparent-512.png as inline CID across SMTP and SendGrid."""
    import base64
    from email.message import EmailMessage
    from unittest.mock import MagicMock

    from app.modules.email.provider import SendGridEmailProvider, SmtpEmailProvider
    from app.modules.email.templates import PAW_BADGE_ASSET_PATH, PAW_BADGE_CID

    assert PAW_BADGE_ASSET_PATH.name == "pawgangs-official-logo-email-transparent-512.png"
    assert PAW_BADGE_ASSET_PATH.is_file()
    expected_bytes = PAW_BADGE_ASSET_PATH.read_bytes()
    captured_msgs: list[EmailMessage] = []

    smtp_provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        from_email="alerts@pawgangs.test",
        from_name="Pawgangs",
        use_tls=True,
        username="alerts@pawgangs.test",
        password="secret-password",
    )
    with patch.object(smtp_provider, "_send_sync", side_effect=captured_msgs.append):
        assert await smtp_provider.send_password_reset_otp_email("real.user+test@gmail.com", "654321") is True
        assert await smtp_provider.send_password_reset_email("real.user+test@gmail.com", "reset-tok-123") is True
        assert await smtp_provider.send_verification_email("real.user+test@gmail.com", "chal-1", "123456") is True
        assert await smtp_provider.send_scan_alert_email("real.user+test@gmail.com", "Milo", "2026-12-08 17:30 UTC", None, "https://pawgangs.test/dashboard") is True

    assert len(captured_msgs) == 4
    for msg in captured_msgs:
        assert msg.get_content_type() == "multipart/alternative"
        top_types = [part.get_content_type() for part in msg.iter_parts()]
        assert top_types == ["text/plain", "multipart/related"]
        related_images = [part for part in msg.walk() if part.get_content_type() == "image/png"]
        assert len(related_images) == 1
        assert related_images[0]["Content-ID"] == f"<{PAW_BADGE_CID}>"
        assert related_images[0].get_content_disposition() == "inline"
        assert related_images[0].get_payload(decode=True) == expected_bytes

    sg_provider = SendGridEmailProvider(
        api_key="SG.test-key",
        from_email="alerts@pawgangs.test",
        from_name="Pawgangs",
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 202
    with patch("app.modules.email.provider.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.post.return_value = mock_resp
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        assert await sg_provider.send_verification_email("real.user+test@gmail.com", "chal-1", "123456") is True

    sent_payload = mock_client.post.call_args.kwargs["json"]
    assert len(sent_payload["attachments"]) == 1
    att = sent_payload["attachments"][0]
    assert att["disposition"] == "inline"
    assert att["content_id"] == PAW_BADGE_CID
    assert att["type"] == "image/png"
    assert att["filename"] == "pawgangs-official-logo-email-transparent-512.png"
    assert base64.b64decode(att["content"]) == expected_bytes


@pytest.mark.asyncio
async def test_smtp_send_mail_logs_acceptance_not_delivery(caplog: pytest.LogCaptureFixture) -> None:
    """SmtpEmailProvider logs SMTP server acceptance rather than claiming inbox delivery."""
    from app.modules.email.provider import SmtpEmailProvider

    provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        from_email="alerts@pawgangs.test",
        from_name="Pawgangs",
        use_tls=True,
        username="alerts@pawgangs.test",
        password="secret-password",
    )
    with (
        patch.object(provider, "_send_sync", return_value=None),
        caplog.at_level("INFO", logger="app.modules.email.provider"),
    ):
        ok = await provider._send_mail("real.user+test@gmail.com", "Subject", "Body")

    assert ok is True
    assert "SMTP: Email accepted by smtp.gmail.com:587 for real.user+test@gmail.com" in caplog.text
    assert "Email delivered" not in caplog.text


def test_smtp_mime_construction_variants_and_string_payload_safety() -> None:
    """Verify HTML-only, text+HTML, inline-CID nesting, and safe string-payload handling."""
    from email.message import EmailMessage

    from app.modules.email.provider import _attach_inline_paw_badge, _build_smtp_message
    from app.modules.email.templates import PAW_BADGE_ASSET_PATH, PAW_BADGE_CID

    expected_bytes = PAW_BADGE_ASSET_PATH.read_bytes()

    # 1. Plain-text + HTML alternative (no CID)
    alt_msg = _build_smtp_message(
        from_header="Pawgangs <alerts@pawgangs.test>",
        to_email="user@pawgangs.test",
        subject="Plain + HTML",
        text_content="Hello plain",
        html_content="<p>Hello HTML</p>",
    )
    assert alt_msg.get_content_type() == "multipart/alternative"
    assert [p.get_content_type() for p in alt_msg.iter_parts()] == ["text/plain", "text/html"]

    # 2. HTML-only without CID -> single-part text/html with string payload
    html_only_msg = _build_smtp_message(
        from_header="Pawgangs <alerts@pawgangs.test>",
        to_email="user@pawgangs.test",
        subject="HTML only",
        text_content="",
        html_content="<p>HTML only body</p>",
    )
    assert html_only_msg.get_content_type() == "text/html"
    assert isinstance(html_only_msg.get_payload(), str)

    # 3. HTML-only with inline CID -> multipart/related containing text/html + inline image/png
    html_cid_msg = _build_smtp_message(
        from_header="Pawgangs <alerts@pawgangs.test>",
        to_email="user@pawgangs.test",
        subject="HTML CID",
        text_content="",
        html_content=f'<img src="cid:{PAW_BADGE_CID}">',
    )
    assert html_cid_msg.get_content_type() == "multipart/related"
    cid_parts = list(html_cid_msg.iter_parts())
    assert [p.get_content_type() for p in cid_parts] == ["text/html", "image/png"]
    assert cid_parts[1]["Content-ID"] == f"<{PAW_BADGE_CID}>"
    assert cid_parts[1].get_content_disposition() == "inline"
    assert cid_parts[1].get_payload(decode=True) == expected_bytes

    # 4. Plain-text + HTML with inline CID -> multipart/alternative -> [text/plain, multipart/related(text/html, image/png)]
    full_msg = _build_smtp_message(
        from_header="Pawgangs <alerts@pawgangs.test>",
        to_email="user@pawgangs.test",
        subject="Full MIME",
        text_content="Plain body",
        html_content=f'<img src="cid:{PAW_BADGE_CID}">',
    )
    assert full_msg.get_content_type() == "multipart/alternative"
    top_parts = list(full_msg.iter_parts())
    assert [p.get_content_type() for p in top_parts] == ["text/plain", "multipart/related"]
    rel_parts = list(top_parts[1].iter_parts())
    assert [p.get_content_type() for p in rel_parts] == ["text/html", "image/png"]
    assert rel_parts[1]["Content-ID"] == f"<{PAW_BADGE_CID}>"
    assert rel_parts[1].get_content_disposition() == "inline"

    # 5. Safe no-op when payload is a plain-text string (not multipart list)
    plain_msg = EmailMessage()
    plain_msg.set_content("Just text")
    assert isinstance(plain_msg.get_payload(), str)
    _attach_inline_paw_badge(plain_msg)
    assert plain_msg.get_content_type() == "text/plain"
    assert isinstance(plain_msg.get_payload(), str)


def test_all_templates_embed_official_cid_logo_and_preserve_plain_text() -> None:
    """All 4 templates reference cid:pawgangs-paw-badge without external URLs or old HTML paw fallback."""
    from app.modules.email.templates import (
        build_password_reset_email,
        build_password_reset_otp_email,
        build_scan_alert_email,
        build_verification_otp_email,
    )

    samples = [
        build_verification_otp_email(
            otp_code="123456",
            challenge_id="chal-1",
            verify_url="https://pawgangs.com/sign-in?mode=verify&challenge_id=chal-1",
        ),
        build_password_reset_otp_email(otp_code="654321"),
        build_password_reset_email(reset_url="https://pawgangs.com/sign-in?mode=reset#token=tok-1"),
        build_scan_alert_email(
            pet_name="Milo",
            scan_time="2026-12-08 17:30 UTC",
            coarse_location="Indiranagar, Bengaluru",
            dashboard_url="https://pawgangs.com/dashboard/scans",
        ),
    ]
    for _subj, text, html in samples:
        assert text.strip()
        assert '<img src="cid:pawgangs-paw-badge" width="40" height="40" alt="Pawgangs official logo"' in html
        assert "data:image/" not in html
        assert "width:14px;height:10px;background-color:#252E7A;" not in html
        assert "vertical-align:middle;" in html


@pytest.mark.asyncio
async def test_smtp_sets_date_message_id_and_rejects_partial_refusal(caplog: pytest.LogCaptureFixture) -> None:
    """_build_smtp_message sets Date and unique Message-ID; non-empty send_message refusal dict returns False."""
    from email.message import EmailMessage
    from typing import Self

    from app.modules.email.provider import SmtpEmailProvider, _build_smtp_message

    m1 = _build_smtp_message(
        from_header="Pawgangs <alerts@pawgangs.test>",
        to_email="u1@pawgangs.test",
        subject="Test 1",
        text_content="Body",
    )
    m2 = _build_smtp_message(
        from_header="Pawgangs <alerts@pawgangs.test>",
        to_email="u1@pawgangs.test",
        subject="Test 2",
        text_content="Body",
    )
    assert m1["Date"]
    assert m1["Message-ID"] and m1["Message-ID"].endswith("@pawgangs.test>")
    assert m1["Message-ID"] != m2["Message-ID"]

    class PartialRefusalSMTP:
        def __init__(self, *_a: object, **_k: object) -> None:
            pass

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def ehlo(self) -> tuple[int, bytes]:
            return (250, b"ok")

        def starttls(self) -> tuple[int, bytes]:
            return (220, b"tls")

        def login(self, _u: str, _p: str) -> tuple[int, bytes]:
            return (235, b"ok")

        def send_message(self, _msg: EmailMessage) -> dict[str, tuple[int, bytes]]:
            return {"u1@pawgangs.test": (550, b"5.1.1 User unknown")}

    provider = SmtpEmailProvider(
        host="smtp.gmail.com",
        port=587,
        from_email="alerts@pawgangs.test",
        from_name="Pawgangs",
        use_tls=True,
        username="alerts@pawgangs.test",
        password="secret",
    )
    with (
        patch("app.modules.email.provider.smtplib.SMTP", PartialRefusalSMTP),
        caplog.at_level("INFO", logger="app.modules.email.provider"),
    ):
        ok = await provider._send_mail("u1@pawgangs.test", "Subj", "Body")
    assert ok is False
    assert "Email accepted" not in caplog.text


def test_production_blocks_dev_sinks_and_requires_explicit_sendgrid_key() -> None:
    """In production, dev sinks and local/unauthenticated SMTP fail closed; authenticated Gmail SMTP and keyed SendGrid succeed."""
    from pydantic import SecretStr

    from app.modules.email.provider import SendGridEmailProvider, SmtpEmailProvider

    set_email_provider(None)
    try:
        for dev_provider in ("logging", "in_memory"):
            with (
                patch("app.core.config.settings.ENVIRONMENT", "production"),
                patch("app.core.config.settings.EMAIL_PROVIDER", dev_provider),
                pytest.raises(RuntimeError),
            ):
                set_email_provider(None)
                get_email_provider()

        # Production Gmail SMTP with valid auth + STARTTLS + port 587 + non-local sender succeeds
        # Staging also allows authenticated Gmail SMTP and rejects Mailpit/dev sinks
        with (
            patch("app.core.config.settings.ENVIRONMENT", "staging"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
            patch("app.core.config.settings.SMTP_HOST", "smtp.gmail.com"),
            patch("app.core.config.settings.SMTP_PORT", 587),
            patch("app.core.config.settings.SMTP_USE_TLS", True),
            patch("app.core.config.settings.SMTP_USERNAME", "pawgangs4@gmail.com"),
            patch("app.core.config.settings.SMTP_PASSWORD", SecretStr("app-password")),
            patch("app.core.config.settings.SMTP_FROM_EMAIL", "pawgangs4@gmail.com"),
        ):
            set_email_provider(None)
            gmail_staging = get_email_provider()
            assert isinstance(gmail_staging, SmtpEmailProvider)

        with (
            patch("app.core.config.settings.ENVIRONMENT", "staging"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "logging"),
            pytest.raises(RuntimeError, match="dev sinks are disabled"),
        ):
            set_email_provider(None)
            get_email_provider()

        with (
            patch("app.core.config.settings.ENVIRONMENT", "production"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
            patch("app.core.config.settings.SMTP_HOST", "smtp.gmail.com"),
            patch("app.core.config.settings.SMTP_PORT", 587),
            patch("app.core.config.settings.SMTP_USE_TLS", True),
            patch("app.core.config.settings.SMTP_USERNAME", "pawgangs4@gmail.com"),
            patch("app.core.config.settings.SMTP_PASSWORD", SecretStr("app-password")),
            patch("app.core.config.settings.SMTP_FROM_EMAIL", "pawgangs4@gmail.com"),
        ):
            gmail_prod = get_email_provider()
            assert isinstance(gmail_prod, SmtpEmailProvider)
            assert gmail_prod.host == "smtp.gmail.com"
            assert gmail_prod.port == 587
            assert gmail_prod.use_tls is True

        # Production Gmail SMTP rejects disabled STARTTLS, missing credentials, and localhost/Mailpit
        for bad_kwargs in (
            {"SMTP_HOST": "mailpit"},
            {"SMTP_HOST": "localhost"},
            {"SMTP_USE_TLS": False},
            {"SMTP_PASSWORD": None},
            {"SMTP_PORT": 465},
            {"SMTP_FROM_EMAIL": "noreply@pawgangs.local"},
        ):
            with (
                patch("app.core.config.settings.ENVIRONMENT", "production"),
                patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
                patch("app.core.config.settings.SMTP_HOST", bad_kwargs.get("SMTP_HOST", "smtp.gmail.com")),
                patch("app.core.config.settings.SMTP_PORT", bad_kwargs.get("SMTP_PORT", 587)),
                patch("app.core.config.settings.SMTP_USE_TLS", bad_kwargs.get("SMTP_USE_TLS", True)),
                patch("app.core.config.settings.SMTP_USERNAME", "pawgangs4@gmail.com"),
                patch("app.core.config.settings.SMTP_PASSWORD", bad_kwargs.get("SMTP_PASSWORD", SecretStr("app-password"))),
                patch("app.core.config.settings.SMTP_FROM_EMAIL", bad_kwargs.get("SMTP_FROM_EMAIL", "pawgangs4@gmail.com")),
                pytest.raises(RuntimeError, match="disabled in production"),
            ):
                set_email_provider(None)
                get_email_provider()

        # Staging also allows authenticated Gmail SMTP and rejects Mailpit/dev sinks
        with (
            patch("app.core.config.settings.ENVIRONMENT", "staging"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "smtp"),
            patch("app.core.config.settings.SMTP_HOST", "smtp.gmail.com"),
            patch("app.core.config.settings.SMTP_PORT", 587),
            patch("app.core.config.settings.SMTP_USE_TLS", True),
            patch("app.core.config.settings.SMTP_USERNAME", "pawgangs4@gmail.com"),
            patch("app.core.config.settings.SMTP_PASSWORD", SecretStr("app-password")),
            patch("app.core.config.settings.SMTP_FROM_EMAIL", "pawgangs4@gmail.com"),
        ):
            set_email_provider(None)
            gmail_staging = get_email_provider()
            assert isinstance(gmail_staging, SmtpEmailProvider)

        with (
            patch("app.core.config.settings.ENVIRONMENT", "staging"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "logging"),
            pytest.raises(RuntimeError, match="dev sinks are disabled"),
        ):
            set_email_provider(None)
            get_email_provider()

        with (
            patch("app.core.config.settings.ENVIRONMENT", "production"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "sendgrid"),
            patch("app.core.config.settings.SENDGRID_API_KEY", None),
            pytest.raises(RuntimeError, match="SENDGRID_API_KEY"),
        ):
            set_email_provider(None)
            get_email_provider()

        with (
            patch("app.core.config.settings.ENVIRONMENT", "production"),
            patch("app.core.config.settings.EMAIL_PROVIDER", "sendgrid"),
            patch("app.core.config.settings.SENDGRID_API_KEY", "SG.prod-key"),
        ):
            set_email_provider(None)
            p = get_email_provider()
            assert isinstance(p, SendGridEmailProvider)
    finally:
        set_email_provider(LoggingEmailProvider())
