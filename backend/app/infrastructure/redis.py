import redis.asyncio as redis

from app.core.config import settings

redis_client = redis.from_url(
    settings.REDIS_URL,
    decode_responses=True,
    socket_timeout=5.0,
    socket_connect_timeout=5.0,
    health_check_interval=30,
    retry_on_timeout=True,
)

async def get_redis() -> redis.Redis:
    return redis_client

async def check_redis() -> bool:
    try:
        await redis_client.ping()
        return True
    except redis.RedisError:
        return False