"""Privacy-safe product analytics: event allowlists, sanitising, and storage.

Design rules
------------
* Only allowlisted event names are accepted; only allowlisted property keys are kept.
* Property values are short scalars. Strings are length-capped, character-filtered
  and passed through the existing PII redactor, so emails, phone numbers, UAN /
  Aadhaar / account-number-like digit runs never land in the table.
* Visitor and session ids are random browser ids (validated shape). Raw IPs are
  never stored; an optional salted *daily* IP hash is kept for de-duplication.
* Recording never raises into the request path.
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, datetime
from typing import Any

from backend.privacy.redactor import redact

logger = logging.getLogger(__name__)

# Events the browser may report through POST /api/v1/events (UI-only actions).
CLIENT_EVENTS: frozenset[str] = frozenset(
    {
        "page_view",
        "gate_started",
        "copy_draft",
        "download",
        "cold_start_shown",
        "frontend_error",
    }
)

# Events recorded by the backend itself (never accepted from the browser).
SERVER_EVENTS: frozenset[str] = frozenset(
    {
        "gate_completed",
        "draft_requested",
        "draft_succeeded",
        "draft_failed",
        "followup_requested",
        "followup_succeeded",
        "followup_failed",
        "rate_limited",
        "feedback",
    }
)

ALL_EVENTS: frozenset[str] = CLIENT_EVENTS | SERVER_EVENTS

# Per-event property allowlist. Anything else is dropped silently.
PROPERTY_KEYS: dict[str, frozenset[str]] = {
    "page_view": frozenset({"path", "referrer_domain", "utm_source", "utm_medium", "utm_campaign"}),
    "gate_started": frozenset({"track", "action"}),
    "gate_completed": frozenset({"track", "status", "reason_code", "recommended_channel", "source"}),
    "draft_requested": frozenset({"track"}),
    "draft_succeeded": frozenset(
        {"track", "provider", "latency_ms", "citations", "validator_retry", "llm_used", "status"}
    ),
    "draft_failed": frozenset({"track", "error_class", "latency_ms", "status_code"}),
    "followup_requested": frozenset(),
    "followup_succeeded": frozenset(
        {"track", "provider", "latency_ms", "citations", "validator_retry", "llm_used"}
    ),
    "followup_failed": frozenset({"error_class", "latency_ms", "status_code"}),
    "copy_draft": frozenset({"track", "target"}),
    "download": frozenset({"track", "format"}),
    "rate_limited": frozenset({"kind", "endpoint"}),
    "cold_start_shown": frozenset({"wait_seconds", "outcome"}),
    "frontend_error": frozenset({"kind", "path"}),
    "feedback": frozenset({"helpful", "comment", "track"}),
}

MAX_BODY_BYTES = 8_192
MAX_EVENTS_PER_REQUEST = 10
MAX_STRING_LEN = 120
MAX_COMMENT_LEN = 200

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_SAFE_TOKEN_RE = re.compile(r"[^A-Za-z0-9_./:+ -]")
_DOMAIN_RE = re.compile(r"^[a-z0-9.-]{1,100}$")
_PATH_RE = re.compile(r"^/[A-Za-z0-9_./-]{0,80}$")

_NUMERIC_KEYS = frozenset({"latency_ms", "citations", "wait_seconds", "status_code"})
_BOOL_KEYS = frozenset({"validator_retry", "llm_used", "helpful"})


def clean_id(value: Any) -> str | None:
    if isinstance(value, str) and _ID_RE.match(value):
        return value
    return None


def _clean_string(key: str, value: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    if key == "comment":
        return redact(value, for_llm=True).text[:MAX_COMMENT_LEN] or None
    if key == "path":
        value = value.split("?", 1)[0].split("#", 1)[0]
        return value if _PATH_RE.match(value) else None
    if key == "referrer_domain":
        value = value.lower()
        return value if _DOMAIN_RE.match(value) else None
    # Check for PII before character filtering (filtering would strip "@" from emails).
    if redact(value, for_llm=True).redacted:
        return None
    value = _SAFE_TOKEN_RE.sub("", value)[:MAX_STRING_LEN]
    if redact(value, for_llm=True).redacted:
        return None
    # Generic guard: any run of 7+ digits is treated as an identifier.
    if re.search(r"\d{7,}", value):
        return None
    return value or None


def sanitize_properties(event: str, props: Any) -> dict[str, Any]:
    """Keep only allowlisted keys with safe scalar values for ``event``."""
    allowed = PROPERTY_KEYS.get(event, frozenset())
    if not isinstance(props, dict):
        return {}
    out: dict[str, Any] = {}
    for key, value in props.items():
        if key not in allowed or value is None:
            continue
        if key in _BOOL_KEYS:
            if isinstance(value, bool):
                out[key] = value
            continue
        if key in _NUMERIC_KEYS:
            if isinstance(value, bool) or not isinstance(value, int | float):
                continue
            num = float(value)
            if num != num or num < 0 or num > 3_600_000:  # NaN / absurd values
                continue
            out[key] = round(num, 2) if key == "wait_seconds" else int(num)
            continue
        if isinstance(value, str):
            cleaned = _clean_string(key, value)
            if cleaned is not None:
                out[key] = cleaned
    return out


def daily_ip_hash(ip: str | None, salt: str, *, now: datetime | None = None) -> str | None:
    """Salted hash of the IP that rotates every UTC day (cannot be linked across days)."""
    if not ip:
        return None
    day = (now or datetime.now(UTC)).strftime("%Y-%m-%d")
    return hashlib.sha256(f"{salt}:analytics:{day}:{ip.strip()}".encode()).hexdigest()[:32]


def client_ip(request: Any) -> str | None:
    ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if not ip and request.client:
        ip = request.client.host or ""
    return ip or None


class AnalyticsStore:
    """Writes events to Postgres when available, otherwise to an in-memory list."""

    def __init__(self, pool: Any | None, memory: list[dict[str, Any]] | None = None) -> None:
        self.pool = pool
        self.memory = memory if memory is not None else []

    async def ensure_schema(self) -> None:
        if self.pool is None:
            return
        from pathlib import Path

        sql_path = (
            Path(__file__).resolve().parents[2] / "db" / "migrations" / "002_analytics_events.sql"
        )
        try:
            sql = sql_path.read_text(encoding="utf-8")
            async with self.pool.acquire() as conn:
                await conn.execute(sql)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("analytics schema check failed: %s", type(exc).__name__)

    async def record(
        self,
        event: str,
        *,
        visitor_id: str | None = None,
        session_id: str | None = None,
        properties: dict[str, Any] | None = None,
        ts: datetime | None = None,
    ) -> None:
        if event not in ALL_EVENTS:
            return
        props = dict(properties or {})
        row_ts = ts or datetime.now(UTC)
        try:
            if self.pool is not None:
                async with self.pool.acquire() as conn:
                    await conn.execute(
                        """
                        INSERT INTO analytics_events (ts, event, visitor_id, session_id, properties)
                        VALUES ($1, $2, $3, $4, $5)
                        """,
                        row_ts,
                        event,
                        visitor_id,
                        session_id,
                        props,
                    )
            else:
                self.memory.append(
                    {
                        "ts": row_ts,
                        "event": event,
                        "visitor_id": visitor_id,
                        "session_id": session_id,
                        "properties": props,
                    }
                )
        except Exception as exc:
            logger.warning("analytics write failed: %s", type(exc).__name__)

    async def fetch_since(self, since: datetime) -> list[dict[str, Any]]:
        if self.pool is not None:
            async with self.pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT ts, event, visitor_id, session_id, properties
                    FROM analytics_events
                    WHERE ts >= $1
                    ORDER BY ts
                    """,
                    since,
                )
            out = []
            for r in rows:
                props = r["properties"]
                out.append(
                    {
                        "ts": r["ts"],
                        "event": r["event"],
                        "visitor_id": r["visitor_id"],
                        "session_id": r["session_id"],
                        "properties": props if isinstance(props, dict) else {},
                    }
                )
            return out
        return [e for e in self.memory if e["ts"] >= since]

    async def first_seen(self) -> dict[str, datetime]:
        """Earliest timestamp per visitor id across all stored history."""
        if self.pool is not None:
            async with self.pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT visitor_id, MIN(ts) AS first_ts
                    FROM analytics_events
                    WHERE visitor_id IS NOT NULL
                    GROUP BY visitor_id
                    """
                )
            return {r["visitor_id"]: r["first_ts"] for r in rows}
        out: dict[str, datetime] = {}
        for e in self.memory:
            vid = e.get("visitor_id")
            if vid and (vid not in out or e["ts"] < out[vid]):
                out[vid] = e["ts"]
        return out


async def track(request: Any, event: str, properties: dict[str, Any] | None = None) -> None:
    """Record a server-side event, attributing it to the browser ids sent in headers."""
    try:
        store: AnalyticsStore | None = getattr(request.app.state, "analytics", None)
        if store is None:
            return
        settings = request.app.state.settings
        props = sanitize_properties(event, properties or {})
        ip_hash = daily_ip_hash(client_ip(request), settings.credit_salt)
        if ip_hash:
            props["ip_day_hash"] = ip_hash
        await store.record(
            event,
            visitor_id=clean_id(request.headers.get("x-visitor-id")),
            session_id=clean_id(request.headers.get("x-session-id")),
            properties=props,
        )
    except Exception as exc:  # never break the user request
        logger.warning("analytics track failed: %s", type(exc).__name__)
