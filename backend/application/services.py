from __future__ import annotations

import hashlib
import string
from collections.abc import Awaitable
from datetime import datetime, timedelta, timezone
from typing import Protocol
from urllib.parse import urlparse, urlunparse

from backend.application.dto import ExpandResult, ShortenResult, UrlListItem
from backend.config.settings import Settings
from backend.infrastructure.db.models import UrlModel
from backend.infrastructure.observability.metrics import (
    URL_EXPAND_OPERATIONS_TOTAL,
    URL_EXPIRE_OPERATIONS_TOTAL,
    URL_SHORTEN_OPERATIONS_TOTAL,
)


class UrlRepositoryProtocol(Protocol):
    def get_by_code(self, code: str) -> Awaitable[UrlModel | None]: ...

    def get_active_by_original_url(self, original_url: str, now: datetime) -> Awaitable[UrlModel | None]: ...

    def add(self, url_model: UrlModel) -> Awaitable[UrlModel]: ...

    def list_all(self) -> Awaitable[list[UrlModel]]: ...

    def commit(self) -> Awaitable[None]: ...


class UrlService:
    _alphabet = string.digits + string.ascii_letters

    def __init__(self, settings: Settings, repository: UrlRepositoryProtocol) -> None:
        self.settings = settings
        self.repository = repository

    def _short_url(self, code: str) -> str:
        return f"{self.settings.app.base_url.rstrip('/')}/{code}"

    @staticmethod
    def normalize_url(url: str) -> str:
        candidate = url.strip()
        if not candidate:
            raise ValueError("URL must not be empty.")

        if "://" not in candidate:
            candidate = f"https://{candidate}"

        parsed = urlparse(candidate)
        scheme = (parsed.scheme or "https").lower()
        if scheme not in {"http", "https"}:
            raise ValueError("URL scheme must be http or https.")

        netloc = parsed.netloc.lower()
        if not netloc:
            raise ValueError("URL must include a valid host.")

        path = parsed.path or "/"
        return urlunparse((scheme, netloc, path, "", parsed.query, ""))

    def _to_base62(self, value: int) -> str:
        if value == 0:
            return self._alphabet[0]

        base = len(self._alphabet)
        chars: list[str] = []
        while value > 0:
            value, remainder = divmod(value, base)
            chars.append(self._alphabet[remainder])
        return "".join(reversed(chars))

    async def _build_unique_code(self, normalized_url: str) -> str:
        code_length = self.settings.app.code_length
        counter = 0

        while True:
            raw = f"{normalized_url}:{self.settings.env.jwt_secret_key}:{counter}".encode("utf-8")
            digest = hashlib.sha256(raw).digest()
            value = int.from_bytes(digest[:8], "big")
            code = self._to_base62(value)[:code_length].rjust(code_length, "0")

            existing = await self.repository.get_by_code(code)
            if existing is None:
                return code
            counter += 1

    @staticmethod
    def _as_utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _status(url_model: UrlModel, now: datetime) -> str:
        manual_expired_at = UrlService._as_utc(url_model.manual_expired_at)
        expires_at = UrlService._as_utc(url_model.expires_at)
        if manual_expired_at is not None or (expires_at is not None and expires_at <= now):
            return "expired"
        return "active"

    async def shorten(self, original_url: str) -> ShortenResult:
        now = datetime.now(timezone.utc)
        normalized_url = self.normalize_url(original_url)

        active = await self.repository.get_active_by_original_url(normalized_url, now)
        if active:
            URL_SHORTEN_OPERATIONS_TOTAL.labels(result="reused").inc()
            return ShortenResult(
                original_url=active.original_url,
                code=active.code,
                short_url=self._short_url(active.code),
                expires_at=active.expires_at,
                status="active",
            )

        code = await self._build_unique_code(normalized_url)
        expires_at = now + timedelta(hours=self.settings.app.default_ttl_hours)

        model = UrlModel(
            original_url=normalized_url,
            code=code,
            created_at=now,
            expires_at=expires_at,
            manual_expired_at=None,
        )
        await self.repository.add(model)
        await self.repository.commit()
        URL_SHORTEN_OPERATIONS_TOTAL.labels(result="created").inc()

        return ShortenResult(
            original_url=model.original_url,
            code=model.code,
            short_url=self._short_url(model.code),
            expires_at=model.expires_at,
            status="active",
        )

    async def expand(self, code: str) -> ExpandResult:
        now = datetime.now(timezone.utc)
        url_model = await self.repository.get_by_code(code)

        if not url_model:
            URL_EXPAND_OPERATIONS_TOTAL.labels(result="not_found").inc()
            return ExpandResult(
                found=False,
                expired=False,
                original_url=None,
                message="Short URL not found.",
            )

        if self._status(url_model, now) == "expired":
            URL_EXPAND_OPERATIONS_TOTAL.labels(result="expired").inc()
            return ExpandResult(
                found=True,
                expired=True,
                original_url=None,
                message="Short URL is expired.",
            )

        URL_EXPAND_OPERATIONS_TOTAL.labels(result="resolved").inc()
        return ExpandResult(
            found=True,
            expired=False,
            original_url=url_model.original_url,
            message="Short URL resolved.",
        )

    async def list_urls(self) -> list[UrlListItem]:
        now = datetime.now(timezone.utc)
        rows = await self.repository.list_all()
        return [
            UrlListItem(
                original_url=row.original_url,
                code=row.code,
                short_url=self._short_url(row.code),
                expires_at=row.expires_at,
                status=self._status(row, now),
            )
            for row in rows
        ]

    async def expire_url(self, code: str) -> UrlListItem | None:
        now = datetime.now(timezone.utc)
        row = await self.repository.get_by_code(code)
        if row is None:
            URL_EXPIRE_OPERATIONS_TOTAL.labels(result="not_found").inc()
            return None

        row.manual_expired_at = now
        await self.repository.commit()
        URL_EXPIRE_OPERATIONS_TOTAL.labels(result="expired").inc()

        return UrlListItem(
            original_url=row.original_url,
            code=row.code,
            short_url=self._short_url(row.code),
            expires_at=row.expires_at,
            status="expired",
        )

