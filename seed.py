from __future__ import annotations

import argparse
import asyncio
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select


async def seed(database_url: str | None = None) -> None:
    if database_url:
        os.environ["DATABASE_URL"] = database_url

    from backend.application.services import UrlService
    from backend.config.settings import get_settings
    from backend.infrastructure.db.models import UrlModel
    from backend.infrastructure.db.repository import UrlRepository
    from backend.infrastructure.db.session import AsyncSessionLocal, init_db

    get_settings.cache_clear()
    settings = get_settings()
    await init_db()

    async with AsyncSessionLocal() as session:
        repository = UrlRepository(session)
        service = UrlService(settings=settings, repository=repository)

        active_urls = [
            "https://www.example.com/path?q=search",
            "https://fastapi.tiangolo.com/tutorial/",
        ]
        seeded_active: list[str] = []
        for url in active_urls:
            result = await service.shorten(url)
            seeded_active.append(result.short_url)

        special_rows = [
            {
                "original_url": service.normalize_url("https://expired.example.com/docs"),
                "code": "exp001",
                "created_at": datetime.now(timezone.utc) - timedelta(days=2),
                "expires_at": datetime.now(timezone.utc) - timedelta(hours=2),
                "manual_expired_at": None,
            },
            {
                "original_url": service.normalize_url("https://manual.example.com/guide"),
                "code": "man001",
                "created_at": datetime.now(timezone.utc) - timedelta(days=1),
                "expires_at": datetime.now(timezone.utc) + timedelta(days=1),
                "manual_expired_at": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
        ]

        for row in special_rows:
            existing = await session.execute(select(UrlModel).where(UrlModel.code == row["code"]))
            if existing.scalar_one_or_none() is None:
                session.add(UrlModel(**row))

        await session.commit()

    print("Seed completed successfully.")
    print("Active demo short URLs:")
    for short_url in seeded_active:
        print(f"- {short_url}")
    print("Also ensured one expired and one manually expired record are present.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the URL shortener database with demo records.")
    parser.add_argument("--database-url", help="Optional database URL override for the seeding run.")
    args = parser.parse_args()
    asyncio.run(seed(database_url=args.database_url))


