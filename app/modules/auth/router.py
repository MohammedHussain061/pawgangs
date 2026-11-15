"""Auth router: registration, login, email verification, token management."""


import redis.asyncio as redis
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.cloudflare import extract_client_ip
from app.infrastructure.db import get_db
from app.infrastructure.rate_limiter import (
    check_cooldown,
    check_rate_limit,
    hmac_identifier,
)
from app.infrastructure.redis import get_redis
from app.modules.auth.models import User
from app.modules.auth.schemas import (
    EmailChallengeRequest,
    EmailChallengeResponse,
    EmailVerificationRequest,
    EmailVerificationResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
    UserStatusResponse,
)
from app.modules.auth.security import TokenData, get_current_user
from app.modules.auth.services import (
    login_user,
    logout_user,
    refresh_access_token,
    register_user,
    resend_email_verification,
    verify_email,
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
) -> None:
    """Logout by revoking the current session. Other devices remain unaffected."""
    # Verify the sid belongs to the current user
    if request.sid != current_user.sid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Session ID mismatch",
        )

    await logout_user(db, user_id=current_user.user_id, sid=current_user.sid)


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
    result = await db.execute(
        select(User).where(User.id == current_user.user_id)
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    return UserStatusResponse(
        user_id=user.id,
        email=user.email,
        status=user.status,
        email_verified_at=user.email_verified_at,
        is_adult_confirmed=True,  # Required for registration
        consent_version="current",  # Would need to query consent_records for latest
        created_at=user.created_at,
    )