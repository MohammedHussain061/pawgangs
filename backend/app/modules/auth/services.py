"""Auth module services: registration, login, email verification, token management."""

import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import redis.asyncio as redis
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.logout import (
    SessionRevocationError,
    revoke_access_token_sid,
    revoke_all_user_sessions,
    revoke_session_by_sid,
)
from app.infrastructure.rate_limiter import check_rate_limit, hmac_identifier
from app.infrastructure.token_rotation import (
    rotate_refresh_token,
)
from app.modules.auth.models import (
    ConsentRecord,
    PasswordResetChallenge,
    RefreshSession,
    User,
)
from app.modules.auth.security import (
    async_hash_password,
    async_verify_password,
    create_access_token,
    hash_password,
)
from app.modules.email.provider import get_email_provider
from app.modules.email.verification import (
    create_challenge as email_create_challenge,
)
from app.modules.email.verification import (
    verify_otp_and_activate,
)

logger = logging.getLogger(__name__)

# Dummy hash for timing attack mitigation on login and registration
DUMMY_ARGON2_HASH = hash_password("furever-dummy-password-timing-defense")


async def register_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    is_adult_confirmed: bool,
    consent_version: str,
) -> dict:
    """Register a new pending user account."""
    # Normalize email (lowercase)
    normalized_email = email.lower().strip()

    # Check if user already exists (enumeration-resistant: always same response and timing)
    existing = await db.execute(
        select(User).where(User.email == normalized_email)
    )
    if existing.scalar_one_or_none():
        # Perform dummy Argon2id hash offloaded to worker thread to prevent timing enumeration
        _ = await async_hash_password(password)
        return {
            "email": normalized_email,
            "status": "pending",
            "message": "Registration successful. Please check your email to verify your account.",
        }

    # Hash password with Argon2id offloaded to worker thread
    hashed_pw = await async_hash_password(password)

    # Create pending user
    user = User(
        id=uuid.uuid4(),
        email=normalized_email,
        hashed_password=hashed_pw,
        status="pending",
        email_verified_at=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    db.add(user)
    await db.flush()  # Get the ID

    # Create email verification challenge
    await email_create_challenge(db, user_id=user.id, email=normalized_email)

    # Record consent (append-only)
    consent = ConsentRecord(
        id=uuid.uuid4(),
        user_id=user.id,
        purpose="terms_of_service",
        policy_version=consent_version,
        decision="granted",
        occurred_at=datetime.now(UTC),
        metadata={"is_adult_confirmed": is_adult_confirmed},
    )
    db.add(consent)

    await db.commit()

    return {
        "email": normalized_email,
        "status": "pending",
        "message": "Registration successful. Please check your email to verify your account.",
    }


async def login_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
) -> dict:
    """Authenticate user and issue tokens."""
    normalized_email = email.lower().strip()

    result = await db.execute(
        select(User).where(User.email == normalized_email)
    )
    user = result.scalar_one_or_none()

    if not user:
        # Enumeration-resistant: same timing and response for invalid email/password
        await async_verify_password(password, DUMMY_ARGON2_HASH)
        raise ValueError("Invalid credentials")

    if not user.hashed_password or not await async_verify_password(password, user.hashed_password):
        if not user.hashed_password:
            await async_verify_password(password, DUMMY_ARGON2_HASH)
        raise ValueError("Invalid credentials")

    # Check account status
    if user.status != "active":
        raise ValueError("Account not active. Please verify your email.")

    return await create_session_for_user(db, user)


async def create_session_for_user(
    db: AsyncSession,
    user: User,
) -> dict:
    """Create a new refresh session and tokens for a verified user.

    Acquires a FOR SHARE lock on the user row and verifies status == 'active'
    before inserting RefreshSession and committing, serializing session creation
    against concurrent account deactivation.
    """
    import hashlib

    user_stmt = (
        select(User)
        .where(User.id == user.id)
        .with_for_update(read=True)
    )
    locked_user = (await db.execute(user_stmt)).scalar_one_or_none()
    if not locked_user or locked_user.status != "active":
        await db.rollback()
        raise ValueError("Account is not active.")

    # Create new session family
    token_family_id = uuid.uuid4()
    sid = uuid.uuid4()

    # Create opaque 256-bit refresh token and store SHA-256 hash
    refresh_token_plain = secrets.token_urlsafe(32)
    refresh_token_hash = hashlib.sha256(refresh_token_plain.encode()).hexdigest()

    now = datetime.now(UTC)
    expires_at = now + timedelta(days=30)
    absolute_expires_at = now + timedelta(days=90)

    refresh_session = RefreshSession(
        id=uuid.uuid4(),
        user_id=locked_user.id,
        token_hash=refresh_token_hash,
        token_family_id=token_family_id,
        consumer_state="active",
        expires_at=expires_at,
        absolute_expires_at=absolute_expires_at,
        created_at=now,
        updated_at=now,
        sid=sid,
    )
    db.add(refresh_session)
    await db.flush()

    # Create tokens (15-minute access token and opaque rotating refresh token)
    access_token = create_access_token(user_id=locked_user.id, sid=sid)
    refresh_token = refresh_token_plain

    await db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": 900,
        "user_id": str(locked_user.id),
        "email": locked_user.email,
    }


