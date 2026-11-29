
"""Service layer for owner phone verification challenges and recovery contact management."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import PhoneVerificationChallenge, User
from app.modules.auth.phone import (
    compute_phone_otp_hash,
    generate_phone_otp,
    normalize_e164,
    verify_phone_otp_hash,
)
from app.modules.auth.schemas import (
    PhoneChallengeResponse,
    PhoneVerifyResponse,
)
from app.modules.sms.provider import get_whatsapp_provider, mask_phone_number

logger = logging.getLogger(__name__)

RESEND_COOLDOWN_SECONDS = 60
CHALLENGE_EXPIRY_MINUTES = 10
MAX_VERIFICATION_ATTEMPTS = 5


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


async def request_phone_challenge(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    phone_input: str,
    is_whatsapp_enabled: bool,
) -> PhoneChallengeResponse:
    """Initiate a phone verification challenge for an authenticated owner."""
    if not is_whatsapp_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Furever requires a WhatsApp-enabled phone number so finders can instantly message you if your pet is found.",
        )

    try:
        normalized_phone = normalize_e164(phone_input)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(e),
        ) from e

    now = datetime.now(UTC)

    # Check existing active challenges for this user to enforce resend cooldown
    stmt = (
        select(PhoneVerificationChallenge)
        .where(
            PhoneVerificationChallenge.user_id == user_id,
            PhoneVerificationChallenge.consumer_state == "active",
        )
        .order_by(PhoneVerificationChallenge.created_at.desc())
    )
    res = await db.execute(stmt)
    active_challenges = res.scalars().all()

    for old_challenge in active_challenges:
        elapsed = (now - _as_utc(old_challenge.last_sent_at)).total_seconds()
        if elapsed < RESEND_COOLDOWN_SECONDS:
            cooldown_remaining = int(RESEND_COOLDOWN_SECONDS - elapsed)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {cooldown_remaining} seconds before requesting another verification code.",
            )
        # Revoke previous active challenge
        old_challenge.consumer_state = "revoked"
        old_challenge.revoked_at = now

    # Generate genuine 6-digit numeric OTP via CSPRNG
    challenge_id = uuid.uuid4()
    otp_code = generate_phone_otp()
    otp_hash = compute_phone_otp_hash(challenge_id, user_id, normalized_phone, otp_code)

    challenge = PhoneVerificationChallenge(
        id=challenge_id,
        user_id=user_id,
        phone_number=normalized_phone,
        is_whatsapp_enabled=is_whatsapp_enabled,
        otp_hash=otp_hash,
        attempts=0,
        max_attempts=MAX_VERIFICATION_ATTEMPTS,
        consumer_state="active",
        expires_at=now + timedelta(minutes=CHALLENGE_EXPIRY_MINUTES),
        last_sent_at=now,
    )
    db.add(challenge)
    await db.commit()

    # Dispatch via WhatsApp provider (no SMS fallback)
    whatsapp_provider = get_whatsapp_provider()
    sent = await whatsapp_provider.send_verification_otp(
        to_phone=normalized_phone,
        challenge_id=str(challenge_id),
        otp_code=otp_code,
    )
    if not sent:
        challenge.consumer_state = "revoked"
        challenge.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WhatsApp verification delivery is currently unavailable or unconfigured.",
        )

    masked_phone = mask_phone_number(normalized_phone)
    logger.info("Created phone verification challenge for user %s (%s)", user_id, masked_phone)

    return PhoneChallengeResponse(
        challenge_id=challenge_id,
        masked_phone=masked_phone,
        cooldown_seconds=RESEND_COOLDOWN_SECONDS,
        expires_in_seconds=CHALLENGE_EXPIRY_MINUTES * 60,
        message="Verification OTP sent successfully.",
    )


async def verify_phone_challenge(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    challenge_id: uuid.UUID,
    otp_code: str,
) -> PhoneVerifyResponse:
    """Verify an active phone verification challenge and update owner's primary recovery contact."""
    now = datetime.now(UTC)

    stmt = select(PhoneVerificationChallenge).where(
        PhoneVerificationChallenge.id == challenge_id,
        PhoneVerificationChallenge.user_id == user_id,
    )
    res = await db.execute(stmt)
    challenge = res.scalar_one_or_none()

    if not challenge or challenge.consumer_state != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification challenge.",
        )

    # Check expiry
    if now > _as_utc(challenge.expires_at):
        challenge.consumer_state = "expired"
        challenge.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification challenge has expired. Please request a new code.",
        )

    # Check attempt limit
    if challenge.attempts >= challenge.max_attempts:
        challenge.consumer_state = "revoked"
        challenge.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Maximum verification attempts exceeded. This challenge has been revoked.",
        )

    # Constant-time verification
    is_valid = verify_phone_otp_hash(
        challenge.id,
        user_id,
        challenge.phone_number,
        otp_code,
        challenge.otp_hash,
    )

    if not is_valid:
        challenge.attempts += 1
        if challenge.attempts >= challenge.max_attempts:
            challenge.consumer_state = "revoked"
            challenge.revoked_at = now
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Maximum verification attempts exceeded. This challenge has been revoked.",
            )
        await db.commit()
        remaining = challenge.max_attempts - challenge.attempts
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Incorrect verification code. {remaining} attempt(s) remaining.",
        )

    # Challenge is valid: mark consumed and bind verified phone to user account
    challenge.consumer_state = "consumed"
    challenge.consumed_at = now

    user_stmt = select(User).where(User.id == user_id)
    user_res = await db.execute(user_stmt)
    user = user_res.scalar_one()

    user.phone_number = challenge.phone_number
    user.phone_verified_at = now
    user.is_whatsapp_enabled = challenge.is_whatsapp_enabled
    # Invalidate previous disclosure acknowledgement and automated alert consents on contact update to require fresh consent
    user.public_disclosure_acknowledged_at = None
    user.sms_alerts_enabled = False
    user.sms_alerts_enabled_at = None
    user.whatsapp_alerts_enabled = False
    user.whatsapp_alerts_enabled_at = None
    await db.commit()
    await db.refresh(user)

    logger.info("Successfully verified phone number for user %s", user_id)

    return PhoneVerifyResponse(
        verified=True,
        phone_number=challenge.phone_number,
        is_whatsapp_enabled=user.is_whatsapp_enabled,
        message="Phone number successfully verified and set as primary recovery contact.",
    )


