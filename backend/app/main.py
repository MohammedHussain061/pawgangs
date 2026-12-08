import asyncio
import logging
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import redis.asyncio as redis
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response

from app.api.v1.router import router as api_v1_router
from app.core.config import resolve_local_storage_dir, settings
from app.core.errors import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.core.logging import client_ip_ctx, request_id_ctx, setup_logging
from app.infrastructure.cloudflare import extract_client_ip
from app.infrastructure.db import AsyncSessionLocal, engine, get_db
from app.infrastructure.rate_limiter import hmac_identifier
from app.infrastructure.redis import check_redis, redis_client
from app.modules.auth.security import TokenData, get_current_user, get_optional_user
from app.modules.notifications.services import process_outbox_queue

setup_logging()
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
LEGACY_FRONTEND_DIR = (
    PROJECT_ROOT / "legacy-frontend"
    if (PROJECT_ROOT / "legacy-frontend").is_dir()
    else BASE_DIR / "legacy-frontend"
)
APP_START_TIME = time.time()


async def run_outbox_worker(interval_seconds: float = 15.0) -> None:
    """Background worker task to poll and process pending notification outbox events."""
    logger.info("Notification outbox worker loop started")
    while True:
        try:
            async with AsyncSessionLocal() as session:
                await process_outbox_queue(session)
        except asyncio.CancelledError:
            logger.info("Notification outbox worker cancelled")
            break
        except (OSError, SQLAlchemyError) as exc:
            logger.debug("Notification worker database poll skipped: %s", exc)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Notification worker unexpected error: %s", exc)
        try:
            await asyncio.sleep(interval_seconds)
        except asyncio.CancelledError:
            break


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    logger.info("Application starting up")
    # Emit non-sensitive configuration summary at startup for observability
    readiness_issues = (
        settings.production_readiness_issues()
        if settings.is_production
        else (settings.staging_readiness_issues() if settings.is_staging else settings.production_readiness_issues())
    )
    logger.info(
        "Startup configuration summary",
        extra={
            "environment": settings.ENVIRONMENT,
            "db_pool_mode": settings.DB_POOL_MODE,
            "storage_provider": settings.STORAGE_PROVIDER,
            "whatsapp_provider": settings.WHATSAPP_PROVIDER,
            "in_process_outbox_worker": settings.ENABLE_IN_PROCESS_OUTBOX_WORKER,
            "production_readiness_issues_count": len(readiness_issues),
        },
    )
    if readiness_issues:
        for issue in readiness_issues:
            logger.warning("Readiness issue (%s): %s", settings.ENVIRONMENT, issue)
        if settings.is_production or settings.is_staging:
            raise RuntimeError(
                f"{settings.ENVIRONMENT.title()} startup blocked by {len(readiness_issues)} readiness issue(s): "
                + "; ".join(readiness_issues)
            )
    worker_task: asyncio.Task | None = None
    if settings.ENABLE_IN_PROCESS_OUTBOX_WORKER:
        worker_task = asyncio.create_task(run_outbox_worker())
    try:
        yield
    finally:
        # Shutdown
        logger.info("Application shutting down")
        if worker_task:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
        await engine.dispose()
        await redis_client.aclose()


app = FastAPI(title="Furever API", lifespan=lifespan)

# Centralized RFC 9457 Problem Details Exception Handlers
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

_dev_cors_origins = [
    "http://localhost:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://127.0.0.1:5500",
    "http://localhost:5500",
]
_configured_origins = list(dict.fromkeys([
    *([] if settings.is_production else _dev_cors_origins),
    *([settings.FRONTEND_BASE_URL.rstrip("/")] if settings.FRONTEND_BASE_URL else []),
    *[o.rstrip("/") for o in settings.CORS_ALLOWED_ORIGINS if o and o != "*"],
]))

