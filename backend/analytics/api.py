"""Analytics HTTP endpoints: client event ingestion and the admin metrics API."""

from __future__ import annotations

import hmac
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

from backend.analytics import (
    CLIENT_EVENTS,
    MAX_BODY_BYTES,
    MAX_EVENTS_PER_REQUEST,
    AnalyticsStore,
    clean_id,
    client_ip,
    daily_ip_hash,
    sanitize_properties,
)
from backend.analytics.metrics import compute_metrics
from backend.credits.rate_limit import RateLimitExceeded

logger = logging.getLogger(__name__)

router = APIRouter()

EVENTS_PER_MINUTE = 60


def _store(request: Request) -> AnalyticsStore:
    return request.app.state.analytics


async def _limit(request: Request) -> None:
    settings = request.app.state.settings
    ip_hash = daily_ip_hash(client_ip(request), settings.credit_salt) or "unknown"
    try:
        await request.app.state.rate_limiter.hit(
            f"events:{ip_hash}", limit=EVENTS_PER_MINUTE, window_seconds=60
        )
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many events.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc


@router.post("/api/v1/events", status_code=202)
async def ingest_events(request: Request) -> dict[str, Any]:
    """Accept UI-only events. Body is JSON (also works for sendBeacon text/plain)."""
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Event payload too large.")
    await _limit(request)
    try:
        body = json.loads(raw.decode("utf-8") or "null")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON.") from exc

    if isinstance(body, dict) and isinstance(body.get("events"), list):
        items = body["events"]
        envelope = body
    elif isinstance(body, dict):
        items = [body]
        envelope = body
    elif isinstance(body, list):
        items = body
        envelope = {}
    else:
        raise HTTPException(status_code=400, detail="Invalid event payload.")
    if not items or len(items) > MAX_EVENTS_PER_REQUEST:
        raise HTTPException(status_code=400, detail="Expected 1-10 events.")

    settings = request.app.state.settings
    ip_hash = daily_ip_hash(client_ip(request), settings.credit_salt)
    accepted = 0
    rejected: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            rejected.append("invalid")
            continue
        event = item.get("event")
        if not isinstance(event, str) or event not in CLIENT_EVENTS:
            rejected.append(str(event)[:40] if isinstance(event, str) else "invalid")
            continue
        props = sanitize_properties(event, item.get("properties"))
        if event == "feedback":  # pragma: no cover - feedback is server-recorded
            continue
        if ip_hash:
            props["ip_day_hash"] = ip_hash
        visitor = clean_id(item.get("visitor_id") or envelope.get("visitor_id"))
        session = clean_id(item.get("session_id") or envelope.get("session_id"))
        await _store(request).record(event, visitor_id=visitor, session_id=session, properties=props)
        accepted += 1

    if accepted == 0:
        raise HTTPException(status_code=422, detail={"error": "No allowed events.", "rejected": rejected})
    return {"accepted": accepted, "rejected": len(rejected)}


def _admin_token(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return (request.headers.get("x-admin-token") or "").strip() or None


def require_admin(request: Request) -> None:
    expected = getattr(request.app.state.settings, "admin_token", None)
    supplied = _admin_token(request)
    if not expected or not supplied or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(
            status_code=401,
            detail="Admin token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )


@router.get("/api/v1/admin/metrics")
async def admin_metrics(
    request: Request,
    response: Response,
    days: int = Query(default=7),
) -> dict[str, Any]:
    require_admin(request)
    if days not in (7, 30, 90):
        raise HTTPException(status_code=422, detail="days must be 7, 30 or 90.")
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(UTC)
    store = _store(request)
    try:
        events = await store.fetch_since(now - timedelta(days=days))
        first = await store.first_seen()
    except Exception as exc:
        logger.warning("analytics read failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Analytics store unavailable.") from exc
    return compute_metrics(events, days=days, now=now, first_seen=first)