async def refresh_access_token(
    db: AsyncSession,
    *,
    refresh_token: str,
) -> dict:
    """Rotate refresh token and issue new access token atomically."""
    import hashlib
    # Compute SHA-256 hash of presented refresh token
    refresh_token_hash = hashlib.sha256(refresh_token.encode()).hexdigest()

    # Rotate the token atomically (generate new 256-bit opaque token and store SHA-256 hash)
    new_token_plain = secrets.token_urlsafe(32)
    new_token_hash = hashlib.sha256(new_token_plain.encode()).hexdigest()

    rotation_result = await rotate_refresh_token(
        db,
        new_hash=new_token_hash,
        old_hash=refresh_token_hash,
    )

    if "error" in rotation_result:
        err = rotation_result["error"]
        if err == "TOKEN_FAMILY_REVOKED":
            raise ValueError("Token family revoked due to reuse")
        elif err == "TOKEN_EXPIRED":
            raise ValueError("Refresh token expired")
        elif err == "USER_INACTIVE":
            if rotation_result.get("sid"):
                await revoke_access_token_sid(
                    rotation_result["sid"],
                    fail_closed=True,
                )
            raise ValueError("Account is not active")
        else:
            raise ValueError("Invalid or expired refresh token")

    # Create new 15-minute access token
    new_access_token = create_access_token(
        user_id=uuid.UUID(str(rotation_result["user_id"])),
        sid=uuid.UUID(str(rotation_result["sid"])),
    )

    return {
        "access_token": new_access_token,
        "refresh_token": new_token_plain,
        "token_type": "bearer",
        "expires_in": 900,
    }


async def logout_user(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    sid: uuid.UUID,
    redis_conn: redis.Redis | None = None,
) -> dict:
    """Revoke the current session cleanly (fails closed if Redis revocation fails)."""
    try:
        result = await revoke_session_by_sid(
            db,
            user_id=user_id,
            sid=sid,
            redis_conn=redis_conn,
            fail_closed=True,
        )
        await db.commit()
        return result
    except SessionRevocationError:
        await db.rollback()
        raise


async def verify_email(
    db: AsyncSession,
    *,
    challenge_id: str,
    otp: str,
) -> dict:
    """Verify email OTP and activate user.

    Does not create a refresh session; explicit login is required post-activation.
    """
    result = await verify_otp_and_activate(db, challenge_id=challenge_id, otp_code=otp)

    if result.get("error"):
        return {"activated": False, "message": result["error"]}

    if result.get("activated"):
        return {
            "activated": True,
            "message": "Email verified and account activated. Please log in.",
            "user_id": result["user_id"],
        }

    return {"activated": False, "message": "Verification failed"}


async def resend_email_verification(
    db: AsyncSession,
    *,
    email: str,
) -> dict:
    """Resend email verification challenge (enumeration-resistant)."""
    # Always return success message to prevent enumeration
    normalized_email = email.lower().strip()

    result = await db.execute(
        select(User).where(User.email == normalized_email)
    )
    user = result.scalar_one_or_none()

    if user and user.status == "pending":
        from app.modules.email.verification import (
            create_challenge as email_create_challenge,
        )
        await email_create_challenge(db, user_id=user.id, email=normalized_email)
        await db.commit()

    return {"message": "If the email is registered and pending, a verification email will be sent."}


GENERIC_FORGOT_PASSWORD_MESSAGE = (
    "If an eligible account exists, password reset instructions will be sent to its registered email address."
)


