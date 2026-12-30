"""Sliding-window rate limiter backed by Neon (or memory in tests)."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

logger = logging.getLogger(__name__)

CLEANUP_INTERVAL_SECONDS = 600.0
# Rows older than the longest window (one day) can no longer affect any limit.
ROW_RETENTION = timedelta(days=2)


def window_floor(now: datetime, window_seconds: int) -> datetime:
    """Start of the fixed window containing ``now`` (windows are aligned to the Unix epoch)."""
    return datetime.fromtimestamp(int(now.timestamp() // window_seconds) * window_seconds, UTC)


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
        self._next_cleanup = 0.0

    async def _cleanup(self, now: datetime) -> None:
        """Opportunistic, throttled purge of expired limiter and cache rows."""
        if time.monotonic() < self._next_cleanup:
            return
        self._next_cleanup = time.monotonic() + CLEANUP_INTERVAL_SECONDS
        try:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    "DELETE FROM rate_limits WHERE window_start < $1", now - ROW_RETENTION
                )
                await conn.execute("SELECT gc_expired_cache()")
        except Exception as exc:  # housekeeping must never fail a request
            logger.warning("cleanup failed: %s", type(exc).__name__)

    async def hit(self, key: str, *, limit: int, window_seconds: int) -> int:
        now = datetime.now(UTC)
        await self._cleanup(now)
        # Align to a discrete window so the primary key (key, window_start) stays unique.
        window_start = window_floor(now, window_seconds)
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
