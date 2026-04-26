from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from backend.application.security import AuthService
from backend.application.services import UrlService
from backend.config.settings import get_settings
from backend.infrastructure.cache.client import get_redis
from backend.infrastructure.cache.url_cache import UrlCache
from backend.infrastructure.db.repository import UrlRepository
from backend.infrastructure.db.session import get_db_session
from backend.infrastructure.observability.logging import get_logger


logger = get_logger(__name__)


def get_url_cache() -> UrlCache | None:
    """Return a UrlCache backed by the module-level Redis client, or None."""
    redis = get_redis()
    if redis is None:
        return None
    return UrlCache(redis)


def get_url_service(
    session: AsyncSession = Depends(get_db_session),
    cache: UrlCache | None = Depends(get_url_cache),
) -> UrlService:
    settings = get_settings()
    repository = UrlRepository(session)
    return UrlService(settings=settings, repository=repository, cache=cache)


def get_auth_service() -> AuthService:
    return AuthService(get_settings())


security_scheme = HTTPBearer(auto_error=False)


def get_current_admin(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
    auth_service: AuthService = Depends(get_auth_service),
) -> dict:
    header_token = credentials.credentials if credentials is not None else None
    cookie_token = request.cookies.get(auth_service.settings.security.auth_cookie_name)
    token = header_token or cookie_token

    if token is None:
        logger.warning("Admin endpoint access rejected: missing token")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")

    normalized_token = str(token)

    try:
        payload = auth_service.verify_token(normalized_token)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Admin endpoint access rejected: invalid token")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc

    if payload.get("role") != "admin":
        logger.warning("Admin endpoint access rejected: invalid role")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return payload

