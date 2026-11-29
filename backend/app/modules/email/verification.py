"""Email verification challenge lifecycle

Handles the complete OTP verification challenge flow with proper database
locking and atomic operations.

Key design decisions:
- Single UUID PK as challenge_id
- user_id NOT NULL for owner challenges (binds challenge to exact pending user)
- 6-digit numeric OTP generated via CSPRNG (secrets.randbelow)
- OTP digest (HMAC-SHA256 bound to challenge_id and user_id) stored in database, never plaintext OTP
- Plaintext OTP delivered only via EmailProvider interface and never logged
- SELECT ... FOR UPDATE locks challenge first, then increments attempts atomically
- Challenge consumption and user activation are one transaction
- Older challenges invalidated transactionally on new challenge creation
- Constant-time HMAC digest comparison
- Fail-closed: max 5 attempts before challenge is permanently revoked
"""

import base64
import hashlib
import hmac
import secrets
import uuid

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.email.provider import get_email_provider

CHALLENGE_MAX_ATTEMPTS = 5


def generate_numeric_otp() -> str:
    """Generate a genuine 6-digit numeric OTP code using a CSPRNG."""
    return f"{secrets.randbelow(1_000_000):06d}"


def compute_otp_hash(challenge_id: uuid.UUID | str, user_id: uuid.UUID | str, otp_code: str) -> str:
    """Compute HMAC-SHA256 digest binding challenge ID, user ID, and OTP code.

    Only this keyed digest is stored in the database.
    """
    key = settings.OTP_HMAC_KEY.encode()
    message = f"{challenge_id}:{user_id}:{otp_code}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def generate_challenge_hmac(email: str, purpose: str = "email_verification") -> str:
    """Generate a constant-time-verifiable HMAC for the challenge destination email.

    Used to correlate email verification challenges without storing plaintext email addresses.
    """
    key = settings.OTP_HMAC_KEY.encode()
    salt = secrets.token_bytes(16)
    data = salt + email.strip().lower().encode() + purpose.encode()
    mac = hmac.new(key, data, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(salt + mac).decode()


async def create_challenge(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    email: str,
) -> dict:
    """Create a new email verification challenge for a pending user.

    Transaction steps (one atomic transaction):
    1. Revoke any existing active challenges for this user.
    2. Generate CSPRNG 6-digit numeric OTP.
    3. Compute keyed HMAC digest of (challenge_id, user_id, otp).
    4. Insert challenge row with 10-minute expiry and 0 attempts.
    5. Deliver 6-digit OTP code through the email provider.
    6. Return challenge_id and destination_hmac (never plaintext OTP).
    """
    try:
        # Revoke older active challenges transactionally
        await db.execute(
            text(
                "UPDATE email_verification_challenges "
                "SET consumer_state = 'revoked', revoked_at = NOW() "
                "WHERE user_id = :user_id "
                "AND consumer_state = 'active'"
            ),
            {"user_id": str(user_id)},
        )

        challenge_id = uuid.uuid4()
        destination_hmac = generate_challenge_hmac(email)
        otp_code = generate_numeric_otp()
        otp_hash = compute_otp_hash(challenge_id, user_id, otp_code)

        await db.execute(
            text(
                "INSERT INTO email_verification_challenges "
                "(id, user_id, destination_hmac, otp_hash, attempts, consumer_state, expires_at) "
                "VALUES "
                "(:challenge_id, :user_id, :dest_hmac, :otp_hash, 0, 'active', NOW() + INTERVAL '10 minutes')"
            ),
            {
                "challenge_id": str(challenge_id),
                "user_id": str(user_id),
                "dest_hmac": destination_hmac,
                "otp_hash": otp_hash,
            },
        )

        await db.flush()

        # Deliver the 6-digit code via email provider (never logged)
        provider = get_email_provider()
        delivered = await provider.send_verification_email(
            to_email=email,
            challenge_id=str(challenge_id),
            otp_code=otp_code,
        )
        if not delivered:
            import logging

            logging.getLogger(__name__).error(
                "Verification email delivery failed for challenge_id=%s",
                challenge_id,
            )

        return {
            "challenge_id": str(challenge_id),
            "destination_hmac": destination_hmac,
        }

    except SQLAlchemyError:
        await db.rollback()
        raise


async def verify_otp_and_activate(
    db: AsyncSession,
    *,
    challenge_id: str,
    otp_code: str,
) -> dict:
    """Verify OTP and activate the associated pending user.

    Transaction flow (one atomic transaction):
    1. Lock the challenge row with SELECT FOR UPDATE.
    2. Compute keyed HMAC of submitted OTP against challenge_id and user_id.
    3. Verify HMAC in constant time against stored otp_hash.
    4. Increment attempts atomically.
    5. If attempts reach max (5), mark challenge as revoked and fail.
    6. If OTP matches, consume the challenge and activate the user.
    """
    try:
        # Step 1: Lock the challenge row first with FOR UPDATE
        result = await db.execute(
            text(
                "SELECT id, user_id, destination_hmac, otp_hash, attempts, consumer_state, expires_at "
                "FROM email_verification_challenges "
                "WHERE id = :challenge_id "
                "AND consumer_state = 'active' "
                "AND expires_at > NOW() "
                "FOR UPDATE"
            ),
            {"challenge_id": challenge_id},
        )
        challenged_row = result.first()

        if challenged_row is None:
            return {
                "error": "CHALLENGE_NOT_FOUND_OR_EXPIRED",
                "activated": False,
            }

        # Step 2: Compute expected HMAC and verify in constant time
        expected_hash = compute_otp_hash(
            challenged_row.id,
            challenged_row.user_id,
            otp_code.strip(),
        )
        stored_hash = challenged_row.otp_hash or ""
        hmac_valid = hmac.compare_digest(stored_hash, expected_hash)

        if not hmac_valid:
            new_attempts = challenged_row.attempts + 1
            if new_attempts >= CHALLENGE_MAX_ATTEMPTS:
                await db.execute(
                    text(
                        "UPDATE email_verification_challenges "
                        "SET attempts = :attempts, consumer_state = 'revoked', revoked_at = NOW() "
                        "WHERE id = :challenge_id"
                    ),
                    {"challenge_id": challenge_id, "attempts": new_attempts},
                )
            else:
                await db.execute(
                    text(
                        "UPDATE email_verification_challenges "
                        "SET attempts = :attempts "
                        "WHERE id = :challenge_id"
                    ),
                    {"challenge_id": challenge_id, "attempts": new_attempts},
                )
            await db.commit()
            return {
                "error": "INVALID_OTP",
                "activated": False,
                "attempts": new_attempts,
            }

        # Step 3: OTP matches - consume challenge and activate user
        await db.execute(
            text(
                "UPDATE email_verification_challenges "
                "SET consumer_state = 'consumed', consumed_at = NOW() "
                "WHERE id = :challenge_id"
            ),
            {"challenge_id": challenge_id},
        )

        # Activate the exact associated pending user
        await db.execute(
            text(
                "UPDATE users "
                "SET status = 'active', email_verified_at = NOW() "
                "WHERE id = :user_id"
            ),
            {"user_id": str(challenged_row.user_id)},
        )

        await db.commit()

        return {
            "error": None,
            "activated": True,
            "user_id": str(challenged_row.user_id),
        }

    except SQLAlchemyError:
        await db.rollback()
        raise


def verify_hmac_constant_time(a: bytes, b: bytes) -> bool:
    """Constant-time comparison of two byte sequences."""
    return hmac.compare_digest(a, b)
