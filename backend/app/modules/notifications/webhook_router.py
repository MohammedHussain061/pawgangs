"""Webhook router for incoming provider status callbacks (Twilio SMS & WhatsApp)."""

import base64
import hashlib
import hmac
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infrastructure.db import get_db
from app.modules.notifications.models import NotificationOutbox

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks/twilio", tags=["webhooks"])

# Monotonic delivery progression ranking
STATUS_HIERARCHY: dict[str, int] = {
    "pending": 0,
    "queued": 1,
    "accepted": 2,
    "sending": 3,
    "sent": 4,
    "delivered": 5,
    "read": 6,
}


def verify_twilio_signature(
    auth_token: str,
    target_url: str,
    form_params: dict[str, str],
    expected_signature: str | None,
) -> bool:
    """Validate Twilio X-Twilio-Signature header using HMAC-SHA1.

    Twilio signing algorithm:
    1. Take the full authoritative webhook URL.
    2. Sort form parameters alphabetically by key name.
    3. Concatenate URL + key1 + val1 + key2 + val2 ...
    4. Compute HMAC-SHA1 with Twilio Auth Token.
    5. Base64 encode the digest.
    """
    if not expected_signature or not auth_token:
        return False

    sorted_keys = sorted(form_params.keys())
    data = target_url + "".join(k + form_params[k] for k in sorted_keys)
    computed_mac = hmac.new(
        auth_token.encode("utf-8"),
        data.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    computed_signature = base64.b64encode(computed_mac).decode("utf-8")
    return hmac.compare_digest(computed_signature, expected_signature)


@router.post(
    "/message-status",
    summary="Twilio SMS & WhatsApp delivery status callback",
    status_code=status.HTTP_200_OK,
)
async def twilio_message_status_callback(
    request: Request,
    x_twilio_signature: str | None = Header(default=None, alias="X-Twilio-Signature"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str | bool]:
    """Process Twilio message status updates with signature verification and monotonic state tracking."""
    form_data = await request.form()
    form_params = {k: str(v) for k, v in form_data.items()}

    # Authoritative URL for signature validation
    callback_url = settings.TWILIO_STATUS_CALLBACK_URL or str(request.url)

    # Validate signature if auth token is configured
    if settings.TWILIO_AUTH_TOKEN:
        if not verify_twilio_signature(
            auth_token=settings.TWILIO_AUTH_TOKEN,
            target_url=callback_url,
            form_params=form_params,
            expected_signature=x_twilio_signature,
        ):
            logger.warning("Rejected Twilio webhook with invalid signature")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid Twilio signature",
            )
    elif settings.ENVIRONMENT == "production":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Twilio auth token not configured",
        )

    message_sid = form_params.get("MessageSid") or form_params.get("SmsSid")
    message_status = (form_params.get("MessageStatus") or form_params.get("SmsStatus") or "").lower()
    error_code = form_params.get("ErrorCode")
    error_message = form_params.get("ErrorMessage")

    if not message_sid:
        logger.warning("Received Twilio callback missing MessageSid")
        return {"received": True, "updated": False}

    # Query outbox row by provider_message_id
    stmt = (
        select(NotificationOutbox)
        .where(NotificationOutbox.provider_message_id == message_sid)
        .limit(1)
    )
    result = await db.execute(stmt)
    outbox = result.scalar_one_or_none()

    if not outbox:
        logger.info("Twilio callback for unknown MessageSid: %s (status=%s)", message_sid, message_status)
        return {"received": True, "updated": False}

    # Handle monotonic status progression
    now = datetime.now(UTC)
    current_status = outbox.status or "pending"

    if message_status in ("failed", "undelivered"):
        # Terminal failure: only record if not already delivered or read
        if current_status not in ("delivered", "read"):
            outbox.status = message_status
            err_detail = f"Twilio Error {error_code}: {error_message}" if error_code else (error_message or f"Twilio marked {message_status}")
            outbox.last_error = err_detail[:500]
            await db.commit()
            logger.info("Updated outbox %s to failed status %s (%s)", outbox.id, message_status, err_detail)
            return {"received": True, "updated": True}
    elif message_status in STATUS_HIERARCHY:
        new_rank = STATUS_HIERARCHY[message_status]
        curr_rank = STATUS_HIERARCHY.get(current_status, 0)
        # Advance status only monotonically
        if new_rank > curr_rank:
            outbox.status = message_status
            if message_status in ("delivered", "read") and not outbox.delivered_at:
                outbox.delivered_at = now
            await db.commit()
            logger.info("Monotonically advanced outbox %s from %s to %s", outbox.id, current_status, message_status)
            return {"received": True, "updated": True}
        else:
            logger.debug(
                "Suppressed non-monotonic transition for outbox %s (curr=%s, new=%s)",
                outbox.id,
                current_status,
                message_status,
            )

    return {"received": True, "updated": False}
