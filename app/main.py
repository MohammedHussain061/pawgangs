import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import Response

from app.api.v1.router import router as api_v1_router
from app.core.logging import setup_logging
from app.infrastructure.db import engine, get_db
from app.infrastructure.redis import check_redis, redis_client

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    logger.info("Application starting up")
    yield
    # Shutdown
    logger.info("Application shutting down")
    await engine.dispose()
    await redis_client.close()


app = FastAPI(title="Furever API", lifespan=lifespan)

app.include_router(api_v1_router)


@app.middleware("http")
async def add_request_id(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.middleware("http")
async def add_auth_cache_control_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/auth"):
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
    return response



@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready", response_model=None)
async def ready(request: Request) -> JSONResponse | dict[str, str]:
    db_ok = False
    redis_ok = False

    # PostgreSQL check with timeout
    try:
        async for db in get_db():
            await asyncio.wait_for(db.execute(text("SELECT 1")), timeout=5.0)
            db_ok = True
    except (TimeoutError, SQLAlchemyError) as e:
        logger.debug("DB health check failed: %s", e)

    # Redis check with timeout
    try:
        redis_ok = await asyncio.wait_for(check_redis(), timeout=3.0)
    except (TimeoutError, redis.RedisError) as e:
        logger.debug("Redis health check failed: %s", e)

    if db_ok and redis_ok:
        return {"status": "ready"}

    return JSONResponse(
        status_code=503,
        content={
            "error": "SERVICE_UNAVAILABLE",
            "message": "Service dependencies not ready",
            "details": {"db": db_ok, "redis": redis_ok},
            "request_id": request.state.request_id,
        },
    )