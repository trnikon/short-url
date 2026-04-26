from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from backend.infrastructure.db.models import UrlModel
from backend.infrastructure.observability.metrics import DB_COMMITS_TOTAL, DB_ROLLBACKS_TOTAL, DB_SESSIONS_TOTAL
from backend.infrastructure.db.repository import UrlRepository
from backend.infrastructure.db.session import get_write_session, init_db


def metric_value(metric, sample_name: str, labels: dict[str, str] | None = None) -> float:
    expected_labels = labels or {}
    for collected_metric in metric.collect():
        for sample in collected_metric.samples:
            if sample.name != sample_name:
                continue
            if sample.labels == expected_labels:
                return float(sample.value)
    return 0.0


@pytest.mark.asyncio
async def test_repository_add_get_and_list(sqlite_session_factory: async_sessionmaker[AsyncSession]) -> None:
    before_commits = metric_value(DB_COMMITS_TOTAL, "url_shortener_db_commits_total")
    async with sqlite_session_factory() as session:
        repository = UrlRepository(session)
        recent = UrlModel(
            original_url="https://example.com/new",
            code="new001",
            created_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            manual_expired_at=None,
        )
        older = UrlModel(
            original_url="https://example.com/old",
            code="old001",
            created_at=datetime.now(timezone.utc) - timedelta(hours=1),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            manual_expired_at=None,
        )

        await repository.add(older)
        await repository.add(recent)
        await repository.commit()

        fetched = await repository.get_by_code("new001")
        listed = await repository.list_all()

    assert fetched is not None
    assert fetched.original_url == "https://example.com/new"
    assert [row.code for row in listed] == ["new001", "old001"]
    assert metric_value(DB_COMMITS_TOTAL, "url_shortener_db_commits_total") == before_commits + 1


@pytest.mark.asyncio
async def test_repository_get_active_by_original_url_ignores_expired_and_manual(
    sqlite_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    now = datetime.now(timezone.utc)
    async with sqlite_session_factory() as session:
        repository = UrlRepository(session)
        active = UrlModel(
            original_url="https://example.com/path",
            code="live01",
            created_at=now,
            expires_at=now + timedelta(hours=1),
            manual_expired_at=None,
        )
        expired = UrlModel(
            original_url="https://example.com/path",
            code="dead01",
            created_at=now,
            expires_at=now - timedelta(minutes=1),
            manual_expired_at=None,
        )
        manual = UrlModel(
            original_url="https://example.com/path",
            code="dead02",
            created_at=now,
            expires_at=now + timedelta(hours=1),
            manual_expired_at=now,
        )
        await repository.add(expired)
        await repository.add(manual)
        await repository.add(active)
        await repository.commit()

        found = await repository.get_active_by_original_url("https://example.com/path", now)

    assert found is not None
    assert found.code == "live01"


@pytest.mark.asyncio
async def test_get_write_session_yields_async_session(monkeypatch) -> None:
    before_sessions = metric_value(DB_SESSIONS_TOTAL, "url_shortener_db_sessions_total")
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    monkeypatch.setattr("backend.infrastructure.db.session.WriteSessionLocal", factory)

    generator = get_write_session()
    session = await anext(generator)
    try:
        assert isinstance(session, AsyncSession)
    finally:
        await generator.aclose()
        await engine.dispose()

    assert metric_value(DB_SESSIONS_TOTAL, "url_shortener_db_sessions_total") == before_sessions + 1


@pytest.mark.asyncio
async def test_get_write_session_rolls_back_on_error(monkeypatch) -> None:
    before_rollbacks = metric_value(DB_ROLLBACKS_TOTAL, "url_shortener_db_rollbacks_total")
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    monkeypatch.setattr("backend.infrastructure.db.session.WriteSessionLocal", factory)

    generator = get_write_session()
    await anext(generator)
    with pytest.raises(RuntimeError, match="boom"):
        await generator.athrow(RuntimeError("boom"))
    await engine.dispose()

    assert metric_value(DB_ROLLBACKS_TOTAL, "url_shortener_db_rollbacks_total") == before_rollbacks + 1


@pytest.mark.asyncio
async def test_init_db_creates_tables(monkeypatch) -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    monkeypatch.setattr("backend.infrastructure.db.session._write_engine", engine)

    try:
        await init_db()
        async with engine.begin() as connection:
            result = await connection.execute(select(UrlModel))
            assert list(result.scalars()) == []
    finally:
        await engine.dispose()