async def resend_phone_challenge(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    challenge_id: uuid.UUID,
) -> PhoneChallengeResponse:
    """Resend a phone verification code subject to cooldown."""
    now = datetime.now(UTC)

    stmt = select(PhoneVerificationChallenge).where(
        PhoneVerificationChallenge.id == challenge_id,
        PhoneVerificationChallenge.user_id == user_id,
    )
    res = await db.execute(stmt)
    challenge = res.scalar_one_or_none()

    if not challenge or challenge.consumer_state != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification challenge.",
        )

    elapsed = (now - _as_utc(challenge.last_sent_at)).total_seconds()
    if elapsed < RESEND_COOLDOWN_SECONDS:
        cooldown_remaining = int(RESEND_COOLDOWN_SECONDS - elapsed)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {cooldown_remaining} seconds before requesting a new code.",
        )

    # Invalidate current challenge and generate fresh OTP
    challenge.consumer_state = "revoked"
    challenge.revoked_at = now

    return await request_phone_challenge(
        db,
        user_id=user_id,
        phone_input=challenge.phone_number,
        is_whatsapp_enabled=challenge.is_whatsapp_enabled,
    )


async def acknowledge_public_disclosure(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> dict[str, str]:
    """Acknowledge or re-confirm that the owner's verified phone and WhatsApp contacts are publicly visible."""
    user_stmt = select(User).where(User.id == user_id)
    user_res = await db.execute(user_stmt)
    user = user_res.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    if not user.phone_verified_at or not user.phone_number:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You must have a verified phone number before acknowledging public recovery disclosure.",
        )

    user.public_disclosure_acknowledged_at = datetime.now(UTC)
    await db.commit()
    return {
        "status": "acknowledged",
        "message": "Public recovery contact disclosure acknowledged successfully.",
    }