app.add_middleware(
    CORSMiddleware,
    allow_origins=_configured_origins,
    allow_origin_regex=None if settings.is_production else r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# TrustedHostMiddleware: reject requests with unexpected Host headers.
# In production, ALLOWED_HOSTS must be an explicit list of domains (validated in Settings).
# Wildcard "*" (default) disables enforcement and is safe for development.
if settings.ALLOWED_HOSTS != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.ALLOWED_HOSTS)
elif settings.is_production:
    # Should never reach here due to config validation, but defense in depth
    raise RuntimeError("Production requires explicit ALLOWED_HOSTS configuration")

app.include_router(api_v1_router)


@app.middleware("http")
async def add_request_id(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    request_id_ctx.set(request_id)
    try:
        client_ip = extract_client_ip(request)
        # Store HMAC-derived identifier to ensure raw IP addresses are never logged
        client_ip_ctx.set(hmac_identifier(client_ip))
    except Exception as exc:  # noqa: BLE001
        logger.debug("Client IP extraction fallback: %s", exc)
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


@app.middleware("http")
async def add_security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Add HTTP security headers to every response."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-XSS-Protection", "0")  # Modern browsers ignore; disable legacy mode

    # HSTS: Only emit in production with HTTPS, and only when explicitly configured
    if settings.is_production and settings.HSTS_ENABLED:
        hsts_value = f"max-age={settings.HSTS_MAX_AGE}"
        if settings.HSTS_INCLUDE_SUBDOMAINS:
            hsts_value += "; includeSubDomains"
        if settings.HSTS_PRELOAD:
            hsts_value += "; preload"
        response.headers.setdefault("Strict-Transport-Security", hsts_value)

    return response



@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics", summary="Operational diagnostics and system health metrics")
async def metrics(
    current_user: TokenData = Depends(get_current_user),
) -> dict:
    """Operational telemetry: DB connection pool metrics, outbox queue depth, Redis status, uptime.

    Protected endpoint - requires authentication.
    """
    uptime = time.time() - APP_START_TIME

    # Database connection pool diagnostics
    pool_stats = {}
    if hasattr(engine, "pool"):
        pool = engine.pool
        pool_stats = {
            "size": getattr(pool, "size", lambda: None)(),
            "checked_in": getattr(pool, "checkedin", lambda: None)(),
            "checked_out": getattr(pool, "checkedout", lambda: None)(),
            "overflow": getattr(pool, "overflow", lambda: None)(),
        }

    # Outbox queue depth
    outbox_stats = {"pending": 0, "failed": 0}
    try:
        async with AsyncSessionLocal() as session:
            p_res = await session.execute(
                text("SELECT count(*) FROM notification_outbox WHERE status = 'pending'")
            )
            outbox_stats["pending"] = p_res.scalar() or 0
            f_res = await session.execute(
                text("SELECT count(*) FROM notification_outbox WHERE status = 'failed'")
            )
            outbox_stats["failed"] = f_res.scalar() or 0
    except Exception as e:  # noqa: BLE001
        logger.debug("Failed to read outbox metrics: %s", e)

    # Redis ping check
    redis_alive = False
    try:
        redis_alive = await check_redis()
    except Exception as e:  # noqa: BLE001
        logger.debug("Redis ping failed: %s", e)

    return {
        "status": "ok",
        "uptime_seconds": round(uptime, 2),
        "db_pool": pool_stats,
        "outbox_queue": outbox_stats,
        "redis_connected": redis_alive,
    }


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    return Response(content=b"", media_type="image/x-icon")


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    return FileResponse(LEGACY_FRONTEND_DIR / "index.html")


@app.get("/login", include_in_schema=False)
@app.get("/login.html", include_in_schema=False)
async def serve_login() -> FileResponse:
    return FileResponse(LEGACY_FRONTEND_DIR / "login.html")


@app.get("/forgot-password", include_in_schema=False)
@app.get("/forgot-password.html", include_in_schema=False)
async def serve_forgot_password() -> FileResponse:
    return FileResponse(LEGACY_FRONTEND_DIR / "forgot-password.html")


@app.get("/reset-password", include_in_schema=False)
@app.get("/reset-password.html", include_in_schema=False)
async def serve_reset_password() -> FileResponse:
    return FileResponse(LEGACY_FRONTEND_DIR / "reset-password.html")


