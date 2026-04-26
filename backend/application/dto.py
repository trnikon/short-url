from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class ShortenResult:
    original_url: str
    code: str
    short_url: str
    expires_at: datetime
    status: str


@dataclass
class ExpandResult:
    found: bool
    expired: bool
    original_url: str | None
    message: str


@dataclass
class UrlListItem:
    original_url: str
    code: str
    short_url: str
    expires_at: datetime
    status: str

