from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.config.settings import get_settings
from backend.infrastructure.db.base import Base
from backend.infrastructure.observability.logging import get_logger
from backend.infrastructure.observability.metrics import DB_ROLLBACKS_TOTAL, DB_SESSIONS_TOTAL


settings = get_settings()
logger = get_logger(__name__)


def _build_engine_kwargs() -> dict:
    kwargs: dict = {"echo": settings.database.echo, "future": True}
    # aiosqlite uses a StaticPool and does not support the connection-pool
    # settings that asyncpg exposes; skip them for SQLite (used in tests).
    if "sqlite" not in settings.env.database_url:
        kwargs.update(
            {
                "pool_size": settings.database.pool_size,
                "max_overflow": settings.database.max_overflow,
                "pool_timeout": settings.database.pool_timeout,
                "pool_pre_ping": settings.database.pool_pre_ping,
            }
        )
    return kwargs


engine = create_async_engine(settings.env.database_url, **_build_engine_kwargs())
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        DB_SESSIONS_TOTAL.inc()
        try:
            yield session
        except Exception:
            DB_ROLLBACKS_TOTAL.inc()
            logger.exception("Rolling back database session due to request failure")
            await session.rollback()
            raise


async def init_db() -> None:
    async with engine.begin() as connection:
        await connection.run_sync(lambda sync_connection: Base.metadata.create_all(sync_connection))


