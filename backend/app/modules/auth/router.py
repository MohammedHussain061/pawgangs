"""Auth router: registration, login, email verification, token management."""

import json
import logging
import urllib.parse
from typing import Any

import httpx
import jwt
import redis.asyncio as redis
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infrastructure.cloudflare import extract_client_ip
from app.infrastructure.db import get_db
from app.infrastructure.rate_limiter import (
    check_cooldown,
    check_rate_limit,
    hmac_identifier,
)
from app.infrastructure.redis import get_redis
from app.modules.auth.models import OAuthIdentity, User
from app.modules.auth.oauth import (
    OAuthAccountCollisionError,
    OAuthConsentRequiredError,
    authenticate_or_link_oauth_user,
    create_oauth_state,
    exchange_apple_code,
    exchange_google_code,
    get_apple_authorization_url,
    get_google_authorization_url,
    verify_and_consume_oauth_state,
    verify_apple_id_token,
    verify_google_id_token,
)

logger = logging.getLogger(__name__)
from app.infrastructure.logout import SessionRevocationError, revoke_all_user_sessions
from app.modules.auth.phone_service import (
    acknowledge_public_disclosure,
    request_phone_challenge,
    resend_phone_challenge,
    verify_phone_challenge,
)
from app.modules.auth.schemas import (
    AppleOAuthExchangeRequest,
    ChangePasswordRequest,
    ChangePasswordResponse,
    EmailChallengeRequest,
    EmailChallengeResponse,
    EmailVerificationRequest,
    EmailVerificationResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    GoogleCredentialRequest,
    GoogleOAuthExchangeRequest,
    LoginRequest,
    LogoutAllSessionsResponse,
    LogoutRequest,
    OAuthIdentityResponse,
    OAuthLinkRequest,
    OAuthLinkResponse,
    OAuthUnlinkResponse,
    PhoneChallengeRequest,
    PhoneChallengeResponse,
    PhoneResendRequest,
    PhoneVerifyRequest,
    PhoneVerifyResponse,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordOtpRequest,
    ResetPasswordRequest,
    ResetPasswordResponse,
    TokenResponse,
    UpdateAccountSettingsRequest,
    UserStatusResponse,
    VerifyPasswordResetOtpRequest,
    VerifyPasswordResetOtpResponse,
    WebLoginRequest,
)
from app.modules.auth.security import (
    TokenData,
    async_hash_password,
    async_verify_password,
    get_current_user,
    get_current_user_for_update,
)
from app.modules.auth.services import (
    create_session_for_user,
    login_user,
    logout_user,
    refresh_access_token,
    register_user,
    request_password_reset,
    request_password_reset_otp,
    resend_email_verification,
    reset_password_with_otp,
    reset_password_with_token,
    verify_email,
    verify_password_reset_otp,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new owner account",
)
async def register(
    http_request: Request,
    request: RegisterRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> RegisterResponse:
    """Register a new pending owner account.

    Requires email, password, adult confirmation, and consent version.
    Account remains pending until email is verified.
    Rate limit: 3 attempts per IP per hour.
    """
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:reg:ip:{hmac_identifier(client_ip)}",
        limit=3,
        window_seconds=3600,
    )

    result = await register_user(
        db,
        email=request.email,
        password=request.password,
        is_adult_confirmed=request.is_adult_confirmed,
        consent_version=request.consent_version,
    )

    return RegisterResponse(
        email=result["email"],
        status=result["status"],
        message=result["message"],
    )


