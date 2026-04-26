from __future__ import annotations

"""
Shard Router - Phase 3 horizontal partitioning infrastructure.

Determines which database shard a given URL code should live on. The router is
*transparent*: with num_shards=1 (the default) every key maps to shard 0 and
the application behaves identically to Phase 1/2.

Sharding key: url.code  (short alphanumeric codes, already uniformly distributed
because they are derived from a hash)

Strategy: consistent hash modulo N
  shard_id = FNV-1a(code) % num_shards

Usage::

    router = ShardRouter.from_settings(settings)

    shard_id = router.shard_for_code("abc123")
    db_url   = router.shard_url(shard_id)           # falls back to primary if unset

Migration path:
  Phase 3a  – 1 shard (current).  No data movement required.
  Phase 3b  – increase num_shards=2.  Dual-write new entries; migrate old ones.
  Phase 3c  – increase to 4/8 shards.  Run online migration with zero-downtime.
"""
from backend.config.settings import Settings
from backend.infrastructure.observability.logging import get_logger
from backend.infrastructure.observability.metrics import SHARD_OPERATIONS_TOTAL

logger = get_logger(__name__)

_FNV_PRIME = 0x01000193
_FNV_OFFSET = 0x811C9DC5


def _fnv1a_32(data: str) -> int:
    """FNV-1a 32-bit hash – fast, well-distributed for short strings."""
    h = _FNV_OFFSET
    for byte in data.encode():
        h ^= byte
        h = (h * _FNV_PRIME) & 0xFFFFFFFF
    return h


class ShardRouter:
    """Routes URL codes to shard IDs and resolves connection URLs."""

    def __init__(self, num_shards: int, shard_urls: dict[int, str], primary_url: str) -> None:
        """
        Args:
            num_shards:   Total number of shards (≥ 1).
            shard_urls:   Mapping of {shard_id: database_url}.  Missing shard IDs
                          fall back to *primary_url*.
            primary_url:  The main database URL used as fallback.
        """
        self.num_shards = num_shards
        self._shard_urls = shard_urls
        self._primary_url = primary_url
        logger.info("ShardRouter initialised", extra={"num_shards": num_shards, "explicit_shards": list(shard_urls)})

    @classmethod
    def from_settings(cls, settings: Settings) -> ShardRouter:
        """
        Build a ShardRouter from application settings.

        The primary database URL is used for shard 0 (and as a fallback for any
        shard without an explicit URL).  Additional shard URLs can be provided
        via the SHARD_URLS environment variable once the infrastructure is in
        place, but that is not required for Phase 3a.
        """
        return cls(
            num_shards=settings.sharding.num_shards,
            shard_urls={0: settings.env.database_url},
            primary_url=settings.env.database_url,
        )

    def shard_for_code(self, code: str) -> int:
        """
        Return the shard ID for a given short code.

        With a single shard this always returns 0.
        """
        if self.num_shards == 1:
            return 0
        shard_id = _fnv1a_32(code) % self.num_shards
        SHARD_OPERATIONS_TOTAL.labels(shard_id=str(shard_id), operation="route").inc()
        return shard_id

    def shard_url(self, shard_id: int) -> str:
        """
        Return the database URL for a given shard ID.

        Falls back to the primary URL when the shard has no explicit mapping.
        """
        return self._shard_urls.get(shard_id, self._primary_url)

    def all_shard_ids(self) -> list[int]:
        """Return list of all shard IDs (0 … num_shards-1)."""
        return list(range(self.num_shards))

    def shard_info(self) -> list[dict]:
        """Return debugging information about each shard."""
        return [
            {
                "shard_id": sid,
                "url": self.shard_url(sid),
                "is_primary": self.shard_url(sid) == self._primary_url,
            }
            for sid in self.all_shard_ids()
        ]


# Module-level singleton – lazily initialised on first use
_shard_router: ShardRouter | None = None


def get_shard_router() -> ShardRouter:
    """Return the module-level ShardRouter singleton."""
    global _shard_router
    if _shard_router is None:
        from backend.config.settings import get_settings
        _shard_router = ShardRouter.from_settings(get_settings())
    return _shard_router


def reset_shard_router() -> None:
    """Reset the singleton (used in tests)."""
    global _shard_router
    _shard_router = None


