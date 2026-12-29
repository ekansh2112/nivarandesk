"""Detect validator corrective retries without modifying drafting code.

The drafting pipeline calls ``gemini.generate(endpoint="<stage>_retry", ...)`` when the
post-draft validator asks for a correction. Wrapping the drafting chain lets analytics
observe that call through a ContextVar, which is isolated per request task.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

retry_seen: ContextVar[bool] = ContextVar("analytics_validator_retry", default=False)


class RetryProbe:
    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    @property
    def enabled(self) -> bool:
        return bool(getattr(self._inner, "enabled", False))

    async def generate(self, *args: Any, **kwargs: Any) -> Any:
        endpoint = kwargs.get("endpoint") or (args[0] if args else "")
        if isinstance(endpoint, str) and endpoint.endswith("_retry"):
            retry_seen.set(True)
        return await self._inner.generate(*args, **kwargs)