@router.post(
    "/email/verification-challenges",
    response_model=EmailChallengeResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request email verification challenge",
)
async def request_email_verification(
    http_request: Request,
    request: EmailChallengeRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> EmailChallengeResponse:
    """Send an email verification challenge. Always returns success to prevent enumeration."""
    client_ip = extract_client_ip(http_request)
    # Rate limit: 3 attempts per IP per 15 minutes
    await check_rate_limit(
        redis_conn,
        key=f"rl:echal:ip:{hmac_identifier(client_ip)}",
        limit=3,
        window_seconds=900,
    )
    # Rate limit: 3 attempts per account per 15 minutes
    await check_rate_limit(
        redis_conn,
        key=f"rl:echal:acc:{hmac_identifier(request.email)}",
        limit=3,
        window_seconds=900,
    )
    # Resend cooldown: 60 seconds
    await check_cooldown(
        redis_conn,
        key=f"rl:echal:cd:{hmac_identifier(request.email)}",
        cooldown_seconds=60,
    )

    result = await resend_email_verification(db, email=request.email)
    return EmailChallengeResponse(message=result["message"])


@router.post(
    "/email/verify",
    response_model=EmailVerificationResponse,
    summary="Verify email OTP and activate account",
)
async def verify_email_endpoint(
    http_request: Request,
    request: EmailVerificationRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> EmailVerificationResponse:
    """Verify email OTP. On success, activates account.

    Rate limit: 10 attempts per IP per 15 minutes (fail-closed HTTP 503).
    """
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:everify:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=900,
    )

    result = await verify_email(
        db,
        challenge_id=request.challenge_id,
        otp=request.otp,
    )

    if result.get("activated"):
        return EmailVerificationResponse(
            activated=True,
            message=result["message"],
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.get("message", "Verification failed"),
        )


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login with email and password",
)
async def login(
    http_request: Request,
    request: LoginRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> TokenResponse:
    """Authenticate user and issue access + refresh tokens."""
    client_ip = extract_client_ip(http_request)
    # Rate limit: 5 attempts per IP per 15 minutes
    await check_rate_limit(
        redis_conn,
        key=f"rl:login:ip:{hmac_identifier(client_ip)}",
        limit=5,
        window_seconds=900,
    )
    # Rate limit: 10 attempts per account per 15 minutes
    await check_rate_limit(
        redis_conn,
        key=f"rl:login:acc:{hmac_identifier(request.email)}",
        limit=10,
        window_seconds=900,
    )

    try:
        result = await login_user(db, email=request.email, password=request.password)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        )

    return TokenResponse(
        access_token=result["access_token"],
        refresh_token=result["refresh_token"],
        token_type=result["token_type"],
        expires_in=result["expires_in"],
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate refresh token and issue new access token",
)
async def refresh(
    request: RefreshRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Rotate refresh token. Detects reuse and revokes token family if detected."""
    try:
        result = await refresh_access_token(db, refresh_token=request.refresh_token)
    except SessionRevocationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session revocation service temporarily unavailable",
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        )

    return TokenResponse(
        access_token=result["access_token"],
        refresh_token=result["refresh_token"],
        token_type=result["token_type"],
        expires_in=result["expires_in"],
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke current refresh session",
)
async def logout(
    request: LogoutRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> None:
    """Logout by revoking the current session. Other devices remain unaffected."""
    # Verify the sid belongs to the current user
    if request.sid != current_user.sid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Session ID mismatch",
        )

    try:
        await logout_user(
            db,
            user_id=current_user.user_id,
            sid=current_user.sid,
            redis_conn=redis_conn,
        )
    except SessionRevocationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session revocation service temporarily unavailable",
        )


@router.get(
    "/me",
    response_model=UserStatusResponse,
    summary="Get current user account status",
)
async def get_account_status(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserStatusResponse:
    """Return authenticated owner's account profile and contact verification state."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    result = await db.execute(
        select(User)
        .options(selectinload(User.oauth_identities))
        .where(User.id == current_user.user_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    linked = [ident.provider for ident in user.oauth_identities]

    return UserStatusResponse(
        user_id=user.id,
        email=user.email,
        status=user.status,
        email_verified_at=user.email_verified_at,
        phone_number=user.phone_number,
        phone_verified_at=user.phone_verified_at,
        is_whatsapp_enabled=user.is_whatsapp_enabled,
        sms_alerts_enabled=user.sms_alerts_enabled,
        sms_alerts_enabled_at=user.sms_alerts_enabled_at,
        whatsapp_alerts_enabled=user.whatsapp_alerts_enabled,
        whatsapp_alerts_enabled_at=user.whatsapp_alerts_enabled_at,
        public_disclosure_acknowledged_at=user.public_disclosure_acknowledged_at,
        is_adult_confirmed=True,  # Required for registration
        consent_version="current",  # Would need to query consent_records for latest
        created_at=user.created_at,
        has_password=user.hashed_password is not None,
        linked_providers=linked,
    )


@router.patch(
    "/me",
    response_model=UserStatusResponse,
    summary="Update owner account settings",
)
async def update_account_settings(
    request: UpdateAccountSettingsRequest,
    current_user: TokenData = Depends(get_current_user_for_update),
    db: AsyncSession = Depends(get_db),
) -> UserStatusResponse:
    """Update allowed profile settings for authenticated owner."""
    from datetime import UTC, datetime

    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    result = await db.execute(
        select(User)
        .options(selectinload(User.oauth_identities))
        .where(User.id == current_user.user_id)
        .with_for_update()
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    now = datetime.now(UTC)

    if request.is_whatsapp_enabled is not None:
        user.is_whatsapp_enabled = request.is_whatsapp_enabled
        if not user.is_whatsapp_enabled:
            user.whatsapp_alerts_enabled = False

    if request.sms_alerts_enabled is not None:
        if request.sms_alerts_enabled:
            if not user.phone_verified_at or not user.phone_number:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="A verified recovery phone number is required before enabling SMS alerts.",
                )
            user.sms_alerts_enabled = True
            user.sms_alerts_enabled_at = now
        else:
            user.sms_alerts_enabled = False

    if request.whatsapp_alerts_enabled is not None:
        if request.whatsapp_alerts_enabled:
            if not user.phone_verified_at or not user.phone_number:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="A verified recovery phone number is required before enabling WhatsApp alerts.",
                )
            if not user.is_whatsapp_enabled:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Recovery phone number must be confirmed as WhatsApp-capable before enabling WhatsApp alerts.",
                )
            user.whatsapp_alerts_enabled = True
            user.whatsapp_alerts_enabled_at = now
        else:
            user.whatsapp_alerts_enabled = False

    user.updated_at = now
    await db.commit()
    await db.refresh(user)

    linked = [ident.provider for ident in user.oauth_identities]
    return UserStatusResponse(
        user_id=user.id,
        email=user.email,
        status=user.status,
        email_verified_at=user.email_verified_at,
        phone_number=user.phone_number,
        phone_verified_at=user.phone_verified_at,
        is_whatsapp_enabled=user.is_whatsapp_enabled,
        sms_alerts_enabled=user.sms_alerts_enabled,
        sms_alerts_enabled_at=user.sms_alerts_enabled_at,
        whatsapp_alerts_enabled=user.whatsapp_alerts_enabled,
        whatsapp_alerts_enabled_at=user.whatsapp_alerts_enabled_at,
        public_disclosure_acknowledged_at=user.public_disclosure_acknowledged_at,
        is_adult_confirmed=True,
        consent_version="current",
        created_at=user.created_at,
        has_password=user.hashed_password is not None,
        linked_providers=linked,
    )


