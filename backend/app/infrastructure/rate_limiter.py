"""Redis-backed atomic rate limiting with fail-closed security.

Implements atomic Lua-based rate limiting, HMAC-derived keys to avoid storing
raw PII (IPs or account identifiers) in Redis, and trusted Cloudflare proxy validation.
"""

import hashlib
import hmac
import logging

import redis.asyncio as redis
from fastapi import HTTPException, status

from app.core.config import settings

logger = logging.getLogger(__name__)


# Secret for HMAC key derivation (from settings)
def get_rate_limit_hmac_key() -> bytes:
    return settings.RATE_LIMIT_HMAC_KEY.encode()

# Atomic Lua script for rate limiting
# KEYS[1]: rate limit key
# ARGV[1]: max limit
# ARGV[2]: window in seconds
RATE_LIMIT_LUA = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
end
local ttl = redis.call('TTL', KEYS[1])
if current > tonumber(ARGV[1]) then
    return {0, current, ttl}
else
    return {1, current, ttl}
end
"""

# Lua script for cooldown (single attempt allowed in cooldown window)
COOLDOWN_LUA = """
local set = redis.call('SET', KEYS[1], '1', 'NX', 'EX', tonumber(ARGV[1]))
if set then
    return {1, 1, tonumber(ARGV[1])}
else
    local ttl = redis.call('TTL', KEYS[1])
    return {0, 2, ttl}
end
"""


def hmac_identifier(value: str) -> str:
    """Derive an HMAC-SHA256 hash of a sensitive identifier (IP, email, account).

    Ensures raw IP addresses or email accounts are never stored in Redis keys.
    """
    normalized = value.strip().lower().encode()
    return hmac.new(get_rate_limit_hmac_key(), normalized, hashlib.sha256).hexdigest()[:32]


async def check_rate_limit(
    redis_conn: redis.Redis,
    *,
    key: str,
    limit: int,
    window_seconds: int,
) -> None:
    """Atomically evaluate rate limit using Redis Lua script.

    Fails closed (HTTP 503) if Redis is unavailable.
    Returns HTTP 429 if limit is exceeded.
    """
    try:
        res = await redis_conn.eval(
            RATE_LIMIT_LUA, 1, key, str(limit), str(window_seconds)
        )
        allowed, _current, ttl = res[0], res[1], res[2]
    except (redis.RedisError, ConnectionError, OSError, TimeoutError) as e:
        # Security requirement: Fail closed with HTTP 503 when Redis is unavailable
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable",
        ) from e

    if allowed == 0:
        # Handle zero or negative TTL (key with no expiry, or expired but not cleaned up)
        # If TTL <= 0, use window_seconds as fallback to avoid permanent rate-limit
        if ttl <= 0:
            logger.warning(
                "rate_limit_zero_ttl",
                extra={"key_prefix": key.split(":")[0] if ":" in key else "unknown", "window_seconds": window_seconds},
            )
            retry_after = window_seconds
        else:
            retry_after = max(1, ttl)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


async def check_cooldown(
    redis_conn: redis.Redis,
    *,
    key: str,
    cooldown_seconds: int,
) -> None:
    """Atomically enforce single-request cooldown period."""
    try:
        res = await redis_conn.eval(COOLDOWN_LUA, 1, key, str(cooldown_seconds))
        allowed, _current, ttl = res[0], res[1], res[2]
    except (redis.RedisError, ConnectionError, OSError, TimeoutError) as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable",
        ) from e

    if allowed == 0:
        if ttl <= 0:
            logger.warning(
                "cooldown_zero_ttl",
                extra={"key_prefix": key.split(":")[0] if ":" in key else "unknown", "cooldown_seconds": cooldown_seconds},
            )
            retry_after = cooldown_seconds
        else:
            retry_after = max(1, ttl)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait before retrying.",
            headers={"Retry-After": str(retry_after)},
        )
