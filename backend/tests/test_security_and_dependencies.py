from __future__ import annotations

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from typing import cast

from backend.application.security import AuthService
from backend.application.services import UrlService
from backend.interfaces.http.dependencies import get_auth_service, get_current_admin, get_url_service
from backend.infrastructure.db.repository import UrlRepository


def make_request(cookies: dict[str, str] | None = None) -> Request:
    scope = {
        "type": "http",
        "headers": [],
        "method": "GET",
        "path": "/api/v1/urls",
        "client": ("127.0.0.1", 12345),
    }
    if cookies:
        cookie_header = "; ".join(f"{key}={value}" for key, value in cookies.items()).encode("latin-1")
        scope["headers"] = [(b"cookie", cookie_header)]
    return Request(scope)


def test_authenticate_returns_jwt_for_valid_admin(settings) -> None:
    service = AuthService(settings)

    token = service.authenticate("admin", "admin123")

    assert token is not None
    payload = service.verify_token(token)
    assert payload["sub"] == "admin"
    assert payload["role"] == "admin"


def test_authenticate_rejects_invalid_username(settings) -> None:
    service = AuthService(settings)

    assert service.authenticate("wrong", "admin123") is None


def test_authenticate_rejects_invalid_password(settings) -> None:
    service = AuthService(settings)

    assert service.authenticate("admin", "wrong") is None


def test_verify_token_raises_for_invalid_token(settings) -> None:
    service = AuthService(settings)

    with pytest.raises(jwt.InvalidTokenError):
        service.verify_token("bad-token")


def test_get_auth_service_uses_global_settings(monkeypatch, settings) -> None:
    monkeypatch.setattr("backend.interfaces.http.dependencies.get_settings", lambda: settings)

    service = get_auth_service()

    assert isinstance(service, AuthService)
    assert service.settings == settings


def test_get_url_service_builds_service_with_repository(monkeypatch, settings) -> None:
    monkeypatch.setattr("backend.interfaces.http.dependencies.get_settings", lambda: settings)
    session = cast(AsyncSession, object())

    service = get_url_service(session)

    assert isinstance(service, UrlService)
    assert service.settings == settings
    assert isinstance(service.repository, UrlRepository)
    assert service.repository.session is session


def test_get_current_admin_requires_token(settings) -> None:
    auth_service = AuthService(settings)

    with pytest.raises(HTTPException) as exc_info:
        get_current_admin(make_request(), None, auth_service)

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "Missing token"


def test_get_current_admin_rejects_invalid_token(settings) -> None:
    auth_service = AuthService(settings)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="bad-token")

    with pytest.raises(HTTPException) as exc_info:
        get_current_admin(make_request(), credentials, auth_service)

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "Invalid token"


def test_get_current_admin_rejects_non_admin_role(settings) -> None:
    token = jwt.encode(
        {"sub": "guest", "role": "viewer"},
        settings.env.jwt_secret_key,
        algorithm=settings.security.jwt_algorithm,
    )
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    auth_service = AuthService(settings)

    with pytest.raises(HTTPException) as exc_info:
        get_current_admin(make_request(), credentials, auth_service)

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Admin role required"


def test_get_current_admin_returns_payload_for_admin(settings) -> None:
    auth_service = AuthService(settings)
    token = auth_service.authenticate("admin", "admin123")
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token or "")

    payload = get_current_admin(make_request(), credentials, auth_service)

    assert payload["sub"] == "admin"
    assert payload["role"] == "admin"


def test_get_current_admin_accepts_cookie_token(settings) -> None:
    auth_service = AuthService(settings)
    token = auth_service.authenticate("admin", "admin123")

    payload = get_current_admin(make_request({settings.security.auth_cookie_name: token or ""}), None, auth_service)

    assert payload["sub"] == "admin"


