from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.infrastructure.db.models import UrlModel
from backend.infrastructure.observability.metrics import DB_COMMITS_TOTAL


class UrlRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_code(self, code: str) -> UrlModel | None:
        result = await self.session.execute(select(UrlModel).where(UrlModel.code == code))
        return result.scalar_one_or_none()

    async def get_active_by_original_url(self, original_url: str, now: datetime) -> UrlModel | None:
        result = await self.session.execute(
            select(UrlModel).where(
                UrlModel.original_url == original_url,
                UrlModel.expires_at > now,
                UrlModel.manual_expired_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def add(self, url_model: UrlModel) -> UrlModel:
        self.session.add(url_model)
        await self.session.flush()
        return url_model

    async def list_all(self) -> list[UrlModel]:
        result = await self.session.execute(select(UrlModel).order_by(UrlModel.created_at.desc()))
        return list(result.scalars().all())

    async def commit(self) -> None:
        await self.session.commit()
        DB_COMMITS_TOTAL.inc()