async def request_password_reset(
    db: AsyncSession,
    redis_conn: redis.Redis,
    *,
    email: str,
    client_ip: str,
    base_url: str = "http://localhost:8000",
    reset_path: str = "/reset-password.html",
) -> dict:
    """Handle forgot-password request with rate limiting, enumeration resistance, and OAuth protection."""
    normalized_email = email.lower().strip()

    # 1. Enforce rate limiting via Redis (fail-closed if Redis unavailable)
    # Per-IP limit: 5 requests per 15 minutes
    # Per-account limit: 3 requests per 15 minutes
    ip_key = f"ratelimit:pw_reset_ip:{hmac_identifier(client_ip)}"
    account_key = f"ratelimit:pw_reset_email:{hmac_identifier(normalized_email)}"

    try:
        await check_rate_limit(redis_conn, key=ip_key, limit=5, window_seconds=900)
    except HTTPException as e:
        if e.status_code == 429:
            logger.warning(
                "pw_reset_rate_limit_exceeded",
                extra={"limit_type": "ip", "window_seconds": 900},
            )
        raise

    try:
        await check_rate_limit(redis_conn, key=account_key, limit=3, window_seconds=900)
    except HTTPException as e:
        if e.status_code == 429:
            logger.warning(
                "pw_reset_rate_limit_exceeded",
                extra={"limit_type": "account", "window_seconds": 900},
            )
        raise

    # 2. Case-insensitive lookup of user
    stmt = select(User).where(func.lower(User.email) == normalized_email)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    # 3. Timing-resistant check for non-existent, unverified, or OAuth-only accounts
    if not user:
        await async_verify_password("dummy-password", DUMMY_ARGON2_HASH)
        return {"message": GENERIC_FORGOT_PASSWORD_MESSAGE}

    # CRITICAL: Google OAuth-only account protection
    # Accounts with hashed_password IS NULL MUST NOT receive reset emails or be converted
    if user.hashed_password is None:
        logger.info(
            "Forgot password requested for OAuth-only account (no password set). Suppressing reset."
        )
        await async_verify_password("dummy-password", DUMMY_ARGON2_HASH)
        return {"message": GENERIC_FORGOT_PASSWORD_MESSAGE}

    # Only active users can reset password
    if user.status != "active":
        logger.info("Forgot password requested for non-active user status=%s", user.status)
        await async_verify_password("dummy-password", DUMMY_ARGON2_HASH)
        return {"message": GENERIC_FORGOT_PASSWORD_MESSAGE}

    # 4. Invalidate any existing active password reset challenges for this user
    await db.execute(
        update(PasswordResetChallenge)
        .where(
            PasswordResetChallenge.user_id == user.id,
            PasswordResetChallenge.consumer_state == "active",
        )
        .values(
            consumer_state="revoked",
            revoked_at=datetime.now(UTC),
        )
    )

    # 5. Generate cryptographically strong 32-byte urlsafe token and SHA-256 hash
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(UTC) + timedelta(minutes=15)

    challenge = PasswordResetChallenge(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=token_hash,
        consumer_state="active",
        expires_at=expires_at,
        created_at=datetime.now(UTC),
    )
    db.add(challenge)
    await db.commit()

    # 6. Dispatch password reset email with fragment-based token URL
    reset_url = f"{base_url.rstrip('/')}{reset_path}#token={raw_token}"
    email_provider = get_email_provider()
    delivered = await email_provider.send_password_reset_email(
        to_email=user.email,
        reset_token=raw_token,
        reset_url=reset_url,
    )
    if not delivered:
        logger.error("Password reset email delivery failed for user_id=%s", user.id)

    return {"message": GENERIC_FORGOT_PASSWORD_MESSAGE}


async def reset_password_with_token(
    db: AsyncSession,
    redis_conn: redis.Redis,
    *,
    token: str,
    new_password: str,
) -> dict:
    """Consume a password reset token atomically and update the user's password."""
    # 1. Compute SHA-256 hash of provided token
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    # 2. Acquire row-level lock on the challenge to guarantee atomic single-use
    stmt = (
        select(PasswordResetChallenge)
        .where(PasswordResetChallenge.token_hash == token_hash)
        .with_for_update()
    )
    result = await db.execute(stmt)
    challenge = result.scalar_one_or_none()

    if not challenge:
        raise ValueError("Invalid or expired password reset token")

    if challenge.consumer_state != "active":
        raise ValueError("Password reset token has already been used or revoked")

    now = datetime.now(UTC)
    if challenge.expires_at <= now:
        challenge.consumer_state = "expired"
        challenge.revoked_at = now
        await db.commit()
        raise ValueError("Password reset token has expired. Please request a new one.")

    # 3. Mark challenge as consumed
    challenge.consumer_state = "consumed"
    challenge.consumed_at = now

    # Invalidate any other active challenges for this user
    await db.execute(
        update(PasswordResetChallenge)
        .where(
            PasswordResetChallenge.user_id == challenge.user_id,
            PasswordResetChallenge.consumer_state == "active",
        )
        .values(
            consumer_state="revoked",
            revoked_at=now,
        )
    )

    # 4. Fetch and update the user account with new Argon2id password hash
    user_stmt = select(User).where(User.id == challenge.user_id).with_for_update()
    user_res = await db.execute(user_stmt)
    user = user_res.scalar_one_or_none()

    if not user or user.status != "active":
        await db.rollback()
        raise ValueError("Invalid or expired password reset token")

    user.hashed_password = await async_hash_password(new_password)
    user.updated_at = now

    # 5. Revoke all existing sessions and blocklist active/recently-consumed SIDs fail-closed
    try:
        await revoke_all_user_sessions(
            db,
            user_id=user.id,
            redis_conn=redis_conn,
            fail_closed=True,
        )
        await db.commit()
    except SessionRevocationError:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise

    return {
        "message": "Password has been reset successfully. Please log in with your new password."
    }
