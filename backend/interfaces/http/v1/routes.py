from __future__ import annotations

from typing import Literal, cast
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from backend.application.security import AuthService
from backend.application.services import UrlService
from backend.application.user_service import UserService
from backend.application.analytics_service import AnalyticsService
from backend.config.settings import get_settings
from backend.infrastructure.db.user_repository import UserRepository
from backend.infrastructure.rate_limiting.distributed_limiter import DistributedRateLimiter
from backend.interfaces.http.schemas import ExpandResponse, LoginRequest, LoginResponse, ShortenRequest, UrlResponse
from backend.interfaces.http.v1.dependencies import (
    get_auth_service,
    get_current_user,
    get_current_user_optional,
    get_rate_limiter,
    get_url_service,
    get_url_read_service,
    get_url_write_service,
    get_user_repository,
    get_user_service,
    get_analytics_service,
    require_role,
)
from backend.infrastructure.observability.logging import get_logger

settings = get_settings()
logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1", tags=["v1"])


# ============================================================================
# Auth Endpoints
# ============================================================================


@router.post("/auth/login", response_model=LoginResponse)
async def login_v1(
    request: Request,
    payload: LoginRequest,
    response: Response,
    user_repo: UserRepository = Depends(get_user_repository),
    auth_service: AuthService = Depends(get_auth_service),
    rate_limiter: DistributedRateLimiter = Depends(get_rate_limiter),
) -> LoginResponse:
    """
    Authenticate user and return session token.
    Rate limited to prevent brute force attacks.
    """
    client_id = request.client.host if request.client else "unknown"

    # Rate limiting
    allowed = await rate_limiter.is_allowed(client_id, "/api/v1/auth/login", settings.rate_limit.login)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later."
        )

    token = await auth_service.authenticate_with_repository(
        payload.username, payload.password, user_repo
    )
    if token is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    # Set session cookie
    response.set_cookie(
        key=settings.auth.cookie_name,
        value=token,
        httponly=True,
        secure=settings.auth.cookie_secure,
        samesite=cast(Literal["lax", "strict", "none"], settings.auth.cookie_samesite),
        max_age=settings.auth.cookie_max_age_seconds,
        path="/",
    )
    return LoginResponse(access_token=token)


@router.post("/auth/logout")
async def logout_v1(response: Response) -> dict[str, str]:
    """Logout and clear session cookie."""
    response.delete_cookie(key=settings.auth.cookie_name, path="/")
    return {"message": "Logged out."}


@router.post("/auth/register", response_model=dict)
async def register_v1(
    request: Request,
    payload: dict,  # username, password
    user_repo: UserRepository = Depends(get_user_repository),
    auth_service: AuthService = Depends(get_auth_service),
    user_service: UserService = Depends(get_user_service),
    rate_limiter: DistributedRateLimiter = Depends(get_rate_limiter),
) -> dict:
    """
    Register a new user account.
    Rate limited to prevent spam.
    """
    client_id = request.client.host if request.client else "unknown"

    # Rate limiting
    allowed = await rate_limiter.is_allowed(client_id, "/api/v1/auth/register", settings.rate_limit.register)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Try again later."
        )

    username = payload.get("username", "").strip()
    password = payload.get("password", "").strip()

    if not username or len(username) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Username must be at least 3 characters"
        )

    if not password or len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must be at least 8 characters"
        )

    try:
        user = await user_service.create_user(username, password, role="user", repository=user_repo)
        logger.info("New user registered", extra={"username": username})
        return {"id": user.id, "username": user.username, "role": user.role, "message": "User created"}
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc)
        ) from exc


# ============================================================================
# URL Endpoints
# ============================================================================


@router.post("/urls/shorten", response_model=UrlResponse)
async def shorten_v1(
    request: Request,
    payload: ShortenRequest,
    service: UrlService = Depends(get_url_write_service),   # Phase 3: write engine
    user: dict | None = Depends(get_current_user_optional),
    rate_limiter: DistributedRateLimiter = Depends(get_rate_limiter),
) -> UrlResponse:
    """
    Shorten a URL. Role-based rate limiting applies.
    """
    client_id = request.client.host if request.client else "unknown"
    user_id = user.get("sub") if user else client_id
    user_role = user.get("role", "anonymous") if user else "anonymous"

    # Determine rate limit based on role
    limit_map = {
        "admin": settings.rate_limit.shorten_admin,
        "user": settings.rate_limit.shorten_user,
        "anonymous": settings.rate_limit.shorten_anonymous,
    }
    limit_str = limit_map.get(user_role, settings.rate_limit.shorten_anonymous)

    # Rate limiting
    allowed = await rate_limiter.is_allowed(user_id, "/api/v1/urls/shorten", limit_str)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit ({limit_str}) exceeded"
        )

    try:
        result = await service.shorten(str(payload.url))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return UrlResponse(**result.__dict__)


@router.get("/urls/expand/{code}", response_model=ExpandResponse)
async def expand_v1(
    code: str,
    request: Request,
    service: UrlService = Depends(get_url_read_service),     # Phase 3: read replica
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> ExpandResponse:
    """
    Expand a short URL. No rate limiting (read operation).
    Tracks analytics event for successful expansions.
    """
    result = await service.expand(code)
    if not result.found or result.expired:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result.message)

    # Track analytics event
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    referrer = request.headers.get("referer")
    
    await analytics_service.track_expand_event(
        url_code=code,
        referrer=referrer,
        user_agent=user_agent,
        ip_address=client_ip,
    )

    return ExpandResponse(original_url=result.original_url or "", message=result.message)


