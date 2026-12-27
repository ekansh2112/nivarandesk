"""Optional Neon connection. The API degrades cleanly when DATABASE_URL is unset."""

from __future__ import annotations

import json
from typing import Any

from backend.config import Settings


async def _init_connection(conn: Any) -> None:
    """Decode JSON/JSONB as dict/list. asyncpg otherwise returns raw JSON text.

    `dict(payload)` on that text raises ValueError and surfaces as HTTP 500 on
    cache hits for /gate, /draft, and /followup.
    """
    await conn.set_type_codec(
        "jsonb",
        encoder=json.dumps,
        decoder=json.loads,
        schema="pg_catalog",
    )
    await conn.set_type_codec(
        "json",
        encoder=json.dumps,
        decoder=json.loads,
        schema="pg_catalog",
    )


async def connect_pool(settings: Settings) -> Any | None:
    if not settings.database_url:
        return None
    import asyncpg

    url = settings.database_url
    # Neon pooled endpoints require SSL.
    return await asyncpg.create_pool(
        url,
        min_size=1,
        max_size=4,
        command_timeout=30,
        init=_init_connection,
    )


async def close_pool(pool: Any | None) -> None:
    if pool is not None:
        await pool.close()


async def rss_mb() -> float | None:
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    return round(kb / 1024.0, 1)
    except OSError:
        return None
    return None