@router.post(
    "/web/login",
    summary="Login for web browsers using secure HttpOnly cookies",
)
async def web_login(
    http_request: Request,
    response: Response,
    request: WebLoginRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> dict[str, Any]:
    """Authenticate web browser user and issue HttpOnly session cookies.

    Tokens are stored in HttpOnly cookies, protecting them from XSS theft.
    'remember_me':
      - True: refresh cookie Max-Age = 30 days (persistent session).
      - False: session cookie (discarded on browser close).
    """
    from app.core.config import settings

    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:login:ip:{hmac_identifier(client_ip)}",
        limit=5,
        window_seconds=900,
    )
    await check_rate_limit(
        redis_conn,
        key=f"rl:login:acc:{hmac_identifier(request.email)}",
        limit=10,
        window_seconds=900,
    )

    try:
        result = await login_user(db, email=request.email, password=request.password)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        )

    is_prod = getattr(settings, "ENVIRONMENT", "development") == "production"

    # Set access token cookie (15 min lifespan)
    response.set_cookie(
        key="access_token",
        value=result["access_token"],
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=900,
        path="/",
    )

    # Set refresh token cookie
    refresh_max_age = (30 * 86400) if request.remember_me else None
    response.set_cookie(
        key="refresh_token",
        value=result["refresh_token"],
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=refresh_max_age,
        path="/api/v1/auth",
    )

    return {
        "status": "authenticated",
        "email": result["email"],
        "user": {
            "id": result["user_id"],
            "email": result["email"],
        },
        "message": "Login successful",
    }


