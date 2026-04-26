from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from redis.asyncio import Redis

from backend.config.settings import RateLimitConfig
from backend.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


class DistributedRateLimiter:
    """
    Redis-backed distributed rate limiter using sliding window counter.

    Suitable for multi-replica deployments where all instances need to share
    rate limit counters per user/endpoint combination.
    """

    def __init__(self, redis_client: Redis | None, config: RateLimitConfig) -> None:
        """
        Initialize the distributed rate limiter.

        Args:
            redis_client: Redis async client. If None, rate limiting is disabled.
            config: RateLimitConfig with per-role/endpoint limits.
        """
        self.redis = redis_client
        self.config = config

    @staticmethod
    def _parse_rate_limit(limit_str: str) -> tuple[int, int] | None:
        """
        Parse rate limit string like '10/minute', '100/hour', 'unlimited'.

        Returns:
            Tuple of (requests, seconds) or None if unlimited.
        """
        if limit_str == "unlimited":
            return None

        if "/" not in limit_str:
            logger.warning(f"Invalid rate limit format: {limit_str}")
            return None

        try:
            count_str, period_str = limit_str.split("/")
            count = int(count_str)

            period_map = {
                "second": 1,
                "minute": 60,
                "hour": 3600,
                "day": 86400,
            }
            seconds = period_map.get(period_str, 60)  # Default to minute
            return (count, seconds)
        except (ValueError, AttributeError):
            logger.warning(f"Failed to parse rate limit: {limit_str}")
            return None

    def _redis_key(self, identifier: str, endpoint: str) -> str:
        """Generate Redis key for rate limit tracking."""
        return f"ratelimit:{identifier}:{endpoint}"

    async def is_allowed(
        self,
        identifier: str,
        endpoint: str,
        limit_str: str,
    ) -> bool:
        """
        Check if a request is allowed under the rate limit.

        Uses sliding window counter: increments a counter with TTL equal to the
        window. If counter exceeds limit within that window, deny.

        Args:
            identifier: User ID, username, or IP address (uniquely identifies requester)
            endpoint: API endpoint path (e.g., '/api/v1/urls/shorten')
            limit_str: Rate limit string like '10/minute' or 'unlimited'

        Returns:
            True if request is allowed, False if rate limited.
        """
        # If no Redis or unlimited rate limit, allow
        if self.redis is None or limit_str == "unlimited":
            return True

        parsed = self._parse_rate_limit(limit_str)
        if parsed is None:
            # Unparseable limit defaults to allow
            return True

        max_requests, window_seconds = parsed

        key = self._redis_key(identifier, endpoint)

        try:
            # Atomic: check current count and increment
            current_count = await self.redis.incr(key)

            # Set expiry on first request (sliding window)
            if current_count == 1:
                await self.redis.expire(key, window_seconds)

            # Check if we've exceeded the limit
            if current_count > max_requests:
                logger.debug(
                    f"Rate limit exceeded for {identifier} on {endpoint}: "
                    f"{current_count}/{max_requests} in {window_seconds}s"
                )
                return False

            return True
        except Exception as exc:  # noqa: BLE001
            # If Redis fails, fail open (allow request) to maintain availability
            logger.error(f"Rate limiter error: {exc}", extra={"endpoint": endpoint})
            return True

    async def get_remaining(
        self,
        identifier: str,
        endpoint: str,
        limit_str: str,
    ) -> int | None:
        """
        Get remaining requests for an identifier/endpoint.

        Returns:
            Remaining request count, or None if unlimited.
        """
        if self.redis is None or limit_str == "unlimited":
            return None

        parsed = self._parse_rate_limit(limit_str)
        if parsed is None:
            return None

        max_requests, _ = parsed

        key = self._redis_key(identifier, endpoint)

        try:
            current_count = await self.redis.get(key)
            if current_count is None:
                return max_requests
            current = int(current_count)
            return max(0, max_requests - current)
        except Exception as exc:  # noqa: BLE001
            logger.error(f"Rate limiter read error: {exc}")
            return None

    async def reset(self, identifier: str, endpoint: str) -> None:
        """Reset rate limit counter for an identifier/endpoint."""
        if self.redis is None:
            return

        key = self._redis_key(identifier, endpoint)
        try:
            await self.redis.delete(key)
        except Exception as exc:  # noqa: BLE001
            logger.error(f"Rate limiter reset error: {exc}")

