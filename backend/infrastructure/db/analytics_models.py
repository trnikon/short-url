"""
analytics_models.py – backward-compat re-export.

AnalyticsEventModel is now defined in models.py alongside the other
ORM models so that all tables share the same Base / MetaData and are
created in a single call to Base.metadata.create_all().
"""

from __future__ import annotations

from backend.infrastructure.db.models import AnalyticsEventModel  # noqa: F401

__all__ = ["AnalyticsEventModel"]
