from __future__ import annotations

"""
Read/Write database session routing.

Primary engine   → all writes (shorten, expire, user management)
Replica engines  → all reads (expand lookup, list_urls, list_users)

Usage in FastAPI routes:
    session: AsyncSession = Depends(get_write_session)   # writes
    session: AsyncSession = Depends(get_read_session)    # reads (replica)
"""

import random
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.config.settings import get_settings
from backend.infrastructure.db.base import Base
from backend.infrastructure.observability.logging import get_logger
from backend.infrastructure.observability.metrics import (
    DB_COMMITS_TOTAL,
    DB_ROLLBACKS_TOTAL,
    DB_SESSIONS_TOTAL,
    REPLICA_QUERIES_TOTAL,
)

settings = get_settings()
logger = get_logger(__name__)


def _base_engine_kwargs() -> dict:
    kwargs: dict = {"echo": settings.database.echo, "future": True}
    if "sqlite" not in settings.env.database_url:
        kwargs.update({
            "pool_size": settings.database.pool_size,
            "max_overflow": settings.database.max_overflow,
            "pool_timeout": settings.database.pool_timeout,
            "pool_pre_ping": settings.database.pool_pre_ping,
        })
    return kwargs


def _replica_engine_kwargs(url: str) -> dict:
    kwargs: dict = {"echo": settings.database.echo, "future": True}
    if "sqlite" not in url:
        kwargs.update({
            "pool_size": settings.database.replica_pool_size,
            "max_overflow": settings.database.replica_max_overflow,
            "pool_timeout": settings.database.pool_timeout,
            "pool_pre_ping": settings.database.pool_pre_ping,
        })
    return kwargs


# ─── Write engine (primary) ──────────────────────────────────────────────────
_write_engine = create_async_engine(settings.env.database_url, **_base_engine_kwargs())
WriteSessionLocal = async_sessionmaker(_write_engine, expire_on_commit=False, class_=AsyncSession)

# ─── Read engines (replicas) ─────────────────────────────────────────────────
_replica_engines = [
    create_async_engine(url, **_replica_engine_kwargs(url))
    for url in settings.env.read_replica_list
]
_replica_session_factories = [
    async_sessionmaker(eng, expire_on_commit=False, class_=AsyncSession)
    for eng in _replica_engines
]


# ─── Session generators ──────────────────────────────────────────────────────

async def get_write_session() -> AsyncGenerator[AsyncSession, None]:
    """Yields a session backed by the primary (write) engine."""
    async with WriteSessionLocal() as session:
        DB_SESSIONS_TOTAL.inc()
        try:
            yield session
        except Exception:
            DB_ROLLBACKS_TOTAL.inc()
            logger.exception("Rolling back write session due to request failure")
            await session.rollback()
            raise


async def get_read_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Yields a session backed by a randomly chosen read replica when one is
    configured; uses the primary engine when no replicas are set up.
    """
    if _replica_session_factories:
        factory = random.choice(_replica_session_factories)  # noqa: S311
        REPLICA_QUERIES_TOTAL.labels(target="replica").inc()
    else:
        factory = WriteSessionLocal
        REPLICA_QUERIES_TOTAL.labels(target="primary").inc()

    async with factory() as session:
        DB_SESSIONS_TOTAL.inc()
        try:
            yield session
        except Exception:
            DB_ROLLBACKS_TOTAL.inc()
            logger.exception("Rolling back read session due to request failure")
            await session.rollback()
            raise


async def init_db() -> None:
    """Create all tables on the primary engine. Called at application startup."""
    async with _write_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database initialised", extra={"replicas_configured": len(_replica_engines)})



