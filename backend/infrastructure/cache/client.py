from __future__ import annotations

import redis.asyncio as aioredis
from redis.asyncio import Redis

from backend.config.settings import get_settings
from backend.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

_client: Redis | None = None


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


def init_redis() -> None:
    """Create the module-level client from settings. Called during application startup."""
    global _client
    _client = _make_client()
    if _client is not None:
        logger.info("Redis client initialised", extra={"redis_url": get_settings().env.redis_url})
    else:
        logger.info("Redis not configured – caching and shared rate-limiting disabled")


async def close_redis() -> None:
    """Close the Redis connection gracefully. Called during application shutdown."""
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None
        logger.info("Redis client closed")

