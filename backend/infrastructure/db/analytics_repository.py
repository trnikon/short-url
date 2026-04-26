from __future__ import annotations

from datetime import datetime
from sqlalchemy import and_, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.infrastructure.db.analytics_models import AnalyticsEventModel


class AnalyticsRepository:
    """Repository for analytics_events table operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, event: AnalyticsEventModel) -> AnalyticsEventModel:
        """Add a new analytics event."""
        self.session.add(event)
        return event

    async def list_by_code(self, code: str, limit: int = 1000) -> list[AnalyticsEventModel]:
        """List events for a specific short code."""
        stmt = (
            select(AnalyticsEventModel)
            .where(AnalyticsEventModel.url_code == code)
            .order_by(desc(AnalyticsEventModel.timestamp))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_by_date_range(
        self,
        start: datetime,
        end: datetime,
        event_type: str | None = None,
        limit: int = 10000,
    ) -> list[AnalyticsEventModel]:
        """List events within a date range, optionally filtered by event type."""
        filters = [
            AnalyticsEventModel.timestamp >= start,
            AnalyticsEventModel.timestamp <= end,
        ]
        if event_type:
            filters.append(AnalyticsEventModel.event_type == event_type)

        stmt = (
            select(AnalyticsEventModel)
            .where(and_(*filters))
            .order_by(desc(AnalyticsEventModel.timestamp))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def count_by_code(self, code: str) -> int:
        """Count total events for a specific short code."""
        stmt = select(func.count()).select_from(AnalyticsEventModel).where(AnalyticsEventModel.url_code == code)
        result = await self.session.execute(stmt)
        return result.scalar() or 0

    async def commit(self) -> None:
        """Commit the transaction."""
        await self.session.commit()

    async def rollback(self) -> None:
        """Rollback the transaction."""
        await self.session.rollback()



