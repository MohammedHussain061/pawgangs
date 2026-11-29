"""Session revocation primitives for PostgreSQL refresh_sessions and Redis access-token blocklisting.

Ordering and non-atomicity note:
PostgreSQL and Redis cannot participate in a single distributed ACID transaction.
Security-critical revocation helpers acquire DB locks first, update PostgreSQL state,
write Redis revocation markers with fail-closed error propagation (SessionRevocationError),
and let the caller commit PostgreSQL only after Redis markers succeed (rolling back DB
on Redis failure). If PostgreSQL commit fails after Redis writes succeed, the short-lived
Redis SID markers remain harmless because fresh logins always mint new session UUIDs.

Never delete individual `revoked:token:{sid}` keys to restore an account; legitimate new
logins generate new `sid` values while previously revoked access tokens stay blocked until
`ACCESS_TOKEN_REVOCATION_TTL_SECONDS` expires.
"""

import logging
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

ACCESS_TOKEN_TTL_SECONDS = 900
ACCESS_TOKEN_CLOCK_SKEW_SECONDS = 60
ACCESS_TOKEN_REVOCATION_TTL_SECONDS = (
    ACCESS_TOKEN_TTL_SECONDS + ACCESS_TOKEN_CLOCK_SKEW_SECONDS
)


class SessionRevocationError(RuntimeError):
    """Raised when security-critical Redis session revocation or lookup fails."""


def _resolve_redis(redis_conn: Any | None) -> Any:
    if redis_conn is not None:
        return redis_conn
    from app.infrastructure.redis import redis_client

    return redis_client


async def revoke_access_token_sid(
    sid: uuid.UUID | str,
    *,
    redis_conn: Any | None = None,
    ttl_seconds: int = ACCESS_TOKEN_REVOCATION_TTL_SECONDS,
    fail_closed: bool = True,
) -> None:
    """Blocklist a specific session's access tokens in Redis.

    Never clears existing blocklist keys. Uses access-token max TTL + clock skew by default.
    """
    client = _resolve_redis(redis_conn)
    try:
        await client.set(f"revoked:token:{sid}", "1", ex=ttl_seconds)
    except Exception as exc:
        if fail_closed:
            logger.error("Security-critical Redis revocation write failed for sid %s: %s", sid, exc)
            raise SessionRevocationError("Session revocation service unavailable") from exc
        logger.debug("Redis token blocklist write skipped: %s", exc)


async def is_session_revoked(
    *,
    user_id: uuid.UUID | str,
    sid: uuid.UUID | str,
    redis_conn: Any | None = None,
) -> tuple[bool, str | None]:
    """Check Redis revocation state for a session ID and user ID, failing closed on errors.

    Returns (True, "session_revoked" | "user_revoked") or (False, None).
    """
    client = _resolve_redis(redis_conn)
    try:
        if await client.get(f"revoked:token:{sid}"):
            return True, "session_revoked"
        if await client.get(f"revoked:user:{user_id}"):
            return True, "user_revoked"
        return False, None
    except Exception as exc:
        logger.error("Redis token revocation check failed, failing closed: %s", exc)
        raise SessionRevocationError("Authentication service temporarily unavailable") from exc


async def revoke_session_by_sid(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    sid: uuid.UUID,
    redis_conn: Any | None = None,
    fail_closed: bool = True,
) -> dict:
    """Revoke a refresh session by its session identifier (sid) and blocklist its access tokens."""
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

    await revoke_access_token_sid(
        sid,
        redis_conn=redis_conn,
        fail_closed=fail_closed,
    )

    return {
        "revoked_count": getattr(result, "rowcount", 0) or 0,
    }


async def revoke_all_user_sessions(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    redis_conn: Any | None = None,
    lookback_seconds: int = ACCESS_TOKEN_REVOCATION_TTL_SECONDS,
    exclude_sid: uuid.UUID | str | None = None,
    fail_closed: bool = True,
) -> dict:
    """Revoke active sessions for a user and blocklist active/recently-consumed SIDs.

    Follows the global lock order (users -> refresh_sessions) by locking the user row
    compatible with an existing FOR UPDATE lock before mutating refresh_sessions.
    When `exclude_sid` is provided (e.g. password change), that session is preserved
    while all other active and recently-consumed SIDs are revoked and blocklisted.
    Does not commit so callers can compose this inside an atomic transaction.
    """
    # Lock user row first (compatible with caller's FOR UPDATE or standalone)
    await db.execute(
        text("SELECT id FROM users WHERE id = :user_id FOR SHARE"),
        {"user_id": str(user_id)},
    )

    params: dict[str, Any] = {
        "user_id": str(user_id),
        "lookback": lookback_seconds,
    }
    exclude_clause = ""
    if exclude_sid is not None:
        exclude_clause = " AND sid != :exclude_sid"
        params["exclude_sid"] = str(exclude_sid)

    # 1. Revoke active refresh sessions and collect their SIDs
    revoked_res = await db.execute(
        text(
            "UPDATE refresh_sessions "
            "SET consumer_state = 'revoked', revoked_at = NOW() "
            f"WHERE user_id = :user_id AND consumer_state = 'active'{exclude_clause} "
            "RETURNING sid"
        ),
        params,
    )
    active_sids = {str(row[0]) for row in revoked_res.fetchall() if row[0]}

    # 2. Also collect SIDs from recently consumed refresh tokens whose 15-min access tokens
    # may still be within their validity + skew window
    recent_consumed_res = await db.execute(
        text(
            "SELECT DISTINCT sid FROM refresh_sessions "
            "WHERE user_id = :user_id "
            "AND consumer_state = 'consumed' "
            f"AND consumed_at >= NOW() - make_interval(secs => :lookback){exclude_clause}"
        ),
        params,
    )
    recent_sids = {str(row[0]) for row in recent_consumed_res.fetchall() if row[0]}

    all_sids = sorted(active_sids | recent_sids)
    for sid_val in all_sids:
        await revoke_access_token_sid(
            sid_val,
            redis_conn=redis_conn,
            ttl_seconds=ACCESS_TOKEN_REVOCATION_TTL_SECONDS,
            fail_closed=fail_closed,
        )

    return {
        "revoked_count": len(active_sids),
        "revoked_sids": all_sids,
    }
