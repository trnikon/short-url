from __future__ import annotations

import redis.asyncio as aioredis
from redis.asyncio import Redis

from backend.config.settings import get_settings
from backend.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

_client: Redis | None = None
_event_queue = None  # type: ignore[assignment]


def _make_client() -> Redis | None:
    settings = get_settings()
    if not settings.env.redis_url:
        return None
    return aioredis.from_url(
        settings.env.redis_url,
        encoding="utf-8",
        decode_responses=True,
    )


def get_redis() -> Redis | None:
    """Return the module-level Redis client, or None when Redis is not configured."""
    return _client


def get_event_queue():
    """Return the module-level event queue, or None when Redis is not configured."""
    return _event_queue


def init_redis() -> None:
    """Create the module-level client from settings. Called during application startup."""
    global _client, _event_queue
    _client = _make_client()
    if _client is not None:
        logger.info("Redis client initialised", extra={"redis_url": get_settings().env.redis_url})
        # Initialize event queue (import here to avoid circular imports)
        from backend.infrastructure.queue.event_queue import EventQueue
        _event_queue = EventQueue(_client, queue_name="analytics_events")
        logger.info("Event queue initialised")
    else:
        logger.info("Redis not configured – caching, shared rate-limiting and event queue disabled")


async def close_redis() -> None:
    """Close the Redis connection gracefully. Called during application shutdown."""
    global _client, _event_queue
    if _client is not None:
        await _client.aclose()
        _client = None
        _event_queue = None
        logger.info("Redis client closed")



