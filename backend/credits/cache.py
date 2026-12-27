"""24h response cache for retrieval + base diagnosis (common rejection codes)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol


def cache_key(*parts: str) -> str:
    blob = "|".join(p.strip().lower() for p in parts)
    return hashlib.sha256(blob.encode()).hexdigest()


def decode_jsonb(payload: Any) -> dict | None:
    """Normalize asyncpg JSONB values that may arrive as str, bytes, or dict."""
    if payload is None:
        return None
    if isinstance(payload, memoryview):
        payload = payload.tobytes()
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode()
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return None
    if isinstance(payload, dict):
        return payload
    try:
        return dict(payload)
    except (TypeError, ValueError):
        return None


class CacheStore(Protocol):
    async def get(self, key: str) -> dict | None: ...
    async def set(self, key: str, payload: dict, *, ttl_seconds: int = 86400) -> None: ...


class InMemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[datetime, dict]] = {}

    async def get(self, key: str) -> dict | None:
        item = self._data.get(key)
        if not item:
            return None
        expires, payload = item
        if expires < datetime.now(UTC):
            self._data.pop(key, None)
            return None
        return json.loads(json.dumps(payload))

    async def set(self, key: str, payload: dict, *, ttl_seconds: int = 86400) -> None:
        self._data[key] = (datetime.now(UTC) + timedelta(seconds=ttl_seconds), payload)


class PostgresCache:
    def __init__(self, pool: Any) -> None:
        self.pool = pool

    async def get(self, key: str) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT payload FROM response_cache
                 WHERE cache_key = $1 AND expires_at > now()
                """,
                key,
            )
        if row is None:
            return None
        return decode_jsonb(row["payload"])

    async def set(self, key: str, payload: dict, *, ttl_seconds: int = 86400) -> None:
        expires = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO response_cache (cache_key, payload, expires_at)
                VALUES ($1, $2::jsonb, $3)
                ON CONFLICT (cache_key)
                DO UPDATE SET payload = EXCLUDED.payload, expires_at = EXCLUDED.expires_at
                """,
                key,
                json.dumps(payload),
                expires,
            )
