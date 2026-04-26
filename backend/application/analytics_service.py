from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from backend.infrastructure.db.analytics_models import AnalyticsEventModel
from backend.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:
    from backend.infrastructure.db.analytics_repository import AnalyticsRepository
    from backend.infrastructure.queue.event_queue import EventQueue


logger = get_logger(__name__)


class AnalyticsService:
    """Service for analytics event tracking and processing."""

    def __init__(self, event_queue: EventQueue | None = None) -> None:
        """
        Initialize analytics service.

        Args:
            event_queue: Optional event queue for async processing.
                        If None, events are not tracked.
        """
        self.event_queue = event_queue

    async def track_expand_event(
        self,
        url_code: str,
        referrer: str | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
        country_code: str | None = None,
    ) -> bool:
        """
        Track a URL expansion (click) event.

        Enqueues event for async processing if queue available.

        Args:
            url_code: Short code of the expanded URL
            referrer: HTTP Referer header (nullable)
            user_agent: HTTP User-Agent header (nullable)
            ip_address: Client IP address (nullable, can be hashed)
            country_code: 2-letter country code from GeoIP (nullable)

        Returns:
            True if event tracked, False if queue unavailable.
        """
        if self.event_queue is None:
            logger.debug(f"Analytics disabled: expand event not tracked for {url_code}")
            return False

        event = {
            "event_type": "expand",
            "url_code": url_code,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "referrer": referrer,
            "user_agent": user_agent,
            "ip_address": ip_address,
            "country_code": country_code,
        }

        success = await self.event_queue.enqueue(event)
        if success:
            logger.debug(f"Analytics event queued: {url_code}")
        else:
            logger.warning(f"Failed to queue analytics event for {url_code}")

        return success

    async def track_shorten_event(
        self,
        url_code: str,
        user_id: str | None = None,
        ip_address: str | None = None,
    ) -> bool:
        """
        Track a URL shortening event.

        Args:
            url_code: Short code of the created URL
            user_id: ID of user who created the short URL
            ip_address: Client IP address

        Returns:
            True if event tracked, False if queue unavailable.
        """
        if self.event_queue is None:
            return False

        event = {
            "event_type": "shorten",
            "url_code": url_code,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "user_id": user_id,
            "ip_address": ip_address,
        }

        return await self.event_queue.enqueue(event)

    async def process_events(
        self,
        analytics_repo: AnalyticsRepository,
        batch_size: int = 100,
    ) -> int:
        """
        Process pending events from the queue.

        Called by worker process to drain queue and persist events to database.

        Args:
            analytics_repo: Repository to persist events
            batch_size: Max events to process per call

        Returns:
            Number of events processed.
        """
        if self.event_queue is None:
            return 0

        processed = 0
        for _ in range(batch_size):
            event_dict = await self.event_queue.dequeue(timeout=0)
            if event_dict is None:
                break

            try:
                # Parse ISO timestamp back to datetime
                timestamp = datetime.fromisoformat(event_dict["timestamp"])

                event = AnalyticsEventModel(
                    url_code=event_dict["url_code"],
                    event_type=event_dict["event_type"],
                    timestamp=timestamp,
                    referrer=event_dict.get("referrer"),
                    user_agent=event_dict.get("user_agent"),
                    ip_address=event_dict.get("ip_address"),
                    country_code=event_dict.get("country_code"),
                )
                await analytics_repo.add(event)
                processed += 1
            except Exception as exc:  # noqa: BLE001
                logger.error(f"Failed to process analytics event: {exc}", extra={"event": event_dict})

        # Commit all processed events at once
        if processed > 0:
            try:
                await analytics_repo.commit()
                logger.info(f"Processed {processed} analytics events")
            except Exception as exc:  # noqa: BLE001
                logger.error(f"Failed to commit analytics events: {exc}")
                await analytics_repo.rollback()
                return 0

        return processed

