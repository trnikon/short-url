from __future__ import annotations

import json
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from redis.asyncio import Redis

from backend.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


class EventQueue:
    """
    Redis-backed event queue for async processing.

    Simple FIFO queue that stores JSON-serialized events.
    Used for analytics event processing, but extensible to other event types.
    """

    def __init__(self, redis_client: Redis | None, queue_name: str = "events") -> None:
        """
        Initialize the event queue.

        Args:
            redis_client: Redis async client. If None, events are discarded.
            queue_name: Name of the Redis queue key.
        """
        self.redis = redis_client
        self.queue_name = queue_name

    async def enqueue(self, event: dict[str, Any]) -> bool:
        """
        Enqueue an event for async processing.

        Args:
            event: Dictionary containing event data.

        Returns:
            True if enqueued successfully, False if Redis unavailable.
        """
        if self.redis is None:
            logger.warning(f"Event queue disabled (Redis unavailable): {event}")
            return False

        try:
            event_json = json.dumps(event)
            await self.redis.rpush(self.queue_name, event_json)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.error(f"Failed to enqueue event: {exc}", extra={"event": event})
            return False

    async def dequeue(self, timeout: int = 0) -> dict[str, Any] | None:
        """
        Dequeue an event for processing.

        Uses blocking LPOP with timeout for efficient polling.

        Args:
            timeout: Seconds to wait for event. 0 = non-blocking, -1 = wait indefinitely.

        Returns:
            Parsed event dict, or None if queue empty or Redis unavailable.
        """
        if self.redis is None:
            return None

        try:
            # Use BLPOP for blocking pop with timeout
            result = await self.redis.blpop(self.queue_name, timeout=timeout)
            if result is None:
                return None

            # result is tuple: (queue_name, event_json)
            _, event_json = result
            return json.loads(event_json)
        except Exception as exc:  # noqa: BLE001
            logger.error(f"Failed to dequeue event: {exc}")
            return None

    async def queue_size(self) -> int:
        """Get the current queue size."""
        if self.redis is None:
            return 0

        try:
            return await self.redis.llen(self.queue_name)
        except Exception as exc:  # noqa: BLE001
            logger.error(f"Failed to get queue size: {exc}")
            return 0

    async def clear(self) -> bool:
        """Clear all events from the queue."""
        if self.redis is None:
            return False

        try:
            await self.redis.delete(self.queue_name)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.error(f"Failed to clear queue: {exc}")
            return False

