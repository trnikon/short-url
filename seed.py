from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select


async def seed(
    database_url: str | None = None,
    active_count: int = 200,
    output_file: str | None = None,
    admin_username: str | None = None,
    admin_password: str | None = None,
) -> None:
    if database_url:
        os.environ["DATABASE_URL"] = database_url

    from backend.application.security import AuthService
    from backend.application.services import UrlService
    from backend.application.user_service import UserService
    from backend.config.settings import get_settings
    from backend.infrastructure.db.models import UrlModel
    from backend.infrastructure.db.repository import UrlRepository
    from backend.infrastructure.db.session import WriteSessionLocal, init_db
    from backend.infrastructure.db.user_repository import UserRepository

    get_settings.cache_clear()
    settings = get_settings()
    await init_db()

    async with WriteSessionLocal() as session:
        repository = UrlRepository(session)
        user_repository = UserRepository(session)
        service = UrlService(settings=settings, repository=repository)
        auth_service = AuthService(settings)
        user_service = UserService(auth_service)

        effective_admin_username: str = admin_username or settings.env.admin_username
        effective_admin_password: str = admin_password or settings.env.admin_password

        existing_admin = await user_repository.get_by_username(effective_admin_username)
        if existing_admin is None:
            await user_service.create_user(
                effective_admin_username,
                effective_admin_password,
                role="admin",
                repository=user_repository,
            )
        elif existing_admin.role != "admin" or not auth_service.verify_password(
            effective_admin_password,
            existing_admin.password_hash,
        ):
            existing_admin.role = "admin"
            existing_admin.password_hash = auth_service.hash_password(effective_admin_password)
            existing_admin.updated_at = datetime.now(timezone.utc)
            await user_repository.commit()

        active_urls = [
            "https://www.example.com/path?q=search",
            "https://fastapi.tiangolo.com/tutorial/",
        ] + [
            f"https://load.example.com/articles/{index}?campaign=k6&bucket={index % 10}"
            for index in range(active_count)
        ]
        seeded_active: list[dict[str, str]] = []
        for url in active_urls:
            result = await service.shorten(url)
            seeded_active.append(
                {
                    "code": result.code,
                    "short_url": result.short_url,
                    "original_url": result.original_url,
                }
            )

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

    fixture = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_url": settings.app.base_url.rstrip("/"),
        "active_count": len(seeded_active),
        "active_codes": [row["code"] for row in seeded_active],
        "records": seeded_active,
        "special_codes": {
            "expired": "exp001",
            "manually_expired": "man001",
        },
        "admin_user": {
            "username": effective_admin_username,
        },
    }

    if output_file:
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(fixture, indent=2), encoding="utf-8")

    print("Seed completed successfully.")
    print(f"Admin user ensured: {effective_admin_username}")
    print(f"Seeded {len(seeded_active)} active short URLs.")
    print("Sample active short URLs:")
    for row in seeded_active[:10]:
        print(f"- {row['short_url']}")
    if len(seeded_active) > 10:
        print(f"... and {len(seeded_active) - 10} more")
    print("Also ensured one expired and one manually expired record are present.")
    if output_file:
        print(f"Wrote load-test fixture to: {Path(output_file).resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the URL shortener database with demo records.")
    parser.add_argument("--database-url", help="Optional database URL override for the seeding run.")
    parser.add_argument(
        "--active-count",
        type=int,
        default=200,
        help="Number of deterministic load-test URLs to ensure in addition to the demo records.",
    )
    parser.add_argument(
        "--output-file",
        help="Optional JSON file path to write the seeded URL fixture for k6.",
    )
    parser.add_argument(
        "--admin-username",
        help="Optional admin username to ensure in the auth_users table.",
    )
    parser.add_argument(
        "--admin-password",
        help="Optional admin password to hash into the ensured admin user.",
    )
    args = parser.parse_args()
    asyncio.run(
        seed(
            database_url=args.database_url,
            active_count=args.active_count,
            output_file=args.output_file,
            admin_username=args.admin_username,
            admin_password=args.admin_password,
        )
    )


