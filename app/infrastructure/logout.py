"""Session logout - revoke refresh session by sid

Handles logout by revoking the refresh session matching the provided sid for
the authenticated user. Other devices (different sid values) are unaffected.

Usage in logout endpoint:
1. Authenticate user (extract user_id from JWT)
2. Call revoke_session_by_sid(db, user_id, sid)
3. Remove sid from JWT (or mark as invalid)
4. Return 204 No Content
"""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def revoke_session_by_sid(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    sid: uuid.UUID,
) -> dict:
    """Revoke a refresh session by its session identifier (sid).

    Only revokes sessions belonging to the authenticated user_id.
    Does NOT affect other devices with different sid values.
    Does NOT delete session records (append-only).

    Returns:
        dict with revoked_count indicating how many sessions were revoked.
    """
    result = await db.execute(
        text(
            "UPDATE refresh_sessions "
            "SET consumer_state = 'revoked', revoked_at = NOW() "
            "WHERE sid = :sid "
            "AND user_id = :user_id "
            "AND consumer_state = 'active'"
        ),
        {"sid": str(sid), "user_id": str(user_id)},
    )

    return {
        "revoked_count": getattr(result, "rowcount", 0) or 0,
    }