from __future__ import annotations

import logging

import pytest
from httpx import ASGITransport, AsyncClient

from backend.application.security import AuthService
from backend.application.services import UrlService
from backend.infrastructure.observability.metrics import (
    AUTH_LOGIN_ATTEMPTS_TOTAL,
    HTTP_EXCEPTIONS_TOTAL,
    HTTP_REQUESTS_TOTAL,
    URL_EXPAND_OPERATIONS_TOTAL,
    URL_EXPIRE_OPERATIONS_TOTAL,
    URL_SHORTEN_OPERATIONS_TOTAL,
)
from backend.interfaces.http.v1.dependencies import get_auth_service, get_url_write_service, get_user_repository


class StubAuthService(AuthService):
    async def authenticate_with_repository(self, username: str, password: str, user_repository) -> str | None:
        return self.authenticate(username, password)
from backend.interfaces.http.main import app


class FailingUrlService:
    async def shorten(self, original_url: str):
        raise RuntimeError("forced failure")

    async def expand(self, code: str):
        raise RuntimeError("forced failure")

    async def list_urls(self):
        raise RuntimeError("forced failure")

    async def expire_url(self, code: str):
        raise RuntimeError("forced failure")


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
async def test_service_and_auth_metrics_increment(settings, fake_repository) -> None:
    auth_service = AuthService(settings)
    url_service = UrlService(settings=settings, repository=fake_repository)

    before_auth_success = metric_value(
        AUTH_LOGIN_ATTEMPTS_TOTAL,
        "url_shortener_auth_login_attempts_total",
        {"result": "success"},
    )
    before_auth_invalid_password = metric_value(
        AUTH_LOGIN_ATTEMPTS_TOTAL,
        "url_shortener_auth_login_attempts_total",
        {"result": "invalid_password"},
    )
    before_created = metric_value(
        URL_SHORTEN_OPERATIONS_TOTAL,
        "url_shortener_shorten_operations_total",
        {"result": "created"},
    )
    before_reused = metric_value(
        URL_SHORTEN_OPERATIONS_TOTAL,
        "url_shortener_shorten_operations_total",
        {"result": "reused"},
    )
    before_resolved = metric_value(
        URL_EXPAND_OPERATIONS_TOTAL,
        "url_shortener_expand_operations_total",
        {"result": "resolved"},
    )
    before_not_found = metric_value(
        URL_EXPAND_OPERATIONS_TOTAL,
        "url_shortener_expand_operations_total",
        {"result": "not_found"},
    )
    before_expired = metric_value(
        URL_EXPIRE_OPERATIONS_TOTAL,
        "url_shortener_expire_operations_total",
        {"result": "expired"},
    )
    before_expire_not_found = metric_value(
        URL_EXPIRE_OPERATIONS_TOTAL,
        "url_shortener_expire_operations_total",
        {"result": "not_found"},
    )

    assert auth_service.authenticate("admin", "admin123") is not None
    assert auth_service.authenticate("admin", "wrong") is None

    first = await url_service.shorten("https://example.com/path?q=1")
    second = await url_service.shorten("https://example.com/path?q=1")
    resolved = await url_service.expand(first.code)
    missing = await url_service.expand("missing")
    expired = await url_service.expire_url(second.code)
    missing_expire = await url_service.expire_url("missing")

    assert resolved.original_url == "https://example.com/path?q=1"
    assert missing.original_url is None
    assert expired is not None
    assert missing_expire is None
    assert metric_value(
        AUTH_LOGIN_ATTEMPTS_TOTAL,
        "url_shortener_auth_login_attempts_total",
        {"result": "success"},
    ) == before_auth_success + 1
    assert metric_value(
        AUTH_LOGIN_ATTEMPTS_TOTAL,
        "url_shortener_auth_login_attempts_total",
        {"result": "invalid_password"},
    ) == before_auth_invalid_password + 1
    assert metric_value(
        URL_SHORTEN_OPERATIONS_TOTAL,
        "url_shortener_shorten_operations_total",
        {"result": "created"},
    ) == before_created + 1
    assert metric_value(
        URL_SHORTEN_OPERATIONS_TOTAL,
        "url_shortener_shorten_operations_total",
        {"result": "reused"},
    ) == before_reused + 1
    assert metric_value(
        URL_EXPAND_OPERATIONS_TOTAL,
        "url_shortener_expand_operations_total",
        {"result": "resolved"},
    ) == before_resolved + 1
    assert metric_value(
        URL_EXPAND_OPERATIONS_TOTAL,
        "url_shortener_expand_operations_total",
        {"result": "not_found"},
    ) == before_not_found + 1
    assert metric_value(
        URL_EXPIRE_OPERATIONS_TOTAL,
        "url_shortener_expire_operations_total",
        {"result": "expired"},
    ) == before_expired + 1
    assert metric_value(
        URL_EXPIRE_OPERATIONS_TOTAL,
        "url_shortener_expire_operations_total",
        {"result": "not_found"},
    ) == before_expire_not_found + 1


@pytest.mark.asyncio
async def test_metrics_endpoint_exposes_prometheus_data(settings) -> None:
    app.dependency_overrides[get_auth_service] = lambda: StubAuthService(settings)
    app.dependency_overrides[get_user_repository] = lambda: None
    login_count_before = metric_value(
        HTTP_REQUESTS_TOTAL,
        "url_shortener_http_requests_total",
        {"method": "POST", "route": "/api/v1/auth/login", "status_code": "200"},
    )

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            login_response = await client.post(
                "/api/v1/auth/login",
                json={"username": settings.env.admin_username, "password": settings.env.admin_password},
            )
            metrics_response = await client.get("/metrics")
    finally:
        app.dependency_overrides.clear()

    assert login_response.status_code == 200
    assert metrics_response.status_code == 200
    assert "url_shortener_http_requests_total" in metrics_response.text
    assert "url_shortener_http_request_duration_seconds" in metrics_response.text
    assert "url_shortener_auth_login_attempts_total" in metrics_response.text
    assert metric_value(
        HTTP_REQUESTS_TOTAL,
        "url_shortener_http_requests_total",
        {"method": "POST", "route": "/api/v1/auth/login", "status_code": "200"},
    ) == login_count_before + 1


@pytest.mark.asyncio
async def test_unhandled_errors_are_logged_and_counted(caplog) -> None:
    app.dependency_overrides[get_url_write_service] = lambda: FailingUrlService()
    before_exceptions = metric_value(
        HTTP_EXCEPTIONS_TOTAL,
        "url_shortener_http_exceptions_total",
        {"method": "POST", "route": "/api/v1/urls/shorten", "exception_type": "RuntimeError"},
    )
    before_failed_requests = metric_value(
        HTTP_REQUESTS_TOTAL,
        "url_shortener_http_requests_total",
        {"method": "POST", "route": "/api/v1/urls/shorten", "status_code": "500"},
    )

    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        caplog.set_level(logging.ERROR)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.post("/api/v1/urls/shorten", json={"url": "https://example.com/path"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 500
    assert "Unhandled request error" in caplog.text
    assert metric_value(
        HTTP_EXCEPTIONS_TOTAL,
        "url_shortener_http_exceptions_total",
        {"method": "POST", "route": "/api/v1/urls/shorten", "exception_type": "RuntimeError"},
    ) == before_exceptions + 1
    assert metric_value(
        HTTP_REQUESTS_TOTAL,
        "url_shortener_http_requests_total",
        {"method": "POST", "route": "/api/v1/urls/shorten", "status_code": "500"},
    ) == before_failed_requests + 1