@router.post(
    "/web/refresh",
    summary="Rotate refresh token stored in HttpOnly cookie",
)
async def web_refresh(
    http_request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Rotate refresh session using HttpOnly cookie."""
    from app.core.config import settings

    refresh_token = http_request.cookies.get("refresh_token")
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh session cookie",
        )

    try:
        result = await refresh_access_token(db, refresh_token=refresh_token)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
        )

    is_prod = getattr(settings, "ENVIRONMENT", "development") == "production"

    response.set_cookie(
        key="access_token",
        value=result["access_token"],
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=900,
        path="/",
    )
    response.set_cookie(
        key="refresh_token",
        value=result["refresh_token"],
        httponly=True,
        samesite="lax",
        secure=is_prod,
        path="/api/v1/auth",
    )

    return {"status": "refreshed"}


@router.post(
    "/web/logout",
    status_code=status.HTTP_200_OK,
    summary="Logout web browser and clear session cookies",
)
async def web_logout(
    http_request: Request,
    response: Response,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> dict[str, str]:
    """Revoke active session and delete browser cookies."""
    try:
        await logout_user(
            db,
            user_id=current_user.user_id,
            sid=current_user.sid,
            redis_conn=redis_conn,
        )
    except SessionRevocationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session revocation service temporarily unavailable",
        )

    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/api/v1/auth")

    return {"status": "logged_out"}


@router.post(
    "/sessions/logout-all",
    response_model=LogoutAllSessionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke all active sessions across all devices",
)
@router.post(
    "/web/logout-all",
    response_model=LogoutAllSessionsResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke all active sessions across all devices (web)",
)
async def logout_all_sessions(
    response: Response,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> LogoutAllSessionsResponse:
    """Revoke all refresh sessions and blocklist access tokens across all devices."""
    try:
        revoke_result = await revoke_all_user_sessions(
            db,
            user_id=current_user.user_id,
            redis_conn=redis_conn,
            fail_closed=True,
        )
        await db.commit()
    except SessionRevocationError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session revocation service temporarily unavailable",
        )

    revoked_count = revoke_result["revoked_count"]

    # Clear web cookies for the current browser session
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/api/v1/auth")

    return LogoutAllSessionsResponse(
        status="logged_out_all",
        revoked_count=revoked_count,
        message="All active sessions have been revoked. Please sign in again.",
    )


# -----------------------------------------------------------------------------
# Phone Verification & Recovery Contact Management
# -----------------------------------------------------------------------------


@router.post(
    "/phone/challenge",
    response_model=PhoneChallengeResponse,
    status_code=status.HTTP_200_OK,
    summary="Initiate owner phone verification challenge",
)
async def post_phone_challenge(
    request: PhoneChallengeRequest,
    http_request: Request,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> PhoneChallengeResponse:
    """Request a phone verification OTP for the authenticated owner.

    Enforces rate limits per IP and per account, with a 60s resend cooldown.
    """
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:phone_challenge:ip:{hmac_identifier(client_ip)}",
        limit=5,
        window_seconds=600,
    )
    await check_rate_limit(
        redis_conn,
        key=f"rl:phone_challenge:user:{hmac_identifier(str(current_user.user_id))}",
        limit=5,
        window_seconds=600,
    )

    return await request_phone_challenge(
        db,
        user_id=current_user.user_id,
        phone_input=request.phone_number,
        is_whatsapp_enabled=request.is_whatsapp_enabled,
    )


@router.post(
    "/phone/verify",
    response_model=PhoneVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify phone verification OTP",
)
async def post_phone_verify(
    request: PhoneVerifyRequest,
    http_request: Request,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> PhoneVerifyResponse:
    """Verify an active 6-digit phone OTP and associate the verified phone with the account.

    Protected against brute-force attacks via Redis rate limits and DB attempt lockouts (max 5).
    """
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:phone_verify:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=600,
    )

    return await verify_phone_challenge(
        db,
        user_id=current_user.user_id,
        challenge_id=request.challenge_id,
        otp_code=request.otp_code,
    )


@router.post(
    "/phone/resend",
    response_model=PhoneChallengeResponse,
    status_code=status.HTTP_200_OK,
    summary="Resend phone verification OTP",
)
async def post_phone_resend(
    request: PhoneResendRequest,
    http_request: Request,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> PhoneChallengeResponse:
    """Resend a fresh OTP for an active challenge, subject to a 60-second cooldown."""
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:phone_resend:ip:{hmac_identifier(client_ip)}",
        limit=5,
        window_seconds=600,
    )

    return await resend_phone_challenge(
        db,
        user_id=current_user.user_id,
        challenge_id=request.challenge_id,
    )


@router.post(
    "/phone/acknowledge-disclosure",
    status_code=status.HTTP_200_OK,
    summary="Acknowledge public recovery contact disclosure",
)
async def post_acknowledge_disclosure(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Explicitly acknowledge or renew public contact disclosure for finders."""
    return await acknowledge_public_disclosure(db, user_id=current_user.user_id)


# =====================================================================
# OAuth 2.0 / OpenID Connect Endpoints (Google & Apple)
# =====================================================================


def _set_auth_cookies(response: Response, session_data: dict[str, Any]) -> None:
    """Set HttpOnly authentication and refresh cookies for web sessions."""
    is_prod = getattr(settings, "ENVIRONMENT", "development") == "production"
    response.set_cookie(
        key="access_token",
        value=session_data["access_token"],
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=900,
        path="/",
    )
    response.set_cookie(
        key="refresh_token",
        value=session_data["refresh_token"],
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=30 * 86400,
        path="/api/v1/auth",
    )


def _get_safe_redirect(target_url: str | None, default: str = "/dashboard") -> str:
    """Resolve an application path against the configured frontend origin."""
    frontend_origin = settings.FRONTEND_BASE_URL.rstrip("/")
    frontend = urllib.parse.urlsplit(frontend_origin)

    def resolve(candidate: str) -> str | None:
        if "\\" in candidate or any(ord(char) < 32 for char in candidate):
            return None
        try:
            parsed = urllib.parse.urlsplit(candidate)
        except ValueError:
            return None

        if parsed.scheme or parsed.netloc:
            if (
                parsed.scheme.lower() != frontend.scheme.lower()
                or parsed.netloc.lower() != frontend.netloc.lower()
            ):
                return None
        elif not candidate.startswith("/") or candidate.startswith("//"):
            return None

        path = parsed.path or "/"
        if not path.startswith("/") or path.startswith("//"):
            return None
        return urllib.parse.urlunsplit(("", "", path, parsed.query, parsed.fragment))

    safe_path = resolve(target_url) if target_url else None
    if safe_path is None:
        safe_path = resolve(default) or "/dashboard"
    return f"{frontend_origin}{safe_path}"


def _get_error_redirect(
    error_type: str,
    *,
    extra_params: dict[str, str] | None = None,
) -> str:
    """Build an error URL on the configured frontend origin."""
    base = _get_safe_redirect("/sign-in")
    params = {"error": error_type}
    if extra_params:
        params.update(extra_params)
    return f"{base}?{urllib.parse.urlencode(params)}"


@router.get(
    "/google/start",
)
@router.get(
    "/oauth/google/authorize",
    summary="Initiate Google OAuth 2.0 OpenID Connect authorization",
)
async def oauth_google_authorize(
    http_request: Request,
    redirect_url: str | None = None,
    redis_conn: redis.Redis = Depends(get_redis),
) -> RedirectResponse:
    """Redirect user to Google OpenID Connect consent screen with PKCE and state."""
    if not settings.GOOGLE_OAUTH_ENABLED:
        return RedirectResponse(
            url=_get_error_redirect("google_not_configured"),
            status_code=status.HTTP_302_FOUND,
        )
    if not (settings.GOOGLE_CLIENT_ID or settings.GOOGLE_OAUTH_CLIENT_ID):
        return RedirectResponse(
            url=_get_error_redirect("google_not_configured"),
            status_code=status.HTTP_302_FOUND,
        )
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:oauth_auth:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=600,
    )

    try:
        state, nonce, code_challenge, _ = await create_oauth_state(
            redis_conn,
            provider="google",
            action="login",
            redirect_url=redirect_url,
        )
        assert code_challenge is not None
        auth_url = get_google_authorization_url(state, nonce, code_challenge)
    except ValueError as e:
        return RedirectResponse(
            url=_get_error_redirect(str(e)),
            status_code=status.HTTP_302_FOUND,
        )

    return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)


