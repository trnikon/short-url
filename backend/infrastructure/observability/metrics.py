from __future__ import annotations

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

from backend.config.settings import get_settings


settings = get_settings()

HTTP_REQUESTS_TOTAL = Counter(
    "url_shortener_http_requests_total",
    "Total HTTP requests handled by the application.",
    labelnames=("method", "route", "status_code"),
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "url_shortener_http_request_duration_seconds",
    "HTTP request latency in seconds.",
    labelnames=("method", "route"),
    buckets=tuple(settings.observability.request_duration_buckets),
)
HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "url_shortener_http_requests_in_progress",
    "Number of HTTP requests currently being processed.",
)
HTTP_EXCEPTIONS_TOTAL = Counter(
    "url_shortener_http_exceptions_total",
    "Unhandled HTTP exceptions raised by the application.",
    labelnames=("method", "route", "exception_type"),
)
AUTH_LOGIN_ATTEMPTS_TOTAL = Counter(
    "url_shortener_auth_login_attempts_total",
    "Authentication attempts for the admin login endpoint.",
    labelnames=("result",),
)
URL_SHORTEN_OPERATIONS_TOTAL = Counter(
    "url_shortener_shorten_operations_total",
    "Shorten operations executed by the service layer.",
    labelnames=("result",),
)
URL_EXPAND_OPERATIONS_TOTAL = Counter(
    "url_shortener_expand_operations_total",
    "Expand operations executed by the service layer.",
    labelnames=("result",),
)
URL_EXPIRE_OPERATIONS_TOTAL = Counter(
    "url_shortener_expire_operations_total",
    "Expire operations executed by the service layer.",
    labelnames=("result",),
)
DB_SESSIONS_TOTAL = Counter(
    "url_shortener_db_sessions_total",
    "Database sessions opened by the application.",
)
DB_COMMITS_TOTAL = Counter(
    "url_shortener_db_commits_total",
    "Successful database commits.",
)
DB_ROLLBACKS_TOTAL = Counter(
    "url_shortener_db_rollbacks_total",
    "Database rollbacks triggered by application errors.",
)

REPLICA_QUERIES_TOTAL = Counter(
    "url_shortener_replica_queries_total",
    "Read queries routed to replica vs primary fallback.",
    labelnames=("target",),
)

ANALYTICS_EVENTS_TOTAL = Counter(
    "url_shortener_analytics_events_total",
    "Analytics events emitted by the application.",
    labelnames=("event_type",),
)

ANALYTICS_QUEUE_SIZE = Gauge(
    "url_shortener_analytics_queue_size",
    "Current number of analytics events waiting in the Redis queue.",
)

SHARD_OPERATIONS_TOTAL = Counter(
    "url_shortener_shard_operations_total",
    "Database operations broken down by shard and type.",
    labelnames=("shard_id", "operation"),
)


def metrics_response() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST


def route_label(path_template: str | None, fallback_path: str) -> str:
    return path_template or fallback_path

