from __future__ import annotations

import jwt

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config.settings import get_settings
from backend.application.security import AuthService
from backend.application.user_service import UserService
from backend.application.analytics_service import AnalyticsService
from backend.infrastructure.db.session import get_read_session, get_write_session
from backend.infrastructure.db.user_repository import UserRepository
from backend.infrastructure.db.shard_router import get_shard_router
from backend.infrastructure.cache.client import get_redis, get_event_queue
from backend.infrastructure.rate_limiting.distributed_limiter import DistributedRateLimiter

settings = get_settings()


# ============================================================================
# Rate Limiter & Shard Router
# ============================================================================


async def get_rate_limiter() -> DistributedRateLimiter:
    redis = get_redis()
    return DistributedRateLimiter(redis, settings.rate_limit)


def get_url_shard_router():
    return get_shard_router()



# ============================================================================
# URL Service dependencies (read vs write)
# ============================================================================


def _build_url_service(session: AsyncSession):
    from backend.application.services import UrlService
    from backend.infrastructure.cache.url_cache import UrlCache
    from backend.infrastructure.db.repository import UrlRepository
    redis = get_redis()
    cache = UrlCache(redis) if redis else None
    return UrlService(settings=settings, repository=UrlRepository(session), cache=cache)


def get_url_service(session: AsyncSession = Depends(get_write_session)):
    """URL service on the write engine."""
    return _build_url_service(session)


def get_url_read_service(session: AsyncSession = Depends(get_read_session)):
    """URL service on a read-replica session (expand & list queries)."""
    return _build_url_service(session)


def get_url_write_service(session: AsyncSession = Depends(get_write_session)):
    """URL service on the primary (write) session."""
    return _build_url_service(session)


# ============================================================================
# User/Auth Dependencies
# ============================================================================


async def get_user_repository(session: AsyncSession = Depends(get_write_session)) -> UserRepository:
    return UserRepository(session)


async def get_auth_service() -> AuthService:
    return AuthService(settings)


async def get_user_service(auth_service: AuthService = Depends(get_auth_service)) -> UserService:
    return UserService(auth_service)


async def get_analytics_service() -> AnalyticsService:
    event_queue = get_event_queue()
    return AnalyticsService(event_queue)


# ============================================================================
# Authentication helpers
# ============================================================================


async def get_current_user_optional(request: Request) -> dict | None:
    token = request.cookies.get(settings.auth.cookie_name)
    if token is None:
        return None
    try:
        return AuthService(settings).verify_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")


async def get_current_user(user: dict | None = Depends(get_current_user_optional)) -> dict:
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return user


def require_role(*allowed_roles: str):
    """Dependency factory for role-based access control."""
    async def check_role(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.get('role')}' not authorized for this endpoint",
            )
        return user
    return check_role
