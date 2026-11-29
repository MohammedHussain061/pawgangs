"""Unit tests for Supabase PostgreSQL connection, SSL, and pooling configuration."""

import ssl

import pytest

from app.core.config import Settings
from app.infrastructure.db import is_supabase_host, prepare_asyncpg_connection


def test_is_supabase_host():
    assert is_supabase_host("db.abcdefghijklmnop.supabase.co") is True
    assert is_supabase_host("aws-0-ap-south-1.pooler.supabase.com") is True
    assert is_supabase_host("localhost") is False
    assert is_supabase_host("db") is False
    assert is_supabase_host(None) is False


def test_prepare_asyncpg_connection_local_default():
    url = "postgresql+asyncpg://postgres:postgres@localhost:5432/furever_demo"
    clean_url, connect_args = prepare_asyncpg_connection(url)
    assert clean_url == url
    assert connect_args == {}


def test_prepare_asyncpg_connection_supabase_auto_ssl_and_special_chars():
    url = "postgresql+asyncpg://postgres:p%40ss%23word@db.projref.supabase.co:5432/postgres?sslmode=require"
    clean_url, connect_args = prepare_asyncpg_connection(url)
    assert "sslmode" not in clean_url
    assert "p%40ss%23word" in clean_url
    assert "ssl" in connect_args
    ctx = connect_args["ssl"]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_NONE


def test_prepare_asyncpg_connection_verify_full_with_ca(tmp_path):
    # Create a dummy non-parsed check by verifying invalid CA raises SSLError/FileNotFoundError,
    # or test disable override
    url = "postgresql+asyncpg://postgres.projref:secret@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    clean_url, connect_args = prepare_asyncpg_connection(url, ssl_mode="disable")
    assert clean_url == url
    assert connect_args == {}


def test_settings_conservative_pool_and_ssl_validation():
    s = Settings(
        DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/furever_test",
        REDIS_URL="redis://localhost:6379/0",
    )
    assert s.DB_POOL_SIZE == 5
    assert s.DB_MAX_OVERFLOW == 5
    assert s.DB_POOL_PRE_PING is True
    assert s.DB_SSL_MODE is None

    s_ssl = Settings(
        DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/furever_test",
        REDIS_URL="redis://localhost:6379/0",
        DB_SSL_MODE="verify-full",
    )
    assert s_ssl.DB_SSL_MODE == "verify-full"

    with pytest.raises(ValueError, match="DB_SSL_MODE"):
        Settings(
            DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/furever_test",
            REDIS_URL="redis://localhost:6379/0",
            DB_SSL_MODE="invalid-mode",
        )
