from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from httpx import ASGITransport, AsyncClient

from backend.application.dto import ExpandResult, ShortenResult, UrlListItem
from backend.application.security import AuthService
from backend.interfaces.http.main import app, on_startup
from backend.interfaces.http.v1.dependencies import (
    get_analytics_service,
    get_auth_service,
    get_rate_limiter,
    get_url_read_service,
    get_url_write_service,
)


class StubUrlService:
    def __init__(self) -> None:
        self.expire_result = UrlListItem(
            original_url="https://example.com/path",
            code="abc123",
            short_url="http://localhost:8000/abc123",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            status="expired",
        )

    async def shorten(self, original_url: str) -> ShortenResult:
        if original_url == "https://broken.example/":
            raise ValueError("Broken URL input")
        return ShortenResult(
            original_url=original_url,
            code="abc123",
            short_url="http://localhost:8000/abc123",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            status="active",
        )

    async def expand(self, code: str) -> ExpandResult:
        if code == "missing":
            return ExpandResult(found=False, expired=False, original_url=None, message="Short URL not found.")
        if code == "expired":
            return ExpandResult(found=True, expired=True, original_url=None, message="Short URL is expired.")
        return ExpandResult(found=True, expired=False, original_url="https://example.com/path", message="Short URL resolved.")

    async def list_urls(self) -> list[UrlListItem]:
        return [
            UrlListItem(
                original_url="https://example.com/path",
                code="abc123",
                short_url="http://localhost:8000/abc123",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                status="active",
            )
        ]

    async def expire_url(self, code: str) -> UrlListItem | None:
        if code == "missing":
            return None
        return self.expire_result


class StubAnalyticsService:
    async def track_expand_event(self, **kwargs) -> None:
        pass


class StubRateLimiter:
    async def is_allowed(self, *args, **kwargs) -> bool:
        return True


class StubAuthService(AuthService):
    """AuthService that uses in-memory settings credentials, bypassing the DB."""
    async def authenticate_with_repository(self, username: str, password: str, user_repository) -> str | None:
        if username != self.settings.env.admin_username or password != self.settings.env.admin_password:
            return None

        # Sign with runtime app settings so v1 verification dependency accepts the token.
        from backend.interfaces.http.v1.dependencies import settings as runtime_settings

        now = datetime.now(timezone.utc)
        payload = {
            "sub": "admin",
            "username": username,
            "role": "admin",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=runtime_settings.app.jwt_exp_minutes)).timestamp()),
        }
        return jwt.encode(
            payload,
            runtime_settings.env.jwt_secret_key,
            algorithm=runtime_settings.security.jwt_algorithm,
        )


@pytest.fixture
def stub_url_service() -> StubUrlService:
    return StubUrlService()


@pytest.fixture
async def api_client(settings, stub_url_service):
    from backend.interfaces.http.v1.dependencies import get_user_repository

    app.dependency_overrides[get_url_read_service] = lambda: stub_url_service
    app.dependency_overrides[get_url_write_service] = lambda: stub_url_service
    app.dependency_overrides[get_auth_service] = lambda: StubAuthService(settings)
    app.dependency_overrides[get_analytics_service] = lambda: StubAnalyticsService()
    app.dependency_overrides[get_rate_limiter] = lambda: StubRateLimiter()
    app.dependency_overrides[get_user_repository] = lambda: None

    client_host = f"198.51.100.{(uuid4().int % 200) + 1}"
    transport = ASGITransport(app=app, client=(client_host, 12345))
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_startup_calls_init_db(monkeypatch) -> None:
    state = {"called": False}

    async def fake_init_db() -> None:
        state["called"] = True

    monkeypatch.setattr("backend.interfaces.http.main.init_db", fake_init_db)

    await on_startup()

    assert state["called"] is True


