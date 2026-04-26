from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class UrlRecord:
    original_url: str
    code: str
    expires_at: datetime
    created_at: datetime
    manual_expired_at: datetime | None = None

    def is_expired(self, now: datetime) -> bool:
        return self.manual_expired_at is not None or self.expires_at <= now

