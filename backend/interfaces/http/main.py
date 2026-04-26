from __future__ import annotations

from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import Depends, FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.application.security import warn_if_using_insecure_defaults
from backend.config.settings import get_settings
from backend.infrastructure.cache.client import close_redis, get_redis, init_redis
from backend.infrastructure.db.session import get_write_session, init_db
from backend.infrastructure.observability.logging import configure_logging, get_logger
from backend.infrastructure.observability.metrics import (
    HTTP_EXCEPTIONS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_IN_PROGRESS,
    HTTP_REQUESTS_TOTAL,
    metrics_response,
    route_label,
)
from backend.interfaces.http.v1.routes import router as v1_router

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await on_startup()
    yield
    await on_shutdown()


app = FastAPI(title=settings.app.name, lifespan=lifespan)
app.include_router(v1_router)
app.add_middleware(
    CORSMiddleware,  # type: ignore[arg-type]
    allow_origins=settings.cors.allow_origins,
    allow_credentials=settings.cors.allow_credentials,
    allow_methods=settings.cors.allow_methods,
    allow_headers=settings.cors.allow_headers,
)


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
    init_redis()


async def on_shutdown() -> None:
    logger.info("Shutting down – closing Redis client")
    await close_redis()


@app.get("/healthz", include_in_schema=False)
async def healthz(session: AsyncSession = Depends(get_write_session)) -> dict:
    """Liveness / readiness probe.  Returns 200 when DB and Redis are reachable."""
    errors: list[str] = []

    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"database: {exc}")

    redis = get_redis()
    if redis is not None:
        try:
            await redis.ping()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"redis: {exc}")

    if errors:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "unhealthy", "errors": errors},
        )

    return {"status": "ok", "redis": redis is not None}


@app.get(settings.observability.metrics_path, include_in_schema=False)
async def prometheus_metrics() -> Response:
    if not settings.observability.metrics_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Metrics are disabled")

    payload, content_type = metrics_response()
    return Response(content=payload, media_type=content_type)




