import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.modules.auth.models
import app.modules.commerce.models
import app.modules.finder.models
import app.modules.notifications.models
import app.modules.pets.models
import app.modules.tags.models  # noqa: F401
from app.core.config import settings
from app.infrastructure.db import Base, prepare_asyncpg_connection

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Ensure DATABASE_URL from environment or settings overrides alembic.ini
raw_db_url = os.environ.get("DATABASE_URL") or settings.DATABASE_URL
db_url, _alembic_connect_args = prepare_asyncpg_connection(
    raw_db_url,
    ssl_mode=os.environ.get("DB_SSL_MODE") or settings.DB_SSL_MODE,
    ssl_ca_file=os.environ.get("DB_SSL_CA_FILE") or settings.DB_SSL_CA_FILE,
    pool_mode=os.environ.get("DB_POOL_MODE") or settings.DB_POOL_MODE,
)
if db_url:
    config.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))

target_metadata = Base.metadata

def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()

def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()

async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=_alembic_connect_args,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()

if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())