"""Privacy-safe analytics: allowlist, validation, PII guard, admin auth, metrics math.

All seeded events live in the in-memory store of the offline test app only.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from backend.analytics import daily_ip_hash, sanitize_properties
from backend.analytics.metrics import compute_metrics, percentile
from fastapi.testclient import TestClient

TOKEN = "test-admin-token-0123456789"
V1 = "visitor-aaaa-0001"
V2 = "visitor-bbbb-0002"
V3 = "visitor-cccc-0003"
S1 = "session-aaaa-0001"


@pytest.fixture()
def aclient(client: TestClient):
    from backend.credits.rate_limit import InMemoryRateLimiter

    client.app.state.analytics.memory.clear()
    client.app.state.settings.admin_token = TOKEN
    client.app.state.rate_limiter = InMemoryRateLimiter()
    yield client
    client.app.state.analytics.memory.clear()
    client.app.state.settings.admin_token = None


def _events(c: TestClient) -> list[dict]:
    return c.app.state.analytics.memory


def _post(c: TestClient, body, content_type: str = "application/json"):
    return c.post("/api/v1/events", content=json.dumps(body), headers={"Content-Type": content_type})


# ---------------------------------------------------------------- allowlist


def test_client_event_accepted_via_sendbeacon_text_plain(aclient: TestClient) -> None:
    r = _post(
        aclient,
        {
            "event": "page_view",
            "visitor_id": V1,
            "session_id": S1,
            "properties": {
                "path": "/?utm_source=reddit",
                "referrer_domain": "Reddit.com",
                "utm_source": "reddit",
                "utm_campaign": "launch_post_1",
            },
        },
        content_type="text/plain",
    )
    assert r.status_code == 202, r.text
    assert r.json()["accepted"] == 1
    row = _events(aclient)[-1]
    assert row["event"] == "page_view"
    assert row["visitor_id"] == V1 and row["session_id"] == S1
    assert row["properties"]["path"] == "/"
    assert row["properties"]["referrer_domain"] == "reddit.com"
    assert row["properties"]["utm_campaign"] == "launch_post_1"
    assert "ip_day_hash" in row["properties"]


def test_batch_and_envelope_ids(aclient: TestClient) -> None:
    r = _post(
        aclient,
        {
            "visitor_id": V2,
            "session_id": S1,
            "events": [{"event": "copy_draft", "properties": {"track": "EPFO"}}, {"event": "download"}],
        },
    )
    assert r.status_code == 202
    assert r.json()["accepted"] == 2
    assert all(e["visitor_id"] == V2 for e in _events(aclient))




def test_unknown_and_server_only_events_rejected(aclient: TestClient) -> None:
    for name in ("draft_succeeded", "gate_completed", "feedback", "made_up_event", ""):
        r = _post(aclient, {"event": name, "visitor_id": V1})
        assert r.status_code == 422, (name, r.text)
    assert _events(aclient) == []


def test_invalid_json_and_oversize_and_too_many(aclient: TestClient) -> None:
    r = aclient.post("/api/v1/events", content=b"{not json", headers={"Content-Type": "text/plain"})
    assert r.status_code == 400
    big = {"event": "page_view", "properties": {"utm_source": "x" * 9000}}
    assert _post(aclient, big).status_code == 413
    many = {"events": [{"event": "download"}] * 11}
    assert _post(aclient, many).status_code == 400
    assert _post(aclient, {"events": []}).status_code == 400
    assert _events(aclient) == []


def test_invalid_ids_are_dropped_not_stored(aclient: TestClient) -> None:
    r = _post(aclient, {"event": "download", "visitor_id": "rahul@example.com", "session_id": "<script>"})
    assert r.status_code == 202
    row = _events(aclient)[-1]
    assert row["visitor_id"] is None and row["session_id"] is None


def test_events_endpoint_is_rate_limited(aclient: TestClient) -> None:
    codes = [_post(aclient, {"event": "download", "visitor_id": V1}).status_code for _ in range(61)]
    assert codes[:60] == [202] * 60
    assert codes[60] == 429


# ---------------------------------------------------------------- PII guard


def test_pii_guard_drops_identifiers_and_unknown_keys() -> None:
    props = sanitize_properties(
        "page_view",
        {
            "utm_source": "reddit",
            "utm_campaign": "9876543210",  # phone-like
            "utm_medium": "mail me at person@example.com",
            "summary": "my PF claim text",  # not allowlisted
            "complaint": "UAN 100123456789",
            "ip": "203.0.113.9",
        },
    )
    assert props == {"utm_source": "reddit"}


def test_pii_guard_redacts_feedback_comment() -> None:
    props = sanitize_properties(
        "feedback",
        {"helpful": True, "comment": "Call me on 9876543210 or mail me at a.b@example.com " + "x" * 300},
    )
    assert "9876543210" not in props["comment"]
    assert "a.b@example.com" not in props["comment"]
    assert len(props["comment"]) <= 200


def test_property_types_are_enforced() -> None:
    props = sanitize_properties(
        "draft_succeeded",
        {"latency_ms": "fast", "citations": -1, "validator_retry": "yes", "llm_used": True},
    )
    assert props == {"llm_used": True}
    cold = sanitize_properties("cold_start_shown", {"wait_seconds": 12.345, "outcome": "ready"})
    assert cold == {"wait_seconds": 12.35, "outcome": "ready"}


def test_daily_ip_hash_rotates_and_hides_ip() -> None:
    d1 = datetime(2026, 12, 1, tzinfo=UTC)
    d2 = datetime(2026, 12, 2, tzinfo=UTC)
    h1 = daily_ip_hash("203.0.113.9", "salt", now=d1)
    assert h1 and "203.0.113.9" not in h1
    assert h1 == daily_ip_hash("203.0.113.9", "salt", now=d1)
    assert h1 != daily_ip_hash("203.0.113.9", "salt", now=d2)
    assert h1 != daily_ip_hash("203.0.113.9", "other-salt", now=d1)


def test_server_side_gate_event_has_no_complaint_text(aclient: TestClient) -> None:
    secret = "My UAN 100123456789 phone 9876543210 employer did not deposit PF"
    r = aclient.post(
        "/api/v1/gate",
        json={"track": "EPFO", "summary": secret, "claim_type": "form19", "claim_status": "pending"},
        headers={"X-Visitor-Id": V1, "X-Session-Id": S1},
    )
    assert r.status_code == 200, r.text
    rows = [e for e in _events(aclient) if e["event"] == "gate_completed"]
    assert len(rows) == 1
    row = rows[0]
    assert row["visitor_id"] == V1
    blob = json.dumps(row["properties"])
    assert "employer" not in blob and "100123456789" not in blob and "9876543210" not in blob
    assert row["properties"]["track"] == "EPFO"
    assert row["properties"]["status"]


def test_draft_records_requested_and_succeeded(aclient: TestClient) -> None:
    r = aclient.post(
        "/api/v1/draft",
        json={"track": "RBI", "summary": "ATM cash not dispensed", "entity_type": "bank"},
        headers={"X-Visitor-Id": V3, "X-Session-Id": S1},
    )
    assert r.status_code == 200, r.text
    names = [e["event"] for e in _events(aclient)]
    assert "draft_requested" in names and "draft_succeeded" in names
    ok = [e for e in _events(aclient) if e["event"] == "draft_succeeded"][0]
    assert ok["properties"]["provider"]
    assert isinstance(ok["properties"]["latency_ms"], int)
    assert isinstance(ok["properties"]["citations"], int)
    assert ok["properties"]["validator_retry"] is False


def test_feedback_is_recorded_with_redacted_comment(aclient: TestClient) -> None:
    r = aclient.post(
        "/api/v1/feedback",
        json={"track": "RBI", "helpful": False, "comment": "Wrong bank, call 9876543210"},
        headers={"X-Visitor-Id": V1},
    )
    assert r.status_code == 200
    fb = [e for e in _events(aclient) if e["event"] == "feedback"]
    assert len(fb) == 1
    assert fb[0]["properties"]["helpful"] is False
    assert "9876543210" not in fb[0]["properties"]["comment"]


# ---------------------------------------------------------------- admin auth


def test_admin_metrics_requires_token(aclient: TestClient) -> None:
    assert aclient.get("/api/v1/admin/metrics").status_code == 401
    assert (
        aclient.get("/api/v1/admin/metrics", headers={"Authorization": "Bearer wrong"}).status_code
        == 401
    )
    ok = aclient.get("/api/v1/admin/metrics", headers={"Authorization": f"Bearer {TOKEN}"})
    assert ok.status_code == 200, ok.text
    assert ok.headers["cache-control"] == "no-store"
    assert (
        aclient.get("/api/v1/admin/metrics?days=30", headers={"X-Admin-Token": TOKEN}).status_code
        == 200
    )
    assert (
        aclient.get("/api/v1/admin/metrics?days=14", headers={"X-Admin-Token": TOKEN}).status_code
        == 422
    )


def test_admin_metrics_closed_when_token_not_configured(aclient: TestClient) -> None:
    aclient.app.state.settings.admin_token = None
    assert aclient.get("/api/v1/admin/metrics", headers={"Authorization": "Bearer "}).status_code == 401
    assert aclient.get("/api/v1/admin/metrics", headers={"X-Admin-Token": "None"}).status_code == 401


# ---------------------------------------------------------------- metrics math


def _e(ts, event, visitor, session=None, **props):
    return {"ts": ts, "event": event, "visitor_id": visitor, "session_id": session, "properties": props}


def test_percentile() -> None:
    assert percentile([], 0.5) is None
    assert percentile([10], 0.95) == 10
    assert percentile([100, 200, 300, 400, 500], 0.5) == 300
    assert percentile([100, 200, 300, 400, 500], 0.95) == 480


def test_compute_metrics_on_seeded_events() -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    t = now - timedelta(days=1)
    old = now - timedelta(days=40)
    events = [
        # visitor 1: full journey
        _e(t, "page_view", V1, S1, referrer_domain="reddit.com", utm_source="reddit"),
        _e(t, "gate_started", V1, S1, track="EPFO"),
        _e(t, "gate_completed", V1, S1, track="EPFO", status="eligible", reason_code="A", recommended_channel="EPFIGMS"),
        _e(t, "draft_requested", V1, S1),
        _e(t, "draft_succeeded", V1, S1, provider="gemini_draft_1", latency_ms=1000, citations=3, validator_retry=False, llm_used=True),
        _e(t, "copy_draft", V1, S1),
        _e(t, "feedback", V1, S1, helpful=True, comment="Very helpful", track="EPFO"),
        _e(t, "followup_requested", V1, S1),
        _e(t, "followup_succeeded", V1, S1),
        # visitor 2: stops after gate (wait)
        _e(t, "page_view", V2, "session-bbbb-0002"),
        _e(t, "gate_started", V2, "session-bbbb-0002"),
        _e(t, "gate_completed", V2, "session-bbbb-0002", track="RBI", status="wait", reason_code="B", recommended_channel="WAIT_FOR_RE"),
        _e(t, "draft_requested", V2, "session-bbbb-0002"),
        _e(t, "draft_succeeded", V2, "session-bbbb-0002", provider="tristack_nova_lite", latency_ms=3000, citations=2, validator_retry=True, llm_used=True),
        _e(t, "download", V2, "session-bbbb-0002"),
        _e(t, "feedback", V2, "session-bbbb-0002", helpful=False, track="RBI"),
        # visitor 3: visits only, hits a limit, sees cold start
        _e(t, "page_view", V3, "session-cccc-0003", utm_source="reddit"),
        _e(t, "rate_limited", V3, "session-cccc-0003", kind="daily_limit"),
        _e(t, "cold_start_shown", V3, "session-cccc-0003", wait_seconds=20),
        _e(t, "cold_start_shown", V3, "session-cccc-0003", wait_seconds=30),
        _e(t, "draft_requested", V3, "session-cccc-0003"),
        _e(t, "draft_failed", V3, "session-cccc-0003", error_class="providers_exhausted"),
        _e(t, "gate_completed", V3, "session-cccc-0003", track="RBI", status="out_of_scope", reason_code="C", recommended_channel="SEBI_SCORES"),
        # returning visitor: V1 seen long before the window
        _e(old, "page_view", V1, "session-old-000001"),
    ]
    m = compute_metrics(events, days=7, now=now, first_seen={V1: old, V2: t, V3: t})

    assert m["totals"]["unique_visitors"] == 3
    assert m["totals"]["sessions"] == 3
    assert m["totals"]["new_visitors"] == 2
    assert m["totals"]["returning_visitors"] == 1
    assert len(m["daily"]) == 8  # 7 days back through today, gaps filled
    assert sum(d["visitors"] for d in m["daily"]) == 3
    assert sum(w["visitors"] for w in m["weekly"]) >= 3

    steps = {s["step"]: s for s in m["funnel"]}
    assert [s["step"] for s in m["funnel"]] == [
        "visit",
        "gate_started",
        "gate_completed",
        "draft_requested",
        "draft_succeeded",
        "copied_or_downloaded",
        "feedback",
    ]
    assert steps["visit"]["visitors"] == 3
    assert steps["gate_started"]["visitors"] == 2
    assert steps["gate_started"]["conversion_from_prev_pct"] == 66.7
    assert steps["gate_started"]["drop_off_from_prev_pct"] == 33.3
    assert steps["draft_requested"]["visitors"] == 3
    assert steps["draft_succeeded"]["visitors"] == 2
    assert steps["copied_or_downloaded"]["visitors"] == 2
    assert steps["feedback"]["visitors"] == 2

    assert m["gate"]["completed"] == 3
    assert m["gate"]["out_of_scope_pct"] == 33.3
    assert m["gate"]["wait_pct"] == 33.3
    assert {r["key"] for r in m["gate"]["by_track"]} == {"EPFO", "RBI"}

    d = m["drafts"]
    assert d["succeeded"] == 2 and d["failed"] == 1
    assert d["error_rate_pct"] == 33.3
    assert d["latency_p50_ms"] == 2000
    assert d["validator_retry_rate_pct"] == 50.0
    assert d["fallback_share_pct"] == 50.0
    assert {r["key"]: r["count"] for r in d["provider_share"]} == {
        "gemini_draft_1": 1,
        "tristack_nova_lite": 1,
    }

    assert m["followups"]["usage_rate_pct"] == 50.0
    assert m["friction"]["rate_limited"] == 1
    assert m["friction"]["rate_limited_by_kind"] == {"daily_limit": 1}
    assert m["friction"]["cold_starts"] == 2
    assert m["friction"]["cold_start_avg_wait_seconds"] == 25.0
    assert m["feedback"]["up_rate_pct"] == 50.0
    assert m["feedback"]["recent_comments"][0]["comment"] == "Very helpful"
    refs = {r["key"]: r["count"] for r in m["acquisition"]["referrers"]}
    assert refs == {"direct": 2, "reddit.com": 1}
    assert m["acquisition"]["utm_sources"][0] == {"key": "reddit", "count": 2, "share_pct": 100.0}
    assert m["output_usage"] == {"copy_draft": 1, "download": 1}


def test_events_outside_window_are_excluded() -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    events = [
        _e(now - timedelta(days=2), "page_view", V1, S1),
        _e(now - timedelta(days=10), "page_view", V2, S1),
    ]
    assert compute_metrics(events, days=7, now=now)["totals"]["unique_visitors"] == 1
    assert compute_metrics(events, days=30, now=now)["totals"]["unique_visitors"] == 2


def test_rate_limited_requests_are_counted_and_response_preserved(aclient: TestClient) -> None:
    settings = aclient.app.state.settings
    original = settings.gate_ip_hourly
    settings.gate_ip_hourly = 1
    try:
        body = {"track": "EPFO", "summary": "claim pending", "claim_type": "form19"}
        assert aclient.post("/api/v1/gate", json=body).status_code == 200
        r = aclient.post("/api/v1/gate", json=body)
        assert r.status_code == 429
        assert "detail" in r.json()
        assert r.headers.get("retry-after")
    finally:
        settings.gate_ip_hourly = original
    rl = [e for e in _events(aclient) if e["event"] == "rate_limited"]
    assert len(rl) == 1
    assert rl[0]["properties"]["kind"] == "rate_limit"
    assert rl[0]["properties"]["endpoint"] == "gate"
