from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from backend.interfaces.cli import main as cli_main


ENTRYPOINT_PATH = Path(__file__).resolve().parents[2] / "main.py"
ENTRYPOINT_SPEC = importlib.util.spec_from_file_location("project_entrypoint", ENTRYPOINT_PATH)
assert ENTRYPOINT_SPEC is not None and ENTRYPOINT_SPEC.loader is not None
entrypoint = importlib.util.module_from_spec(ENTRYPOINT_SPEC)
ENTRYPOINT_SPEC.loader.exec_module(entrypoint)


runner = CliRunner()


def test_cli_requires_one_option() -> None:
    result = runner.invoke(cli_main.app, [])

    assert result.exit_code == 1
    assert "Provide --minify=<url> or --expand=<short_url>" in result.stdout


def test_cli_run_uses_asyncio_for_minify(monkeypatch) -> None:
    captured = {}

    def fake_asyncio_run(coro) -> None:
        captured["coro_name"] = coro.cr_code.co_name
        coro.close()

    monkeypatch.setattr(cli_main.asyncio, "run", fake_asyncio_run)

    result = runner.invoke(cli_main.app, ["--minify", "https://example.com"])

    assert result.exit_code == 0
    assert captured["coro_name"] == "_run_action"


def test_cli_reports_invalid_url_errors(monkeypatch) -> None:
    def fake_asyncio_run(_coro) -> None:
        _coro.close()
        raise ValueError("URL must include a valid host.")

    monkeypatch.setattr(cli_main.asyncio, "run", fake_asyncio_run)

    result = runner.invoke(cli_main.app, ["--minify", "https:///broken"])

    assert result.exit_code == 1
    assert "Error: URL must include a valid host." in result.stdout


@pytest.mark.asyncio
async def test_run_action_minify_echoes_short_url(monkeypatch) -> None:
    outputs: list[str] = []

    class FakeService:
        def __init__(self, settings, repository) -> None:
            pass

        async def shorten(self, original_url: str):
            return SimpleNamespace(short_url=f"short::{original_url}")

        async def expand(self, code: str):
            return SimpleNamespace(original_url=f"expanded::{code}", message="unused")

    class FakeSessionContext:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(cli_main, "init_db", lambda: _completed_awaitable())
    monkeypatch.setattr(cli_main, "WriteSessionLocal", lambda: FakeSessionContext())
    monkeypatch.setattr(cli_main, "UrlRepository", lambda session: object())
    monkeypatch.setattr(cli_main, "UrlService", FakeService)
    monkeypatch.setattr(cli_main.typer, "echo", outputs.append)

    await cli_main._run_action(minify="https://example.com", expand=None)

    assert outputs == ["short::https://example.com"]


@pytest.mark.asyncio
async def test_run_action_expand_echoes_message_when_missing(monkeypatch) -> None:
    outputs: list[str] = []

    class FakeService:
        def __init__(self, settings, repository) -> None:
            pass

        async def shorten(self, original_url: str):
            return SimpleNamespace(short_url=f"short::{original_url}")

        async def expand(self, code: str):
            return SimpleNamespace(original_url=None, message=f"missing::{code}")

    class FakeSessionContext:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(cli_main, "init_db", lambda: _completed_awaitable())
    monkeypatch.setattr(cli_main, "WriteSessionLocal", lambda: FakeSessionContext())
    monkeypatch.setattr(cli_main, "UrlRepository", lambda session: object())
    monkeypatch.setattr(cli_main, "UrlService", FakeService)
    monkeypatch.setattr(cli_main.typer, "echo", outputs.append)

    await cli_main._run_action(minify=None, expand="https://short.ly/fstp4")

    assert outputs == ["missing::fstp4"]


def test_entrypoint_main_invokes_uvicorn(monkeypatch, settings) -> None:
    calls = {}

    def fake_run(app_path: str, host: str, port: int, reload: bool) -> None:
        calls.update({"app_path": app_path, "host": host, "port": port, "reload": reload})

    monkeypatch.setattr(entrypoint, "get_settings", lambda: settings)
    monkeypatch.setitem(sys.modules, "uvicorn", SimpleNamespace(run=fake_run))

    entrypoint.main()

    assert calls == {
        "app_path": "backend.interfaces.http.main:app",
        "host": settings.app.host,
        "port": settings.app.port,
        "reload": True,
    }


async def _completed_awaitable() -> None:
    return None


