from __future__ import annotations

import json

from redis.asyncio import Redis

_PREFIX = "url"


class UrlCache:
    """Thin Redis-backed cache for short-URL lookups.

    Keys
    ----
    ``url:code:<code>``
        Maps a short code to a serialised dict of the URL record.
        TTL is set to the number of seconds remaining until the URL expires,
        so the cache entry naturally disappears when the URL has expired.

    ``url:active:<normalised_original_url>``
        Maps a normalised original URL to a serialised dict of the active
        short record, used to short-circuit the database check during shorten.
        TTL mirrors ``url:code``.
    """

    def __init__(self, client: Redis) -> None:
        self._client = client

    # ------------------------------------------------------------------
    # Key helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _code_key(code: str) -> str:
        return f"{_PREFIX}:code:{code}"

    @staticmethod
    def _active_key(original_url: str) -> str:
        return f"{_PREFIX}:active:{original_url}"

    # ------------------------------------------------------------------
    # Code-keyed operations
    # ------------------------------------------------------------------

    async def get_by_code(self, code: str) -> dict | None:
        raw = await self._client.get(self._code_key(code))
        if raw is None:
            return None
        return json.loads(raw)  # type: ignore[no-any-return]

    async def set_by_code(self, code: str, data: dict, ttl_seconds: int) -> None:
        if ttl_seconds > 0:
            await self._client.setex(self._code_key(code), ttl_seconds, json.dumps(data))

    async def invalidate_code(self, code: str) -> None:
        await self._client.delete(self._code_key(code))

    # ------------------------------------------------------------------
    # Active-URL-keyed operations
    # ------------------------------------------------------------------

    async def get_active_by_url(self, original_url: str) -> dict | None:
        raw = await self._client.get(self._active_key(original_url))
        if raw is None:
            return None
        return json.loads(raw)  # type: ignore[no-any-return]

    async def set_active_by_url(self, original_url: str, data: dict, ttl_seconds: int) -> None:
        if ttl_seconds > 0:
            await self._client.setex(self._active_key(original_url), ttl_seconds, json.dumps(data))

    async def invalidate_active(self, original_url: str) -> None:
        await self._client.delete(self._active_key(original_url))