@router.get(
    "/google/callback",
)
@router.get(
    "/oauth/google/callback",
    summary="Google OAuth 2.0 callback endpoint",
)
async def oauth_google_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> Response:
    """Handle Google authorization code callback, verify token, issue session cookies."""
    if error:
        if state:
            try:
                await verify_and_consume_oauth_state(redis_conn, provider="google", state=state)
            except (HTTPException, redis.RedisError, ValueError) as exc:
                logger.warning("Ignoring invalid OAuth state on Google error callback: %s", exc)
        return RedirectResponse(
            url=_get_error_redirect(error),
            status_code=status.HTTP_302_FOUND,
        )

    if not code or not state:
        return RedirectResponse(
            url=_get_error_redirect("invalid_callback"),
            status_code=status.HTTP_302_FOUND,
        )

    try:
        state_data = await verify_and_consume_oauth_state(
            redis_conn, provider="google", state=state
        )
    except ValueError:
        return RedirectResponse(
            url=_get_error_redirect("state_expired"),
            status_code=status.HTTP_302_FOUND,
        )

    try:
        code_verifier = state_data.get("code_verifier")
        if not code_verifier:
            raise ValueError("PKCE code verifier missing from OAuth state")

        token_response = await exchange_google_code(code, code_verifier=code_verifier)
        id_token = token_response.get("id_token")
        if not id_token:
            raise ValueError("Google did not return an id_token")

        claims = verify_google_id_token(id_token, expected_nonce=state_data.get("nonce"))

        user, _ = await authenticate_or_link_oauth_user(
            db,
            provider="google",
            provider_subject=claims["sub"],
            email=claims.get("email"),
            email_verified=claims.get("email_verified", False),
            action="login",
        )

        session_result = await create_session_for_user(db, user)
        target = _get_safe_redirect(
            state_data.get("redirect_url"), settings.OAUTH_SUCCESS_REDIRECT_URL
        )

        resp = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
        _set_auth_cookies(resp, session_result)
        return resp

    except OAuthAccountCollisionError as e:
        return RedirectResponse(
            url=_get_error_redirect(
                "account_exists_link_required",
                extra_params={"email": e.email or ""},
            ),
            status_code=status.HTTP_302_FOUND,
        )
    except (ValueError, jwt.PyJWTError, httpx.HTTPError) as e:
        logger.warning("Google OAuth callback failed: %s", e)
        return RedirectResponse(
            url=_get_error_redirect(str(e)),
            status_code=status.HTTP_302_FOUND,
        )


@router.get(
    "/oauth/apple/authorize",
    summary="Initiate Sign in with Apple authorization",
)
async def oauth_apple_authorize(
    http_request: Request,
    redirect_url: str | None = None,
    redis_conn: redis.Redis = Depends(get_redis),
) -> RedirectResponse:
    """Redirect user to Apple Sign In consent screen with state and nonce."""
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:oauth_auth:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=600,
    )

    try:
        state, nonce, _, _ = await create_oauth_state(
            redis_conn,
            provider="apple",
            action="login",
            redirect_url=redirect_url,
        )
        auth_url = get_apple_authorization_url(state, nonce)
    except ValueError as e:
        return RedirectResponse(
            url=_get_error_redirect(str(e)),
            status_code=status.HTTP_302_FOUND,
        )

    return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)


