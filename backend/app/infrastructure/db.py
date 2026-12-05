"""Async SQLAlchemy engine, SSL configuration, and session management."""

import ssl
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


def is_supabase_host(hostname: str | None) -> bool:
    """Return True if hostname belongs to Supabase managed PostgreSQL."""
    if not hostname:
        return False
    lower = hostname.lower()
    return lower.endswith((".supabase.co", ".supabase.com"))


def prepare_asyncpg_connection(
    database_url: str,
    ssl_mode: str | None = None,
    ssl_ca_file: str | None = None,
    pool_mode: str = "direct",
) -> tuple[str, dict[str, Any]]:
    """Normalize PostgreSQL URL for asyncpg and build SSL/pooler connect_args.

    - Strips libpq-only query parameters (`sslmode`, `sslrootcert`) that asyncpg rejects.
    - Preserves percent-encoded special characters in passwords.
    - Auto-enables encrypted SSL when connecting to Supabase hosts unless explicitly disabled.
    - Sets `statement_cache_size=0` when `pool_mode == "transaction"` for Supabase PgBouncer compatibility.
    """
    parsed = urlparse(database_url)
    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))

    url_ssl_mode = query_params.pop("sslmode", None)
    url_ssl_root_cert = query_params.pop("sslrootcert", None)

    clean_query = urlencode(query_params)
    clean_url = urlunparse(parsed._replace(query=clean_query))

    effective_ssl_mode = ssl_mode or url_ssl_mode
    effective_ca_file = ssl_ca_file or url_ssl_root_cert

    if not effective_ssl_mode and is_supabase_host(parsed.hostname):
        effective_ssl_mode = "verify-full" if effective_ca_file else "require"

    connect_args: dict[str, Any] = {}
    if effective_ssl_mode and effective_ssl_mode != "disable":
        if effective_ssl_mode in ("verify-ca", "verify-full"):
            ctx = ssl.create_default_context(cafile=effective_ca_file)
            ctx.check_hostname = effective_ssl_mode == "verify-full"
            ctx.verify_mode = ssl.CERT_REQUIRED
        elif effective_ca_file:
            ctx = ssl.create_default_context(cafile=effective_ca_file)
            ctx.check_hostname = True
            ctx.verify_mode = ssl.CERT_REQUIRED
        else:
            # Encrypted TLS transport without custom CA file
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ctx

    if (pool_mode or "direct").strip().lower() == "transaction":
        connect_args["statement_cache_size"] = 0

    return clean_url, connect_args


clean_db_url, _connect_args = prepare_asyncpg_connection(
    settings.DATABASE_URL,
    ssl_mode=settings.DB_SSL_MODE,
    ssl_ca_file=settings.DB_SSL_CA_FILE,
    pool_mode=settings.DB_POOL_MODE,
)

engine_kwargs: dict[str, Any] = {
    "echo": False,
    "pool_pre_ping": settings.DB_POOL_PRE_PING,
    "pool_recycle": settings.DB_POOL_RECYCLE,
    "connect_args": _connect_args,
}
if "sqlite" not in clean_db_url:
    engine_kwargs["pool_size"] = settings.DB_POOL_SIZE
    engine_kwargs["max_overflow"] = settings.DB_MAX_OVERFLOW
    engine_kwargs["pool_timeout"] = 15

engine = create_async_engine(clean_db_url, **engine_kwargs)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
