from __future__ import annotations

from typing import TYPE_CHECKING
import jwt

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config.settings import get_settings
from backend.application.security import AuthService
from backend.application.user_service import UserService
from backend.application.analytics_service import AnalyticsService
from backend.infrastructure.db.session import get_db_session
from backend.infrastructure.db.user_repository import UserRepository
from backend.infrastructure.cache.client import get_redis, get_event_queue
from backend.infrastructure.rate_limiting.distributed_limiter import DistributedRateLimiter

if TYPE_CHECKING:
    from redis.asyncio import Redis


settings = get_settings()


# ============================================================================
# User/Auth Dependencies
# ============================================================================


async def get_rate_limiter() -> DistributedRateLimiter:
    """Get the distributed rate limiter."""
    redis = get_redis()
    return DistributedRateLimiter(redis, settings.rate_limit)


async def get_user_repository(session: AsyncSession = Depends(get_db_session)) -> UserRepository:
    """Get the user repository."""
    return UserRepository(session)


async def get_auth_service() -> AuthService:
    """Get the auth service."""
    return AuthService(settings)


async def get_user_service(auth_service: AuthService = Depends(get_auth_service)) -> UserService:
    """Get the user service."""
    return UserService(auth_service)


async def get_analytics_service() -> AnalyticsService:
    """Get the analytics service."""
    event_queue = get_event_queue()
    return AnalyticsService(event_queue)


async def get_current_user_optional(request: "Request") -> dict | None:
    """
    Extract user info from JWT token (if present).
    Returns None if no token, raises HTTPException if token is invalid.
    """
    from fastapi import Request

    cookie_name = settings.auth.cookie_name
    token = request.cookies.get(cookie_name)

    if token is None:
        return None

    try:
        auth_service = AuthService(settings)
        payload = auth_service.verify_token(token)
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")


async def get_current_user(user: dict | None = Depends(get_current_user_optional)) -> dict:
    """
    Require authentication. Raises HTTPException if not authenticated.
    """
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return user


def require_role(*allowed_roles: str):
    """
    Dependency factory that checks if user has one of the allowed roles.

    Usage:
        @app.get("/admin-only")
        async def admin_endpoint(user: dict = Depends(require_role("admin"))):
            ...
    """
    async def check_role(user: dict = Depends(get_current_user)) -> dict:
        user_role = user.get("role")
        if user_role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user_role}' not authorized for this endpoint"
            )
        return user
    return check_role

