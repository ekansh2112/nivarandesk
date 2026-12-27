"""Aggregate, non-personal usage counters."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any


async def increment_event(pool: Any | None, event: str, *, day: date | None = None) -> None:
    if pool is None:
        return
    day = day or datetime.now(UTC).date()
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO events_daily (day, event, count)
                VALUES ($1, $2, 1)
                ON CONFLICT (day, event)
                DO UPDATE SET count = events_daily.count + 1
                """,
                day,
                event,
            )
    except Exception:
        return
