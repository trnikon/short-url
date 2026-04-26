from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.application.services import UrlService
from backend.config.settings import Settings
from backend.infrastructure.db.models import UrlModel


@pytest.mark.asyncio
async def test_normalize_url_lowercases_host_and_adds_default_path(settings: Settings, fake_repository) -> None:
    service = UrlService(settings=settings, repository=fake_repository)

    normalized = service.normalize_url("HTTPS://Example.COM")

    assert normalized == "https://example.com/"


@pytest.mark.asyncio
async def test_normalize_url_supports_scheme_less_cli_input(settings: Settings, fake_repository) -> None:
    service = UrlService(settings=settings, repository=fake_repository)

    normalized = service.normalize_url("Example.com/path?q=1")

    assert normalized == "https://example.com/path?q=1"


@pytest.mark.asyncio
async def test_normalize_url_rejects_invalid_values(settings: Settings, fake_repository) -> None:
    service = UrlService(settings=settings, repository=fake_repository)

    with pytest.raises(ValueError, match="valid host"):
        service.normalize_url("https:///missing-host")


@pytest.mark.asyncio
async def test_to_base62_returns_zero_for_zero(settings: Settings, fake_repository) -> None:
    service = UrlService(settings=settings, repository=fake_repository)

    assert service._to_base62(0) == "0"


@pytest.mark.asyncio
async def test_build_unique_code_retries_on_collision(settings: Settings, fake_repository) -> None:
    service = UrlService(settings=settings, repository=fake_repository)
    first_code = await service._build_unique_code("https://example.com/")
    fake_repository.rows.append(
        UrlModel(
            original_url="https://other.example/",
            code=first_code,
            created_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            manual_expired_at=None,
        )
    )

    second_code = await service._build_unique_code("https://example.com/")

    assert second_code != first_code
    assert len(second_code) == settings.app.code_length


@pytest.mark.asyncio
async def test_shorten_is_idempotent_for_active_url(settings: Settings, fake_repository) -> None:
    service = UrlService(settings=settings, repository=fake_repository)

    first = await service.shorten("https://example.com/path?q=1")
    second = await service.shorten("https://example.com/path?q=1")

    assert first.code == second.code
    assert len(fake_repository.rows) == 1
    assert fake_repository.commits == 1


@pytest.mark.asyncio
async def test_shorten_avoids_double_slashes_when_base_url_has_trailing_slash(settings: Settings, fake_repository) -> None:
    settings.app.base_url = "http://localhost:8000/"
    service = UrlService(settings=settings, repository=fake_repository)

    result = await service.shorten("https://example.com/path?q=1")

    assert result.short_url.count("//") == 1
    assert result.short_url == f"http://localhost:8000/{result.code}"


@pytest.mark.asyncio
async def test_shorten_creates_new_code_when_existing_row_is_expired(
    settings: Settings,
    fake_repository,
    make_url_model,
) -> None:
    expired_row = make_url_model(expires_delta=timedelta(hours=-1))
    fake_repository.rows.append(expired_row)
    service = UrlService(settings=settings, repository=fake_repository)

    result = await service.shorten("https://example.com/path?q=1")

    assert result.code != expired_row.code
    assert len(fake_repository.rows) == 2


@pytest.mark.asyncio
async def test_expand_returns_not_found_message(settings: Settings, fake_repository) -> None:
    service = UrlService(settings=settings, repository=fake_repository)

    result = await service.expand("missing")

    assert result.found is False
    assert result.expired is False
    assert result.original_url is None
    assert result.message == "Short URL not found."


@pytest.mark.asyncio
async def test_expand_returns_active_url(settings: Settings, fake_repository, make_url_model) -> None:
    row = make_url_model()
    fake_repository.rows.append(row)
    service = UrlService(settings=settings, repository=fake_repository)

    result = await service.expand(row.code)

    assert result.found is True
    assert result.expired is False
    assert result.original_url == row.original_url


@pytest.mark.asyncio
async def test_expand_reports_expired(settings: Settings, fake_repository) -> None:
    expired = UrlModel(
        original_url="https://example.com/",
        code="abc123",
        created_at=datetime.now(timezone.utc) - timedelta(days=1),
        expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        manual_expired_at=None,
    )
    fake_repository.rows.append(expired)
    service = UrlService(settings=settings, repository=fake_repository)

    result = await service.expand("abc123")

    assert result.found is True
    assert result.expired is True
    assert "expired" in result.message.lower()


@pytest.mark.asyncio
async def test_list_urls_returns_active_and_expired_statuses(settings: Settings, fake_repository, make_url_model) -> None:
    active_row = make_url_model(code="active1")
    expired_row = make_url_model(code="expired1", expires_delta=timedelta(hours=-1))
    manual_row = make_url_model(code="manual1", manually_expired=True)
    fake_repository.rows.extend([active_row, expired_row, manual_row])
    service = UrlService(settings=settings, repository=fake_repository)

    items = await service.list_urls()

    assert {item.code: item.status for item in items} == {
        "active1": "active",
        "expired1": "expired",
        "manual1": "expired",
    }


@pytest.mark.asyncio
async def test_list_urls_handles_naive_datetimes_from_sqlite(settings: Settings, fake_repository) -> None:
    now = datetime.now()
    fake_repository.rows.append(
        UrlModel(
            original_url="https://example.com/naive",
            code="naive1",
            created_at=now,
            expires_at=now + timedelta(hours=1),
            manual_expired_at=None,
        )
    )
    service = UrlService(settings=settings, repository=fake_repository)

    items = await service.list_urls()

    assert items[0].status == "active"


@pytest.mark.asyncio
async def test_expire_url_returns_none_when_missing(settings: Settings, fake_repository) -> None:
    service = UrlService(settings=settings, repository=fake_repository)

    result = await service.expire_url("missing")

    assert result is None


@pytest.mark.asyncio
async def test_expire_sets_status_expired(settings: Settings, fake_repository) -> None:
    row = UrlModel(
        original_url="https://example.com/",
        code="abc123",
        created_at=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
        manual_expired_at=None,
    )
    fake_repository.rows.append(row)
    service = UrlService(settings=settings, repository=fake_repository)

    result = await service.expire_url("abc123")

    assert result is not None
    assert result.status == "expired"
    assert row.manual_expired_at is not None
    assert fake_repository.commits == 1

