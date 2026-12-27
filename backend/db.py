"""Optional Neon connection. The API degrades cleanly when DATABASE_URL is unset."""

from __future__ import annotations

from typing import Any

from backend.config import Settings


async def connect_pool(settings: Settings) -> Any | None:
    if not settings.database_url:
        return None
    import asyncpg

    url = settings.database_url
    # Neon pooled endpoints require SSL.
    return await asyncpg.create_pool(url, min_size=1, max_size=4, command_timeout=30)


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
