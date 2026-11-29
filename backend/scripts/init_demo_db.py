"""Initialize and migrate furever_demo database."""

import asyncio

import asyncpg


async def main() -> None:
    conn = await asyncpg.connect("postgresql://postgres:postgres@localhost:5432/postgres")
    exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = 'furever_demo'")
    if not exists:
        await conn.execute("CREATE DATABASE furever_demo;")
        print("Created furever_demo database.")
    else:
        print("furever_demo already exists.")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
