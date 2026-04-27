from __future__ import annotations

from contextlib import asynccontextmanager
from time import perf_counter
from typing import Literal, cast

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from backend.application.security import AuthService
from backend.application.security import warn_if_using_insecure_defaults
from backend.application.services import UrlService
from backend.config.settings import get_settings
from backend.infrastructure.db.session import init_db
from backend.infrastructure.observability.logging import configure_logging, get_logger
from backend.infrastructure.observability.metrics import (
    HTTP_EXCEPTIONS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_IN_PROGRESS,
    HTTP_REQUESTS_TOTAL,
    metrics_response,
    route_label,
)
from backend.interfaces.http.dependencies import get_auth_service, get_current_admin, get_url_service
from backend.interfaces.http.schemas import ExpandResponse, LoginRequest, LoginResponse, ShortenRequest, UrlResponse

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)
limiter = Limiter(key_func=get_remote_address)
API_V1_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await on_startup()
    yield


app = FastAPI(title=settings.app.name, lifespan=lifespan)
api_v1 = APIRouter(prefix=API_V1_PREFIX)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
app.add_middleware(
    CORSMiddleware,  # type: ignore[arg-type]
    allow_origins=settings.cors.allow_origins,
    allow_credentials=settings.cors.allow_credentials,
    allow_methods=settings.cors.allow_methods,
    allow_headers=settings.cors.allow_headers,
)
app.add_middleware(SlowAPIMiddleware)


@app.middleware("http")
async def collect_http_metrics(request, call_next):
    start_time = perf_counter()
    HTTP_REQUESTS_IN_PROGRESS.inc()
    try:
        response = await call_next(request)
    except Exception as exc:  # noqa: BLE001
        route = route_label(getattr(request.scope.get("route"), "path", None), request.url.path)
        duration = perf_counter() - start_time
        HTTP_EXCEPTIONS_TOTAL.labels(method=request.method, route=route, exception_type=type(exc).__name__).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(method=request.method, route=route).observe(duration)
        HTTP_REQUESTS_TOTAL.labels(method=request.method, route=route, status_code="500").inc()
        logger.exception("Unhandled request error", extra={"method": request.method, "path": request.url.path})
        raise
    finally:
        HTTP_REQUESTS_IN_PROGRESS.dec()

    route = route_label(getattr(request.scope.get("route"), "path", None), request.url.path)
    duration = perf_counter() - start_time
    HTTP_REQUEST_DURATION_SECONDS.labels(method=request.method, route=route).observe(duration)
    HTTP_REQUESTS_TOTAL.labels(method=request.method, route=route, status_code=str(response.status_code)).inc()
    return response


async def on_startup() -> None:
    logger.info("Starting application and initializing database schema")
    warn_if_using_insecure_defaults(settings)
    await init_db()


@app.get(settings.observability.metrics_path, include_in_schema=False)
async def prometheus_metrics() -> Response:
    if not settings.observability.metrics_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Metrics are disabled")

    payload, content_type = metrics_response()
    return Response(content=payload, media_type=content_type)


@api_v1.post("/auth/logout")
async def logout(response: Response) -> dict[str, str]:
    response.delete_cookie(key=settings.security.auth_cookie_name, path="/")
    return {"message": "Logged out."}


@api_v1.post("/auth/login", response_model=LoginResponse)
@limiter.limit(settings.rate_limit.login)
async def login(request: Request, payload: LoginRequest, response: Response, auth_service: AuthService = Depends(get_auth_service)) -> LoginResponse:
    token = auth_service.authenticate(payload.username, payload.password)
    if token is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    response.set_cookie(
        key=settings.security.auth_cookie_name,
        value=token,
        httponly=True,
        secure=settings.security.auth_cookie_secure,
        samesite=cast(Literal["lax", "strict", "none"], settings.security.auth_cookie_samesite),
        max_age=settings.security.auth_cookie_max_age_seconds,
        path="/",
    )
    return LoginResponse(access_token=token)


@api_v1.post("/shorten", response_model=UrlResponse)
@limiter.limit(settings.rate_limit.shorten)
async def shorten(request: Request, payload: ShortenRequest, service: UrlService = Depends(get_url_service)) -> UrlResponse:
    try:
        result = await service.shorten(str(payload.url))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return UrlResponse(**result.__dict__)


@api_v1.get("/expand/{code}", response_model=ExpandResponse)
async def expand(code: str, service: UrlService = Depends(get_url_service)) -> ExpandResponse:
    result = await service.expand(code)
    if not result.found or result.expired:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result.message)

    return ExpandResponse(original_url=result.original_url or "", message=result.message)


@api_v1.get("/urls", response_model=list[UrlResponse], dependencies=[Depends(get_current_admin)])
async def list_urls(service: UrlService = Depends(get_url_service)) -> list[UrlResponse]:
    rows = await service.list_urls()
    return [UrlResponse(**row.__dict__) for row in rows]


@api_v1.delete("/urls/{code}", response_model=UrlResponse, dependencies=[Depends(get_current_admin)])
async def expire_url(code: str, service: UrlService = Depends(get_url_service)) -> UrlResponse:
    result = await service.expire_url(code)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found.")
    return UrlResponse(**result.__dict__)


@app.get("/{code}", include_in_schema=False)
async def redirect_short_url(code: str, service: UrlService = Depends(get_url_service)) -> Response:
    """Public endpoint to redirect shortened URLs to original URLs."""
    result = await service.expand(code)
    if not result.found or result.expired:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result.message)

    return RedirectResponse(url=result.original_url, status_code=status.HTTP_302_FOUND)


app.include_router(api_v1)


