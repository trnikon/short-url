from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.config.settings import get_settings
from backend.infrastructure.db.base import Base
from backend.infrastructure.observability.logging import get_logger
from backend.infrastructure.observability.metrics import DB_ROLLBACKS_TOTAL, DB_SESSIONS_TOTAL


settings = get_settings()
logger = get_logger(__name__)
engine = create_async_engine(settings.env.database_url, echo=settings.database.echo, future=True)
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