@router.post(
    "/oauth/apple/callback",
    summary="Apple Sign In form_post callback endpoint",
)
async def oauth_apple_callback_post(
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> Response:
    """Handle Apple form_post submission containing code, state, and optional id_token."""
    form_data = await http_request.form()
    code = form_data.get("code")
    state = form_data.get("state")
    id_token = form_data.get("id_token")
    error = form_data.get("error")

    if error:
        if state:
            try:
                await verify_and_consume_oauth_state(
                    redis_conn, provider="apple", state=str(state)
                )
            except (HTTPException, redis.RedisError, ValueError) as exc:
                logger.warning("Ignoring invalid OAuth state on Apple POST error callback: %s", exc)
        return RedirectResponse(
            url=_get_error_redirect(str(error)),
            status_code=status.HTTP_302_FOUND,
        )

    if not code or not state:
        return RedirectResponse(
            url=_get_error_redirect("invalid_callback"),
            status_code=status.HTTP_302_FOUND,
        )

    try:
        state_data = await verify_and_consume_oauth_state(
            redis_conn, provider="apple", state=str(state)
        )
    except ValueError:
        return RedirectResponse(
            url=_get_error_redirect("state_expired"),
            status_code=status.HTTP_302_FOUND,
        )

    try:
        # If Apple didn't include id_token directly, exchange the code
        if not id_token:
            token_response = await exchange_apple_code(str(code))
            id_token = token_response.get("id_token")

        if not id_token:
            raise ValueError("Apple did not return an id_token")

        claims = verify_apple_id_token(str(id_token), expected_nonce=state_data.get("nonce"))

        # Apple only sends user object on first authorization
        user_form_val = form_data.get("user")
        email = claims.get("email")
        if not email and user_form_val:
            try:
                user_obj = json.loads(str(user_form_val))
                email = user_obj.get("email")
            except (json.JSONDecodeError, TypeError, KeyError):
                logger.debug("Failed to decode optional Apple user payload")

        user, _ = await authenticate_or_link_oauth_user(
            db,
            provider="apple",
            provider_subject=claims["sub"],
            email=email,
            email_verified=claims.get("email_verified", True),
            action="login",
        )

        session_result = await create_session_for_user(db, user)
        target = _get_safe_redirect(
            state_data.get("redirect_url"), settings.OAUTH_SUCCESS_REDIRECT_URL
        )

        resp = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
        _set_auth_cookies(resp, session_result)
        return resp

    except OAuthAccountCollisionError as e:
        return RedirectResponse(
            url=_get_error_redirect(
                "account_exists_link_required",
                extra_params={"email": e.email or ""},
            ),
            status_code=status.HTTP_302_FOUND,
        )
    except (ValueError, jwt.PyJWTError, httpx.HTTPError) as e:
        logger.warning("Apple OAuth callback failed: %s", e)
        return RedirectResponse(
            url=_get_error_redirect(str(e)),
            status_code=status.HTTP_302_FOUND,
        )


@router.get(
    "/oauth/apple/callback",
    summary="Apple Sign In GET fallback callback endpoint",
)
async def oauth_apple_callback_get(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> Response:
    """Fallback GET handler for Apple OAuth callback / cancellation."""
    if error:
        if state:
            try:
                await verify_and_consume_oauth_state(redis_conn, provider="apple", state=state)
            except (HTTPException, redis.RedisError, ValueError) as exc:
                logger.warning("Ignoring invalid OAuth state on Apple GET error callback: %s", exc)
        return RedirectResponse(
            url=_get_error_redirect(error),
            status_code=status.HTTP_302_FOUND,
        )
    return RedirectResponse(
        url=_get_error_redirect("invalid_callback"), status_code=status.HTTP_302_FOUND
    )


@router.post(
    "/oauth/google",
    response_model=TokenResponse,
    summary="Authenticate via Google OAuth authorization code (API client)",
)
async def api_oauth_google(
    request: GoogleOAuthExchangeRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> TokenResponse:
    """Exchange Google OAuth code for bearer tokens directly."""
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:oauth_api:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=600,
    )

    try:
        state_data = await verify_and_consume_oauth_state(
            redis_conn, provider="google", state=request.state
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    try:
        tokens = await exchange_google_code(request.code, code_verifier=request.code_verifier)
        id_token = tokens.get("id_token")
        if not id_token:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No id_token in response")

        claims = verify_google_id_token(id_token, expected_nonce=state_data.get("nonce"))
        user, _ = await authenticate_or_link_oauth_user(
            db,
            provider="google",
            provider_subject=claims["sub"],
            email=claims.get("email"),
            email_verified=claims.get("email_verified", False),
            action="login",
        )
        session_result = await create_session_for_user(db, user)
        return TokenResponse(
            access_token=session_result["access_token"],
            refresh_token=session_result["refresh_token"],
            token_type=session_result["token_type"],
            expires_in=session_result["expires_in"],
        )
    except OAuthAccountCollisionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Account collision: {e.message}",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post(
    "/oauth/google/credential",
    summary="Authenticate via Google Identity Services ID token and establish cookie session",
)
async def api_oauth_google_credential(
    request: GoogleCredentialRequest,
    http_request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> dict[str, Any]:
    """Verify a Google Identity Services ID token, enforce consent on signup, and issue HttpOnly cookies."""
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:oauth_api:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=600,
    )

    try:
        claims = verify_google_id_token(request.credential, expected_nonce=request.nonce)
        user, _ = await authenticate_or_link_oauth_user(
            db,
            provider="google",
            provider_subject=claims["sub"],
            email=claims.get("email"),
            email_verified=claims.get("email_verified", False),
            action="login",
            is_adult_confirmed=request.is_adult_confirmed,
            consent_version=request.consent_version,
            require_consent_for_new_user=True,
        )
        session_result = await create_session_for_user(db, user)
        _set_auth_cookies(response, session_result)
        return {
            "status": "authenticated",
            "expires_in": session_result["expires_in"],
        }
    except OAuthConsentRequiredError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=e.message,
        )
    except OAuthAccountCollisionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=e.message,
        )
    except (ValueError, jwt.PyJWTError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google authentication failed. Please try again.",
        )