@pytest.mark.asyncio
async def test_login_success(api_client, settings) -> None:
    response = await api_client.post(
        "/api/v1/auth/login",
        json={"username": settings.env.admin_username, "password": settings.env.admin_password},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["token_type"] == "bearer"
    assert settings.auth.cookie_name in response.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_login_failure(api_client) -> None:
    response = await api_client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


@pytest.mark.asyncio
async def test_shorten_route_returns_url_response(api_client) -> None:
    response = await api_client.post("/api/v1/urls/shorten", json={"url": "https://example.com/path?q=1"})

    assert response.status_code == 200
    assert response.json()["code"] == "abc123"


@pytest.mark.asyncio
async def test_shorten_route_returns_validation_error_for_invalid_service_input(api_client) -> None:
    response = await api_client.post("/api/v1/urls/shorten", json={"url": "https://broken.example"})

    assert response.status_code == 422
    assert response.json()["detail"] == "Broken URL input"


@pytest.mark.asyncio
async def test_expand_route_returns_url(api_client) -> None:
    response = await api_client.get("/api/v1/urls/expand/abc123")

    assert response.status_code == 200
    assert response.json()["original_url"] == "https://example.com/path"


@pytest.mark.asyncio
async def test_expand_route_returns_not_found_for_missing_code(api_client) -> None:
    response = await api_client.get("/api/v1/urls/expand/missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "Short URL not found."


@pytest.mark.asyncio
async def test_expand_route_returns_not_found_for_expired_code(api_client) -> None:
    response = await api_client.get("/api/v1/urls/expand/expired")

    assert response.status_code == 404
    assert response.json()["detail"] == "Short URL is expired."


@pytest.mark.asyncio
async def test_list_urls_requires_auth(api_client) -> None:
    response = await api_client.get("/api/v1/urls")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_urls_returns_items_for_admin(api_client, settings) -> None:
    login_response = await api_client.post(
        "/api/v1/auth/login",
        json={"username": settings.env.admin_username, "password": settings.env.admin_password},
    )
    assert login_response.status_code == 200
    response = await api_client.get("/api/v1/urls")

    assert response.status_code == 200
    assert response.json()[0]["status"] == "active"


@pytest.mark.asyncio
async def test_list_urls_accepts_auth_cookie(api_client, settings) -> None:
    login_response = await api_client.post(
        "/api/v1/auth/login",
        json={"username": settings.env.admin_username, "password": settings.env.admin_password},
    )

    assert login_response.status_code == 200
    response = await api_client.get("/api/v1/urls")

    assert response.status_code == 200
    assert response.json()[0]["status"] == "active"


@pytest.mark.asyncio
async def test_delete_url_returns_404_when_missing(api_client, settings) -> None:
    login_response = await api_client.post(
        "/api/v1/auth/login",
        json={"username": settings.env.admin_username, "password": settings.env.admin_password},
    )
    assert login_response.status_code == 200
    response = await api_client.delete("/api/v1/urls/missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "Short URL not found."


@pytest.mark.asyncio
async def test_delete_url_returns_expired_item(api_client, settings) -> None:
    login_response = await api_client.post(
        "/api/v1/auth/login",
        json={"username": settings.env.admin_username, "password": settings.env.admin_password},
    )
    assert login_response.status_code == 200
    response = await api_client.delete("/api/v1/urls/abc123")

    assert response.status_code == 200
    assert response.json()["status"] == "expired"


@pytest.mark.asyncio
async def test_logout_clears_auth_cookie(api_client, settings) -> None:
    login_response = await api_client.post(
        "/api/v1/auth/login",
        json={"username": settings.env.admin_username, "password": settings.env.admin_password},
    )
    assert login_response.status_code == 200

    logout_response = await api_client.post("/api/v1/auth/logout")
    assert logout_response.status_code == 200
    assert settings.auth.cookie_name in logout_response.headers.get("set-cookie", "")

    protected_response = await api_client.get("/api/v1/urls")
    assert protected_response.status_code == 401