@router.get("/urls", response_model=list[UrlResponse])
async def list_urls_v1(
    service: UrlService = Depends(get_url_read_service),     # Phase 3: read replica
    user: dict = Depends(require_role("admin")),
) -> list[UrlResponse]:
    """
    List all URLs. Admin only.
    """
    rows = await service.list_urls()
    return [UrlResponse(**row.__dict__) for row in rows]


@router.delete("/urls/{code}", response_model=UrlResponse)
async def expire_url_v1(
    code: str,
    service: UrlService = Depends(get_url_write_service),   # Phase 3: write engine
    user: dict = Depends(require_role("admin")),
) -> UrlResponse:
    """
    Manually expire a short URL. Admin only.
    """
    result = await service.expire_url(code)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found.")
    return UrlResponse(**result.__dict__)


# ============================================================================
# User Management Endpoints
# ============================================================================


@router.get("/users", response_model=list[dict])
async def list_users_v1(
    user_service: UserService = Depends(get_user_service),
    user_repo: UserRepository = Depends(get_user_repository),
    admin_user: dict = Depends(require_role("admin")),
) -> list[dict]:
    """
    List all users. Admin only.
    """
    users = await user_service.list_users(repository=user_repo)
    return [{"id": u.id, "username": u.username, "role": u.role, "created_at": u.created_at.isoformat()} for u in users]


@router.post("/users", response_model=dict)
async def create_user_v1(
    payload: dict,  # username, password, role
    user_service: UserService = Depends(get_user_service),
    user_repo: UserRepository = Depends(get_user_repository),
    admin_user: dict = Depends(require_role("admin")),
) -> dict:
    """
    Create a new user. Admin only.
    """
    username = payload.get("username", "").strip()
    password = payload.get("password", "").strip()
    role = payload.get("role", "user").strip()

    if role not in ("admin", "user"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Role must be 'admin' or 'user'"
        )

    if not username or len(username) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Username must be at least 3 characters"
        )

    if not password or len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must be at least 8 characters"
        )

    try:
        user = await user_service.create_user(username, password, role=role, repository=user_repo)
        logger.info("User created by admin", extra={"username": username, "role": role})
        return {"id": user.id, "username": user.username, "role": user.role, "message": "User created"}
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc)
        ) from exc


@router.delete("/users/{user_id}", response_model=dict)
async def delete_user_v1(
    user_id: str,
    user_service: UserService = Depends(get_user_service),
    user_repo: UserRepository = Depends(get_user_repository),
    admin_user: dict = Depends(require_role("admin")),
) -> dict:
    """
    Delete a user. Admin only.
    """
    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    success = await user_service.delete_user(user.username, repository=user_repo)
    if success:
        logger.info("User deleted by admin", extra={"user_id": user_id, "username": user.username})
        return {"message": f"User {user.username} deleted"}

    raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to delete user")


# ============================================================================
# Phase 3: Observability & Health Endpoints
# ============================================================================


@router.get("/health", include_in_schema=True)
async def health_v1() -> dict:
    """
    Detailed health check including replica & shard information.
    Returns status of primary DB, replicas, Redis, and current shard topology.
    """
    from backend.infrastructure.db.shard_router import get_shard_router
    from backend.infrastructure.cache.client import get_redis, get_event_queue
    from sqlalchemy import text
    from backend.infrastructure.db.session import WriteSessionLocal, _replica_session_factories

    errors: list[str] = []

    # Primary DB check
    try:
        async with WriteSessionLocal() as s:
            await s.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"primary_db: {exc}")

    # Replica checks
    replica_statuses = []
    for i, factory in enumerate(_replica_session_factories):
        try:
            async with factory() as s:
                await s.execute(text("SELECT 1"))
            replica_statuses.append({"replica": i, "status": "ok"})
        except Exception as exc:  # noqa: BLE001
            errors.append(f"replica_{i}: {exc}")
            replica_statuses.append({"replica": i, "status": "error", "detail": str(exc)})

    # Redis check
    redis = get_redis()
    redis_ok = False
    if redis:
        try:
            await redis.ping()
            redis_ok = True
        except Exception as exc:  # noqa: BLE001
            errors.append(f"redis: {exc}")

    # Queue size (non-blocking)
    queue_size: int | None = None
    eq = get_event_queue()
    if eq:
        try:
            queue_size = await eq.queue_size()
        except Exception:  # noqa: BLE001
            pass

    # Shard topology
    router = get_shard_router()
    shard_info = router.shard_info()

    response = {
        "status": "unhealthy" if errors else "ok",
        "primary_db": "error" if any("primary_db" in e for e in errors) else "ok",
        "replicas": replica_statuses,
        "redis": redis_ok,
        "analytics_queue_size": queue_size,
        "shards": shard_info,
    }
    if errors:
        response["errors"] = errors
    return response


@router.get("/shards", response_model=list[dict])
async def shard_info_v1(
    admin_user: dict = Depends(require_role("admin")),
) -> list[dict]:
    """Return the current shard topology. Admin only."""
    from backend.infrastructure.db.shard_router import get_shard_router
    return get_shard_router().shard_info()