@router.post(
    "/oauth/apple",
    response_model=TokenResponse,
    summary="Authenticate via Apple OAuth authorization code (API client)",
)
async def api_oauth_apple(
    request: AppleOAuthExchangeRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> TokenResponse:
    """Exchange Apple OAuth code for bearer tokens directly."""
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:oauth_api:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=600,
    )

    try:
        state_data = await verify_and_consume_oauth_state(
            redis_conn, provider="apple", state=request.state
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    try:
        id_token = request.id_token
        if not id_token:
            tokens = await exchange_apple_code(request.code)
            id_token = tokens.get("id_token")

        if not id_token:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No id_token in response")

        claims = verify_apple_id_token(id_token, expected_nonce=state_data.get("nonce"))
        email = claims.get("email")
        if not email and request.user:
            email = request.user.get("email")

        user, _ = await authenticate_or_link_oauth_user(
            db,
            provider="apple",
            provider_subject=claims["sub"],
            email=email,
            email_verified=claims.get("email_verified", True),
            action="login",
        )
        session_result = await create_session_for_user(db, user)
        return TokenResponse(
            access_token=session_result["access_token"],
            refresh_token=session_result["refresh_token"],
            token_type=session_result["token_type"],
            expires_in=session_result["expires_in"],
        )
    except OAuthAccountCollisionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Account collision: {e.message}",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post(
    "/oauth/{provider}/link",
    response_model=OAuthLinkResponse,
    summary="Link an OAuth identity to the currently authenticated account",
)
async def link_oauth_identity(
    provider: str,
    request: OAuthLinkRequest,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> OAuthLinkResponse:
    """Link a Google or Apple OAuth identity to an existing account with re-authentication."""
    if provider not in ("google", "apple"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported OAuth provider")

    # Re-authenticate existing user password
    user_stmt = select(User).where(User.id == current_user.user_id)
    user = (await db.execute(user_stmt)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    if user.hashed_password and not await async_verify_password(request.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect password for re-authentication")

    try:
        state_data = await verify_and_consume_oauth_state(
            redis_conn, provider=provider, state=request.state
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    try:
        if provider == "google":
            verifier = request.code_verifier or state_data.get("code_verifier")
            if not verifier:
                raise ValueError("PKCE code verifier is required")
            tokens = await exchange_google_code(request.code, code_verifier=verifier)
            id_token = tokens.get("id_token")
            if not id_token:
                raise ValueError("Failed to retrieve id_token from Google")
            claims = verify_google_id_token(id_token, expected_nonce=state_data.get("nonce"))
        else:
            tokens = await exchange_apple_code(request.code)
            id_token = tokens.get("id_token")
            if not id_token:
                raise ValueError("Failed to retrieve id_token from Apple")
            claims = verify_apple_id_token(id_token, expected_nonce=state_data.get("nonce"))

        _, action_taken = await authenticate_or_link_oauth_user(
            db,
            provider=provider,
            provider_subject=claims["sub"],
            email=claims.get("email"),
            email_verified=claims.get("email_verified", True),
            current_user_id=current_user.user_id,
            action="link",
        )
        return OAuthLinkResponse(
            provider=provider,
            status=action_taken,
            message=f"{provider.title()} account successfully linked.",
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get(
    "/oauth/identities",
    response_model=list[OAuthIdentityResponse],
    summary="List all linked OAuth identities for the authenticated account",
)
async def list_oauth_identities(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[OAuthIdentityResponse]:
    """Retrieve connected OAuth accounts (e.g. Google, Apple) for the current user."""
    stmt = select(OAuthIdentity).where(OAuthIdentity.user_id == current_user.user_id)
    result = await db.execute(stmt)
    identities = result.scalars().all()
    return [
        OAuthIdentityResponse(
            provider=ident.provider,
            email=ident.email,
            created_at=ident.created_at,
        )
        for ident in identities
    ]


@router.delete(
    "/oauth/{provider}",
    response_model=OAuthUnlinkResponse,
    summary="Unlink an OAuth identity from the authenticated account",
)
async def unlink_oauth_identity(
    provider: str,
    current_user: TokenData = Depends(get_current_user_for_update),
    db: AsyncSession = Depends(get_db),
) -> OAuthUnlinkResponse:
    """Safely unlink an OAuth provider without allowing lockout."""
    from sqlalchemy import delete, select
    from sqlalchemy.orm import selectinload

    provider_lower = provider.lower()
    if provider_lower not in ("google", "apple"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported OAuth provider",
        )

    stmt = (
        select(User)
        .options(selectinload(User.oauth_identities))
        .where(User.id == current_user.user_id)
        .with_for_update()
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    matching = [ident for ident in user.oauth_identities if ident.provider == provider_lower]
    if not matching:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No linked {provider.title()} identity found on this account",
        )

    has_password = user.hashed_password is not None
    other_oauth_count = len(user.oauth_identities) - len(matching)

    if not has_password and other_oauth_count == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot unlink your only authentication method. Please set up a password or link another provider before unlinking.",
        )

    await db.execute(
        delete(OAuthIdentity).where(
            OAuthIdentity.user_id == user.id,
            OAuthIdentity.provider == provider_lower,
        )
    )
    await db.commit()

    return OAuthUnlinkResponse(
        provider=provider_lower,
        status="unlinked",
        message=f"{provider.title()} account successfully unlinked.",
    )


@router.post(
    "/password/forgot",
    response_model=ForgotPasswordResponse,
    summary="Request a password reset email",
)
@router.post(
    "/password/reset-challenges",
    response_model=ForgotPasswordResponse,
    summary="Request a password reset email (alias)",
)
async def forgot_password(
    http_request: Request,
    request: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> ForgotPasswordResponse:
    """Request a password reset email. Always returns a generic response to prevent account enumeration."""
    client_ip = extract_client_ip(http_request)
    res = await request_password_reset(
        db,
        redis_conn,
        email=request.email,
        client_ip=client_ip,
        base_url=settings.FRONTEND_BASE_URL,
        reset_path="/sign-in?mode=reset",
    )
    return ForgotPasswordResponse(message=res["message"])


@router.post(
    "/password/reset",
    response_model=ResetPasswordResponse,
    summary="Reset password using a secure token",
)
async def reset_password(
    request: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> ResetPasswordResponse:
    """Consume a single-use password reset token and update user password."""
    try:
        res = await reset_password_with_token(
            db,
            redis_conn,
            token=request.token,
            new_password=request.new_password,
        )
        return ResetPasswordResponse(message=res["message"])
    except SessionRevocationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session revocation service temporarily unavailable",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/password/forgot-otp",
    response_model=ForgotPasswordResponse,
    summary="Request a 6-digit password reset OTP email",
)
async def forgot_password_otp(
    http_request: Request,
    request: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> ForgotPasswordResponse:
    """Send a 6-digit password reset OTP email. Always returns a generic response."""
    client_ip = extract_client_ip(http_request)
    res = await request_password_reset_otp(
        db,
        redis_conn,
        email=request.email,
        client_ip=client_ip,
    )
    return ForgotPasswordResponse(message=res["message"])


@router.post(
    "/password/verify-otp",
    response_model=VerifyPasswordResetOtpResponse,
    summary="Verify a 6-digit password reset OTP",
)
async def verify_password_otp(
    http_request: Request,
    request: VerifyPasswordResetOtpRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> VerifyPasswordResetOtpResponse:
    """Verify a password reset OTP before password change."""
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:pw_reset_otp_verify:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=900,
    )
    try:
        res = await verify_password_reset_otp(
            db,
            redis_conn,
            email=request.email,
            otp=request.otp,
        )
        return VerifyPasswordResetOtpResponse(valid=res["valid"], message=res["message"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/password/reset-otp",
    response_model=ResetPasswordResponse,
    summary="Reset password using a 6-digit email OTP",
)
async def reset_password_otp(
    http_request: Request,
    request: ResetPasswordOtpRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> ResetPasswordResponse:
    """Verify and consume a single-use password reset OTP and update user password."""
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:pw_reset_otp_confirm:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=900,
    )
    try:
        res = await reset_password_with_otp(
            db,
            redis_conn,
            email=request.email,
            otp=request.otp,
            new_password=request.new_password,
        )
        return ResetPasswordResponse(message=res["message"])
    except SessionRevocationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session revocation service temporarily unavailable",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/password/change",
    response_model=ChangePasswordResponse,
    summary="Change account password for authenticated owner",
)
async def change_password(
    http_request: Request,
    request: ChangePasswordRequest,
    current_user: TokenData = Depends(get_current_user_for_update),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> ChangePasswordResponse:
    """Change account password, verify current password, and revoke other active sessions."""
    from datetime import UTC, datetime

    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:pw_change:ip:{hmac_identifier(client_ip)}",
        limit=5,
        window_seconds=900,
    )
    await check_rate_limit(
        redis_conn,
        key=f"rl:pw_change:user:{hmac_identifier(str(current_user.user_id))}",
        limit=5,
        window_seconds=900,
    )

    stmt = select(User).where(User.id == current_user.user_id).with_for_update()
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.hashed_password is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account is secured via OAuth. Password management is handled by your identity provider.",
        )

    # Verify current password
    if not await async_verify_password(request.current_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect current password",
        )

    # Check new password != current password
    if await async_verify_password(request.new_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password cannot be the same as your current password",
        )

    # Update password with Argon2id hash
    now = datetime.now(UTC)
    user.hashed_password = await async_hash_password(request.new_password)
    user.updated_at = now

    # Revoke all other active & recently-consumed sessions fail-closed (preserve current_user.sid)
    try:
        await revoke_all_user_sessions(
            db,
            user_id=user.id,
            redis_conn=redis_conn,
            exclude_sid=current_user.sid,
            fail_closed=True,
        )
        await db.commit()
    except SessionRevocationError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session revocation service temporarily unavailable",
        )
    except Exception:
        await db.rollback()
        raise

    return ChangePasswordResponse(
        message="Password updated successfully. Other active sessions have been logged out."
    )



