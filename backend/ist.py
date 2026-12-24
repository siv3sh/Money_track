"""India-time helpers. A customer's "today" and "this month" start at midnight IST, not UTC."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def ist_day(ts: Any) -> str:
    """Calendar day in India as YYYY-MM-DD. Naive datetimes are UTC, as stored."""
    if not isinstance(ts, datetime):
        return str(ts)[:10]
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(IST).strftime("%Y-%m-%d")
