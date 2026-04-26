from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.infrastructure.db.base import Base


class UrlModel(Base):
    __tablename__ = "urls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    original_url: Mapped[str] = mapped_column(String(2048), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    manual_expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Composite index to accelerate the active-URL lookup used in shorten:
    #   WHERE original_url = ? AND expires_at > ? AND manual_expired_at IS NULL
    __table_args__ = (
        Index(
            "ix_urls_active_lookup",
            "original_url",
            "expires_at",
            "manual_expired_at",
        ),
    )


class AuthUserModel(Base):
    __tablename__ = "auth_users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    username: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="user")  # "admin", "user"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AnalyticsEventModel(Base):
    """Analytics events table for tracking URL expansion (click) events."""

    __tablename__ = "analytics_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    url_code: Mapped[str] = mapped_column(String(32), index=True)
    event_type: Mapped[str] = mapped_column(String(32), default="expand")  # "expand", "click", etc.
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    referrer: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)  # IPv4/IPv6
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)

    # Composite indexes for common queries
    __table_args__ = (
        Index("ix_analytics_code_timestamp", "url_code", "timestamp"),
        Index("ix_analytics_event_type_timestamp", "event_type", "timestamp"),
    )

