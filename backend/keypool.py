"""API-key failure rules and round-robin/cooldown pool shared by drafting, embedding and rerank.

Imports nothing from the rest of the backend, so ``config`` can use it.
"""

from __future__ import annotations

import time
from collections.abc import Hashable

LONG_COOLDOWN_SECONDS = 1800.0  # daily quota exhausted or key rejected

_QUOTA_MARKERS = ("resource_exhausted", "quota", "rate limit", "rate_limit", "too many requests")
_KEY_REJECTED_MARKERS = (
    "api key not valid",
    "api_key_invalid",
    "api key expired",
    "api_key_expired",
    "api_key_service_blocked",
    "permission_denied",
)


def key_rejected(status: int, text: str) -> bool:
    """True when the upstream refused the API key itself, not the request."""
    if status in (401, 403):
        return True
    low = (text or "").lower()
    return status == 400 and any(m in low for m in _KEY_REJECTED_MARKERS)


def failure_cooldown(status: int, text: str, short_seconds: float) -> float:
    """Seconds to bench a key after an upstream error; 0 for errors that are not the key's."""
    low = (text or "").lower()
    quota = status == 429 or any(m in low for m in _QUOTA_MARKERS)
    # Matches "per day", "per_day", quota ids such as "...RequestsPerDay..." and "daily".
    compact = low.replace(" ", "").replace("_", "")
    daily = "perday" in compact or "daily" in compact
    if (quota and daily) or key_rejected(status, text or ""):
        return LONG_COOLDOWN_SECONDS
    return float(short_seconds) if quota else 0.0


class CooldownPool:
    """In-memory only: identifiers may be API keys, so they are never logged."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._until: dict[Hashable, float] = {}
        self._next: dict[Hashable, int] = {}

    def cooling_down(self, item: Hashable) -> bool:
        return self._until.get(item, 0.0) > self._clock()

    def start(self, item: Hashable, seconds: float) -> None:
        if seconds > 0:
            self._until[item] = self._clock() + seconds

    def rotated(self, items: list, group: Hashable = None) -> list:
        """``items`` starting one position further along on each call for this ``group``."""
        if not items:
            return []
        start = self._next.get(group, 0) % len(items)
        self._next[group] = start + 1
        return items[start:] + items[:start]
