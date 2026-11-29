import asyncio

import asyncpg  # type: ignore[import-untyped]


async def check() -> None:
    conn = await asyncpg.connect("postgresql://postgres:postgres@localhost:5432/furever_test")
    tables = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;")
    print("Tables in furever_test:", [t["tablename"] for t in tables])
    try:
        rev = await conn.fetchval("SELECT version_num FROM alembic_version;")
        print("Alembic revision in furever_test:", rev)
    except (asyncpg.PostgresError, OSError) as e:
        print("Alembic revision table error:", e)
    await conn.close()

    dev_conn = await asyncpg.connect("postgresql://postgres:postgres@localhost:5432/furever")
    dev_tables = await dev_conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;")
    print("Tables in development db (furever):", [t["tablename"] for t in dev_tables])
    try:
        dev_rev = await dev_conn.fetchval("SELECT version_num FROM alembic_version;")
        print("Alembic revision in development db (furever):", dev_rev)
    except (asyncpg.PostgresError, OSError) as e:
        print("Alembic revision table error in dev:", e)
    await dev_conn.close()

if __name__ == "__main__":
    asyncio.run(check())
