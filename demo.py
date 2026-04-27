from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path

from httpx import ASGITransport, AsyncClient


def configure_demo_environment() -> Path:
    db_path = Path(tempfile.gettempdir()) / "url_shortener_demo.sqlite3"
    if db_path.exists():
        db_path.unlink()

    os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    os.environ.setdefault("JWT_SECRET_KEY", "demo-jwt-secret-key-with-at-least-32-characters")
    os.environ.setdefault("ADMIN_USERNAME", "admin")
    os.environ.setdefault("ADMIN_PASSWORD", "demo-admin-password")
    return db_path


async def run_demo() -> None:
    db_path = configure_demo_environment()
    api_prefix = "/api/v1"

    from backend.config.settings import get_settings

    get_settings.cache_clear()

    from backend.interfaces.cli import main as cli_main
    from backend.interfaces.http.main import app, on_startup

    await on_startup()

    print(f"Demo database: {db_path}")
    print("\n=== API demo ===")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://demo.local") as client:
        login_response = await client.post(
            f"{api_prefix}/auth/login",
            json={"username": "admin", "password": "demo-admin-password"},
        )
        print("Login status:", login_response.status_code)
        print("Set-Cookie header present:", "set-cookie" in login_response.headers)

        first_shorten = await client.post(f"{api_prefix}/shorten", json={"url": "https://www.example.com/path?q=search"})
        second_shorten = await client.post(f"{api_prefix}/shorten", json={"url": "https://www.example.com/path?q=search"})
        print("Shorten #1:", first_shorten.json())
        print("Shorten #2 (idempotent):", second_shorten.json())

        code = first_shorten.json()["code"]
        expand_response = await client.get(f"{api_prefix}/expand/{code}")
        print("Expand:", expand_response.json())

        urls_before_expire = await client.get(f"{api_prefix}/urls")
        print("List URLs before expire:", urls_before_expire.json())

        expire_response = await client.delete(f"{api_prefix}/urls/{code}")
        print("Expire response:", expire_response.json())

        urls_after_expire = await client.get(f"{api_prefix}/urls")
        print("List URLs after expire:", urls_after_expire.json())

        logout_response = await client.post(f"{api_prefix}/auth/logout")
        print("Logout:", logout_response.json())

        unauthorized_urls = await client.get(f"{api_prefix}/urls")
        print("List URLs after logout status:", unauthorized_urls.status_code)

    print("\n=== CLI demo ===")
    await cli_main._run_action(minify="example.com/cli-demo", expand=None)
    await cli_main._run_action(expand=f"http://demo.local/{code}", minify=None)


if __name__ == "__main__":
    asyncio.run(run_demo())