@app.get("/found", include_in_schema=False)
@app.get("/found.html", include_in_schema=False)
async def serve_found() -> FileResponse:
    return FileResponse(LEGACY_FRONTEND_DIR / "found.html")


@app.get("/dashboard", include_in_schema=False)
@app.get("/dashboard.html", include_in_schema=False)
async def serve_dashboard() -> FileResponse:
    return FileResponse(LEGACY_FRONTEND_DIR / "dashboard.html")


@app.get("/settings", include_in_schema=False)
@app.get("/settings.html", include_in_schema=False)
async def serve_settings() -> FileResponse:
    return FileResponse(LEGACY_FRONTEND_DIR / "settings.html")


uploads_dir = resolve_local_storage_dir(settings.LOCAL_STORAGE_DIR)
uploads_dir.mkdir(parents=True, exist_ok=True)


@app.get("/uploads/{file_path:path}", summary="Serve uploaded media with access control")
async def serve_uploaded_file(
    file_path: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    auth_user: TokenData | None = Depends(get_optional_user),
) -> FileResponse:
    """Serve uploaded assets with strict access control:
    - Path traversal attempts are rejected.
    - Public pet recovery profile images (assigned to active tags or with lost status) are publicly accessible.
    - Explicitly public assets under /uploads/public/ are publicly accessible.
    - Private pet images, owner assets, or private uploads require authentication and ownership verification.
    """
    safe_base = uploads_dir.resolve()
    target_file = (uploads_dir / file_path).resolve()

    # 1. Path traversal defense
    try:
        rel_path = target_file.relative_to(safe_base)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Path traversal detected",
        ) from exc

    if not target_file.exists() or not target_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested asset not found",
        )

    # 2. Extract relative path parts
    parts = rel_path.parts

    # 3. Public directory check
    if parts and parts[0] == "public":
        return FileResponse(target_file)

    # 4. Pet image check: pets/{pet_id}/...
    if parts and parts[0] == "pets" and len(parts) >= 2:
        try:
            pet_id = uuid.UUID(parts[1])
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid asset path format",
            )

        from app.modules.auth.models import User
        from app.modules.pets.models import Pet
        from app.modules.tags.models import TagAssignment

        pet_stmt = (
            select(Pet)
            .join(User, User.id == Pet.owner_id)
            .where(
                Pet.id == pet_id,
                Pet.deleted_at.is_(None),
                User.status == "active",
            )
        )
        pet_res = await db.execute(pet_stmt)
        pet = pet_res.scalar_one_or_none()

        # Missing pet, soft-deleted pet, or missing/non-active owner must NEVER serve or fall through
        if not pet:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Requested asset not found",
            )

        # If pet is in "lost" status, its recovery image is public
        if pet.status == "lost":
            return FileResponse(target_file)

        # If pet has an active physical tag assignment, its image is public for finder recovery
        assign_stmt = select(TagAssignment).where(
            TagAssignment.pet_id == pet_id,
            TagAssignment.unassigned_at.is_(None),
        )
        assign_res = await db.execute(assign_stmt)
        if assign_res.scalar_one_or_none():
            return FileResponse(target_file)

        # If not publicly eligible, check whether authenticated active user is the owner
        if not auth_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required to access private pet assets",
            )
        if pet.owner_id != auth_user.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You do not own this pet asset",
            )
        return FileResponse(target_file)

    # 5. User account assets: users/{user_id}/...
    if parts and parts[0] == "users" and len(parts) >= 2:
        if not auth_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required to access account assets",
            )
        try:
            target_user_id = uuid.UUID(parts[1])
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid asset path format",
            )
        if auth_user.user_id != target_user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Cannot access other users' assets",
            )
        return FileResponse(target_file)

    # 6. Deny any other path outside public/, pets/{id}/, or users/{id}/ by default
    if not auth_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to access private assets",
        )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied: Asset path is not authorized",
    )


@app.get("/ready", response_model=None)
async def ready(request: Request) -> JSONResponse | dict[str, str]:
    db_ok = False
    redis_ok = False

    # PostgreSQL check with timeout
    try:
        async with AsyncSessionLocal() as db:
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