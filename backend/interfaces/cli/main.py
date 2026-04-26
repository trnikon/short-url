from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import typer

from backend.application.services import UrlService
from backend.config.settings import get_settings
from backend.infrastructure.db.repository import UrlRepository
from backend.infrastructure.db.session import AsyncSessionLocal, init_db

app = typer.Typer(add_completion=False)


@app.callback(invoke_without_command=True)
def run(
    minify: str | None = typer.Option(None, "--minify", help="Shorten a URL"),
    expand: str | None = typer.Option(None, "--expand", help="Expand a short URL"),
) -> None:
    if minify is None and expand is None:
        typer.echo("Provide --minify=<url> or --expand=<short_url>")
        raise typer.Exit(code=1)

    try:
        asyncio.run(_run_action(minify=minify, expand=expand))
    except ValueError as exc:
        typer.echo(f"Error: {exc}")
        raise typer.Exit(code=1) from exc


async def _run_action(minify: str | None, expand: str | None) -> None:
    await init_db()
    async with AsyncSessionLocal() as session:
        service = UrlService(settings=get_settings(), repository=UrlRepository(session))

        if minify:
            result = await service.shorten(minify)
            typer.echo(result.short_url)
            return

        if expand:
            parsed = urlparse(expand)
            code = parsed.path.strip("/").split("/")[-1]
            result = await service.expand(code)
            typer.echo(result.original_url if result.original_url else result.message)


if __name__ == "__main__":
    app()

