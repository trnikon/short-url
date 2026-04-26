"""
Analytics Worker - Async event processing

This module is a template for running analytics event processing in the background.
It should be run as a separate process/service that continuously drains the event queue
and persists events to the database.

Example usage:
    python -m backend.workers.analytics_processor
"""

from __future__ import annotations

import asyncio
import signal
from typing import TYPE_CHECKING

from backend.config.settings import get_settings
from backend.infrastructure.cache.client import get_event_queue, init_redis, close_redis
from backend.infrastructure.db.session import get_write_session, init_db
from backend.infrastructure.db.analytics_repository import AnalyticsRepository
from backend.application.analytics_service import AnalyticsService
from backend.infrastructure.observability.logging import configure_logging, get_logger

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)


class AnalyticsWorker:
    """Worker that processes analytics events from the queue."""

    def __init__(self):
        self.running = False

    async def process_events(self, batch_size: int = 100, poll_interval: float = 1.0):
        """
        Continuously process events from the queue.

        Args:
            batch_size: Number of events to process per poll
            poll_interval: Seconds to wait between polls if queue is empty
        """
        logger.info("Analytics worker starting", extra={"batch_size": batch_size})
        self.running = True

        # Initialize database
        await init_db()

        # Initialize Redis/event queue
        init_redis()
        event_queue = get_event_queue()

        if event_queue is None:
            logger.error("Event queue not available (Redis not configured)")
            return

        # Create analytics service
        analytics_service = AnalyticsService(event_queue)

        try:
            while self.running:
                # Get a database session
                async for session in get_write_session():  # type: ignore[misc]
                    # Process events
                    analytics_repo = AnalyticsRepository(session)
                    processed = await analytics_service.process_events(
                        analytics_repo,
                        batch_size=batch_size,
                    )

                    if processed == 0:
                        # Queue is empty, wait before polling again
                        logger.debug(f"Queue empty, sleeping {poll_interval}s")
                        await asyncio.sleep(poll_interval)
                    else:
                        logger.info(f"Processed {processed} analytics events")

        except Exception as exc:  # noqa: BLE001
            logger.error(f"Analytics worker error: {exc}", exc_info=True)
            raise
        finally:
            await close_redis()
            logger.info("Analytics worker stopped")

    async def stop(self):
        """Stop the worker gracefully."""
        logger.info("Analytics worker stopping...")
        self.running = False


async def main():
    """Run the analytics worker."""
    worker = AnalyticsWorker()

    # Handle signals for graceful shutdown
    def signal_handler(signum, frame):
        logger.info(f"Received signal {signum}")
        asyncio.create_task(worker.stop())

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    await worker.process_events()


if __name__ == "__main__":
    asyncio.run(main())

