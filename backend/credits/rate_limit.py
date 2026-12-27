"""Sliding-window rate limiter backed by Neon (or memory in tests)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Protocol


class RateLimitExceeded(Exception):
    def __init__(self, message: str, *, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class RateLimiter(Protocol):
    async def hit(self, key: str, *, limit: int, window_seconds: int) -> int: ...


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, list[datetime]] = {}

    async def hit(self, key: str, *, limit: int, window_seconds: int) -> int:
        now = datetime.now(UTC)
        window_start = now - timedelta(seconds=window_seconds)
        bucket = [t for t in self._hits.get(key, []) if t >= window_start]
        if len(bucket) >= limit:
            self._hits[key] = bucket
            raise RateLimitExceeded(
                "Too many requests. Please wait and try again.",
                retry_after=window_seconds,
            )
        bucket.append(now)
        self._hits[key] = bucket
        return len(bucket)


class PostgresRateLimiter:
    def __init__(self, pool: Any) -> None:
        self.pool = pool

    async def hit(self, key: str, *, limit: int, window_seconds: int) -> int:
        now = datetime.now(UTC)
        # Align to a discrete window so the primary key (key, window_start) stays unique.
        window_start = now.replace(microsecond=0)
        if window_seconds >= 3600:
            window_start = window_start.replace(minute=0, second=0)
        if window_seconds >= 86400:
            window_start = window_start.replace(hour=0, minute=0, second=0)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO rate_limits (key, window_start, count)
                VALUES ($1, $2, 1)
                ON CONFLICT (key, window_start)
                DO UPDATE SET count = rate_limits.count + 1
                RETURNING count
                """,
                key,
                window_start,
            )
            count = int(row["count"])
            if count > limit:
                await conn.execute(
                    """
                    UPDATE rate_limits SET count = count - 1
                     WHERE key = $1 AND window_start = $2 AND count > 0
                    """,
                    key,
                    window_start,
                )
                raise RateLimitExceeded(
                    "Too many requests. Please wait and try again.",
                    retry_after=window_seconds,
                )
            return count
