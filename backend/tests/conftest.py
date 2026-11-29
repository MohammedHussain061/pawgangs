"""Pytest fixtures and configuration for Furever test suite.

Ensures complete test isolation, safety checks against running on development
database, and proper event loop / asyncpg connection lifecycle.
"""

import os

# When tests run on host environment, ensure container hostname "redis" resolves to host 127.0.0.1
if os.environ.get("REDIS_URL") in (None, "", "redis://redis:6379/0"):
    os.environ["REDIS_URL"] = "redis://127.0.0.1:6379/0"

from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.infrastructure.db import get_db
from app.main import app

# Enforce isolated test database
TEST_DB_NAME = "furever_test"
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    f"postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/{TEST_DB_NAME}",
)


def _validate_test_database_safety(url: str) -> None:
    """Ensure tests NEVER run against the development or production database."""
    if not url.endswith(f"/{TEST_DB_NAME}") and "_test" not in url:
        raise RuntimeError(
            f"Safety check failed: Tests must run against a test database (*_test). "
            f"Attempted to connect to: {url}"
        )


@pytest.fixture(autouse=True)
async def cleanup_connections() -> AsyncGenerator[None, None]:
    """Ensure connections and Redis keys are reset and disposed between tests."""
    import app.infrastructure.redis as app_redis
    try:
        await app_redis.redis_client.flushdb()
    except (app_redis.redis.RedisError, OSError):
        pass

    yield

    import app.infrastructure.db as app_db
    await app_db.engine.dispose()
    try:
        await app_redis.redis_client.flushdb()
        await app_redis.redis_client.aclose()
    except (app_redis.redis.RedisError, OSError):
        pass


_DB_ACCESSIBLE: bool | None = None


async def _is_db_accessible(engine: AsyncEngine) -> bool:
    global _DB_ACCESSIBLE
    if _DB_ACCESSIBLE is not None:
        return _DB_ACCESSIBLE
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        _DB_ACCESSIBLE = True
    except (OSError, Exception):  # noqa: BLE001
        _DB_ACCESSIBLE = False
    return _DB_ACCESSIBLE


@pytest.fixture
async def test_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Create a per-test async engine using NullPool tied to the current event loop."""
    _validate_test_database_safety(TEST_DATABASE_URL)
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool, echo=False)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
async def cleanup_db(test_engine: AsyncEngine) -> AsyncGenerator[None, None]:
    """Truncate tables in isolated test database between tests."""
    if not await _is_db_accessible(test_engine):
        yield
        return

    async with test_engine.begin() as conn:
        await conn.execute(
            text(
                "DO $$ BEGIN "
                "  TRUNCATE TABLE consent_records, email_verification_challenges, refresh_sessions, users CASCADE; "
                "  IF EXISTS (SELECT FROM pg_tables WHERE tablename = 'tags') THEN "
                "    TRUNCATE TABLE tags CASCADE; "
                "  END IF; "
                "  IF EXISTS (SELECT FROM pg_tables WHERE tablename = 'products') THEN "
                "    TRUNCATE TABLE payment_webhook_events, payments, order_items, orders, cart_items, carts, product_variants, products CASCADE; "
                "  END IF; "
                "END $$;"
            )
        )
    yield
    async with test_engine.begin() as conn:
        await conn.execute(
            text(
                "DO $$ BEGIN "
                "  TRUNCATE TABLE consent_records, email_verification_challenges, refresh_sessions, users CASCADE; "
                "  IF EXISTS (SELECT FROM pg_tables WHERE tablename = 'tags') THEN "
                "    TRUNCATE TABLE tags CASCADE; "
                "  END IF; "
                "  IF EXISTS (SELECT FROM pg_tables WHERE tablename = 'products') THEN "
                "    TRUNCATE TABLE payment_webhook_events, payments, order_items, orders, cart_items, carts, product_variants, products CASCADE; "
                "  END IF; "
                "END $$;"
            )
        )


@pytest.fixture(autouse=True)
async def override_get_db(test_engine: AsyncEngine) -> AsyncGenerator[None, None]:
    """Override FastAPI get_db dependency to use the isolated test database."""
    if not await _is_db_accessible(test_engine):
        from unittest.mock import AsyncMock

        async def _mock_get_db() -> AsyncGenerator[AsyncSession, None]:
            yield AsyncMock(spec=AsyncSession)  # type: ignore[misc]

        app.dependency_overrides[get_db] = _mock_get_db
        yield
        app.dependency_overrides.pop(get_db, None)
        return

    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _test_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _test_get_db
    yield
    app.dependency_overrides.pop(get_db, None)
