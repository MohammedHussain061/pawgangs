"""Auth module services: registration, login, email verification, token management."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.logout import revoke_session_by_sid
from app.infrastructure.token_rotation import (
    rotate_refresh_token,
)
from app.modules.auth.models import ConsentRecord, RefreshSession, User
from app.modules.auth.security import (
    async_hash_password,
    async_verify_password,
    create_access_token,
    hash_password,
)
from app.modules.email.verification import (
    create_challenge as email_create_challenge,
)
from app.modules.email.verification import (
    verify_otp_and_activate,
)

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

    if not await async_verify_password(password, user.hashed_password):
        raise ValueError("Invalid credentials")

    # Check account status
    if user.status != "active":
        raise ValueError("Account not active. Please verify your email.")

    # Create new session family
    token_family_id = uuid.uuid4()
    sid = uuid.uuid4()

    # Create opaque 256-bit refresh token and store SHA-256 hash
    import hashlib
    refresh_token_plain = secrets.token_urlsafe(32)
    refresh_token_hash = hashlib.sha256(refresh_token_plain.encode()).hexdigest()

    now = datetime.now(UTC)
    expires_at = now + timedelta(days=30)
    absolute_expires_at = now + timedelta(days=90)

    refresh_session = RefreshSession(
        id=uuid.uuid4(),
        user_id=user.id,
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
    access_token = create_access_token(user_id=user.id, sid=sid)
    refresh_token = refresh_token_plain

    await db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": 900,
        "user_id": str(user.id),
        "email": user.email,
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
) -> dict:
    """Revoke the current session."""
    result = await revoke_session_by_sid(db, user_id=user_id, sid=sid)
    await db.commit()
    return result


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