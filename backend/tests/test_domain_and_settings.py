from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.config import settings as settings_module
from backend.domain.entities import UrlRecord


def test_url_record_is_expired_by_time() -> None:
    now = datetime.now(timezone.utc)
    record = UrlRecord(
        original_url="https://example.com",
        code="abc123",
        created_at=now - timedelta(hours=2),
        expires_at=now - timedelta(minutes=1),
        manual_expired_at=None,
    )

    assert record.is_expired(now) is True


def test_url_record_is_expired_by_manual_flag() -> None:
    now = datetime.now(timezone.utc)
    record = UrlRecord(
        original_url="https://example.com",
        code="abc123",
        created_at=now - timedelta(hours=2),
        expires_at=now + timedelta(hours=1),
        manual_expired_at=now,
    )

    assert record.is_expired(now) is True


def test_url_record_is_active() -> None:
    now = datetime.now(timezone.utc)
    record = UrlRecord(
        original_url="https://example.com",
        code="abc123",
        created_at=now - timedelta(hours=2),
        expires_at=now + timedelta(hours=1),
        manual_expired_at=None,
    )

    assert record.is_expired(now) is False


def test_get_settings_loads_yaml_and_env(monkeypatch) -> None:
    settings_module.get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///override.db")
    monkeypatch.setenv("JWT_SECRET_KEY", "override-secret")
    monkeypatch.setenv("ADMIN_USERNAME", "superadmin")
    monkeypatch.setenv("ADMIN_PASSWORD", "supersecret")

    loaded = settings_module.get_settings()

    assert loaded.app.name == "URL Shortener"
    assert loaded.app.code_length == 6
    assert loaded.observability.metrics_enabled is True
    assert loaded.observability.metrics_path == "/metrics"
    assert loaded.observability.request_duration_buckets[-1] == 10.0
    assert loaded.logging.level == "INFO"
    assert "http://localhost:8080" in loaded.cors.allow_origins
    assert loaded.cors.allow_credentials is True
    assert loaded.security.jwt_algorithm == "HS256"
    assert loaded.auth.cookie_name == "url_shortener_session"
    assert loaded.rate_limit.login == "5/minute"
    assert loaded.rate_limit.shorten == "30/minute"
    assert loaded.env.database_url == "sqlite+aiosqlite:///override.db"
    assert loaded.env.jwt_secret_key == "override-secret"
    assert loaded.env.admin_username == "superadmin"
    assert loaded.env.admin_password == "supersecret"

    settings_module.get_settings.cache_clear()


def test_get_settings_is_independent_of_current_working_directory(monkeypatch, tmp_path: Path) -> None:
    settings_module.get_settings.cache_clear()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///cwd-independent.db")

    loaded = settings_module.get_settings()

    assert loaded.env.database_url == "sqlite+aiosqlite:///cwd-independent.db"
    assert loaded.app.name == "URL Shortener"

    settings_module.get_settings.cache_clear()


