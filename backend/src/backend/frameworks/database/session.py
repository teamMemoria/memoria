"""Application-owned database resources. Creating a pool does not connect."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


@dataclass(frozen=True)
class Database:
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]

    async def close(self):
        await self.engine.dispose()


def create_database(url: str) -> Database:
    engine = create_async_engine(url)
    return Database(engine, async_sessionmaker(engine, expire_on_commit=False))


@asynccontextmanager
async def script_session(url: str | None = None) -> AsyncIterator[AsyncSession]:
    """One session for a command-line script. Its connection pool closes afterwards.

    ``url`` defaults to the app's ``DATABASE_URL``.
    """
    if url is None:
        from backend.core.config import get_settings

        url = get_settings().database_url
    database = create_database(url)
    try:
        async with database.sessions() as session:
            yield session
    finally:
        await database.close()
