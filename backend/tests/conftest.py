from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from typing import cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from backend.config.settings import (
    AppConfig,
    CorsConfig,
    DatabaseConfig,
    EnvSettings,
    LoggingConfig,
    ObservabilityConfig,
    RateLimitConfig,
    SecurityConfig,
    Settings,
)
from backend.infrastructure.db.base import Base
from backend.infrastructure.db.models import UrlModel


@pytest.fixture(autouse=True)
def reset_rate_limit_storage() -> None:
    """Reset the shared in-memory rate-limit counter between tests so counts do not leak."""
    from backend.interfaces.http.main import limiter  # noqa: PLC0415

    storage = getattr(limiter, "_storage", None)
    if storage is not None and hasattr(storage, "reset"):
        storage.reset()


class FakeRepository:
    def __init__(self) -> None:
        self.rows: list[UrlModel] = []
        self.commits = 0

    async def get_by_code(self, code: str) -> UrlModel | None:
        return next((row for row in self.rows if row.code == code), None)

    async def get_active_by_original_url(self, original_url: str, now: datetime) -> UrlModel | None:
        return next(
            (
                row
                for row in self.rows
                if row.original_url == original_url and row.expires_at > now and row.manual_expired_at is None
            ),
            None,
        )

    async def add(self, url_model: UrlModel) -> UrlModel:
        self.rows.append(url_model)
        return url_model

    async def list_all(self) -> list[UrlModel]:
        return list(self.rows)

    async def commit(self) -> None:
        self.commits += 1


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app=AppConfig(
            name="URL Shortener",
            host="127.0.0.1",
            port=8000,
            base_url="http://localhost:8000",
            default_ttl_hours=24,
            code_length=6,
            jwt_exp_minutes=60,
        ),
        database=DatabaseConfig(echo=False),
        security=SecurityConfig(jwt_algorithm="HS256"),
        cors=CorsConfig(
            allow_origins=["http://localhost:8080"],
            allow_credentials=True,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        ),
        rate_limit=RateLimitConfig(login="5/minute", shorten="30/minute"),
        observability=ObservabilityConfig(
            metrics_enabled=True,
            metrics_path="/metrics",
            request_duration_buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0],
        ),
        logging=LoggingConfig(level="INFO"),
        env=EnvSettings(
            database_url="sqlite+aiosqlite:///:memory:",
            jwt_secret_key="test-secret-key-with-32-plus-chars",
            admin_username="admin",
            admin_password="admin123",
        ),
    )


@pytest.fixture
def fake_repository() -> FakeRepository:
    return FakeRepository()


@pytest.fixture
def make_url_model():
    def factory(
        *,
        original_url: str = "https://example.com/path?q=1",
        code: str = "abc123",
        expires_delta: timedelta = timedelta(hours=2),
        created_delta: timedelta = timedelta(minutes=0),
        manually_expired: bool = False,
    ) -> UrlModel:
        now = datetime.now(timezone.utc)
        return UrlModel(
            original_url=original_url,
            code=code,
            created_at=now - created_delta,
            expires_at=now + expires_delta,
            manual_expired_at=now if manually_expired else None,
        )

    return factory


@pytest.fixture
async def sqlite_session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(lambda sync_connection: Base.metadata.create_all(sync_connection))

    factory = cast(async_sessionmaker[AsyncSession], async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession))
    try:
        yield factory
    finally:
        await engine.dispose()

