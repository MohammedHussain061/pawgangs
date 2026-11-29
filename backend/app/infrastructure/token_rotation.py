"""Token rotation and reuse detection

This module provides PostgreSQL transaction logic for refresh token rotation and
consumed-token family revocation. It must be invoked from an async FastAPI
endpoint that has already extracted the current refresh token's hash and family ID.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession


async def rotate_refresh_token(
    db: AsyncSession,
    *,
    new_user_id: uuid.UUID | None = None,
    new_hash: str,
    old_hash: str,
    old_family_id: uuid.UUID | None = None,
) -> dict:
    """Rotate a refresh token atomically with deadlock-safe lock ordering.

    Transaction steps:
    1. Perform a non-locking lookup of the refresh-session owner ID and metadata.
    2. Acquire the user row using FOR SHARE (consistent global lock order: users -> refresh_sessions).
    3. Verify that the user exists and is active (revoking active sessions if not).
    4. Acquire the relevant refresh-session row using FOR UPDATE.
    5. Revalidate token hash, session state, expiry, and ownership after acquiring locks;
       if the session is already 'consumed', trigger handle_consumed_token_reuse().
    6. Atomically consume the old session and insert the replacement inheriting sid & family_id.
    """
    try:
        from datetime import UTC, datetime

        # Step 1: Non-locking lookup of the refresh-session owner ID and metadata
        peek_res = await db.execute(
            text(
                "SELECT id, user_id, token_family_id, sid "
                "FROM refresh_sessions "
                "WHERE token_hash = :old_hash"
            ),
            {"old_hash": old_hash},
        )
        peek_row = peek_res.first()

        if peek_row is None:
            await db.rollback()
            return {"error": "TOKEN_NOT_FOUND"}

        owner_user_id = peek_row.user_id

        # Step 2: Acquire users row FIRST using FOR SHARE to serialize cleanly
        # against account deactivation (users FOR UPDATE -> refresh_sessions)
        user_res = await db.execute(
            text("SELECT status FROM users WHERE id = :user_id FOR SHARE"),
            {"user_id": str(owner_user_id)},
        )
        user_row = user_res.first()

        # Step 3: Verify user exists and is active
        if user_row is None or user_row.status != "active":
            await db.execute(
                text(
                    "UPDATE refresh_sessions "
                    "SET consumer_state = 'revoked', revoked_at = NOW() "
                    "WHERE user_id = :user_id AND consumer_state = 'active'"
                ),
                {"user_id": str(owner_user_id)},
            )
            await db.commit()
            return {
                "error": "USER_INACTIVE",
                "user_id": str(owner_user_id),
                "sid": str(peek_row.sid),
            }

        # Step 4: Acquire the target refresh-session row SECOND using FOR UPDATE
        old_res = await db.execute(
            text(
                "SELECT id, user_id, token_hash, token_family_id, absolute_expires_at, expires_at, consumer_state, sid "
                "FROM refresh_sessions "
                "WHERE id = :session_id AND token_hash = :old_hash AND user_id = :user_id "
                "FOR UPDATE"
            ),
            {
                "session_id": str(peek_row.id),
                "old_hash": old_hash,
                "user_id": str(owner_user_id),
            },
        )
        old_row = old_res.first()

        # Session disappeared or mutated between non-locking peek and row lock
        if old_row is None:
            await db.rollback()
            return {"error": "TOKEN_NOT_FOUND"}

        # Step 5: Revalidate ownership, hash, state, and expiry after acquiring lock
        if old_row.user_id != owner_user_id or old_row.token_hash != old_hash:
            await db.rollback()
            return {"error": "TOKEN_NOT_FOUND"}

        # Concurrent race or replay: token is already consumed!
        if old_row.consumer_state == "consumed":
            await handle_consumed_token_reuse(
                db,
                consumed_token_family_id=old_row.token_family_id,
                user_id=old_row.user_id,
            )
            return {"error": "TOKEN_FAMILY_REVOKED"}

        if old_row.consumer_state != "active":
            await db.rollback()
            return {"error": f"TOKEN_{old_row.consumer_state.upper()}"}

        now = datetime.now(UTC)
        if old_row.expires_at < now or old_row.absolute_expires_at < now:
            await db.rollback()
            return {"error": "TOKEN_EXPIRED"}

        # Step 2: Atomically consume the old session
        consumed_res = await db.execute(
            text(
                "UPDATE refresh_sessions "
                "SET consumer_state = 'consumed', consumed_at = NOW() "
                "WHERE id = :old_id "
                "RETURNING id, user_id, token_family_id, absolute_expires_at, sid"
            ),
            {"old_id": old_row.id},
        )
        consumed = consumed_res.first()

        if consumed is None:
            await db.rollback()
            return {"error": "FAILED_TO_CONSUME_OLD_SESSION"}

        # Step 3: Insert replacement session inheriting stable sid and family_id
        new_id = uuid.uuid4()
        effective_user_id = new_user_id or old_row.user_id
        effective_family_id = old_family_id or old_row.token_family_id

        await db.execute(
            text(
                "INSERT INTO refresh_sessions "
                "(id, user_id, token_hash, token_family_id, sid, expires_at, "
                 "absolute_expires_at, consumer_state, created_at) "
                "VALUES "
                "(:new_id, :new_user_id, :new_hash, :family_id, :sid, "
                "LEAST(NOW() + INTERVAL '30 days', :abs_expires_at), "
                ":abs_expires_at, 'active', NOW())"
            ),
            {
                "new_id": str(new_id),
                "new_user_id": str(effective_user_id),
                "new_hash": new_hash,
                "family_id": str(effective_family_id),
                "sid": str(old_row.sid),
                "abs_expires_at": old_row.absolute_expires_at,
            },
        )

        # Step 4: Commit - family revocation happens on reuse detection
        await db.commit()

        return {
            "consumed_session_id": str(old_row.id),
            "new_session_id": str(new_id),
            "user_id": str(old_row.user_id),
            "family_id": str(old_row.token_family_id),
            "sid": str(old_row.sid),
        }

    except SQLAlchemyError:
        await db.rollback()
        raise


async def handle_consumed_token_reuse(
    db: AsyncSession,
    *,
    consumed_token_family_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict:
    """Revoke the entire token family when a consumed token is reused."""
    try:
        # Revoke all active sessions in the token family, including replacements
        result = await db.execute(
            text(
                "UPDATE refresh_sessions "
                "SET consumer_state = 'revoked', revoked_at = NOW() "
                "WHERE token_family_id = :family_id "
                "AND consumer_state = 'active'"
            ),
            {"family_id": str(consumed_token_family_id)},
        )

        await db.commit()

        return {
            "error": "TOKEN_FAMILY_REVOKED",
            "revoked_count": getattr(result, "rowcount", 0) or 0,
        }

    except SQLAlchemyError:
        await db.rollback()
        raise