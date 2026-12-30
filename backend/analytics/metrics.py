"""Pure metric calculations over analytics events (no I/O, easy to unit test)."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30), "IST")

FUNNEL_STEPS: list[tuple[str, frozenset[str]]] = [
    ("visit", frozenset({"page_view"})),
    ("gate_started", frozenset({"gate_started"})),
    ("gate_completed", frozenset({"gate_completed"})),
    ("draft_requested", frozenset({"draft_requested"})),
    ("draft_succeeded", frozenset({"draft_succeeded"})),
    ("copied_or_downloaded", frozenset({"copy_draft", "download"})),
    ("feedback", frozenset({"feedback"})),
]


def _props(e: dict[str, Any]) -> dict[str, Any]:
    p = e.get("properties")
    return p if isinstance(p, dict) else {}


def actor(e: dict[str, Any]) -> str | None:
    """Stable identity for counting people: visitor id, else session, else daily IP hash."""
    if e.get("visitor_id"):
        return "v:" + e["visitor_id"]
    if e.get("session_id"):
        return "s:" + e["session_id"]
    h = _props(e).get("ip_day_hash")
    return "i:" + h if h else None


def _pct(num: float, den: float) -> float | None:
    return round(100.0 * num / den, 1) if den else None


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return round(vals[0], 1)
    pos = (len(vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(vals) - 1)
    frac = pos - lo
    return round(vals[lo] + (vals[hi] - vals[lo]) * frac, 1)


def _local(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return ts.astimezone(IST)


def _breakdown(events: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    c = Counter(str(_props(e).get(key) or "unknown") for e in events)
    total = sum(c.values())
    return [
        {"key": k, "count": n, "share_pct": _pct(n, total)}
        for k, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def compute_metrics(
    events: list[dict[str, Any]],
    *,
    days: int,
    now: datetime,
    first_seen: dict[str, datetime] | None = None,
) -> dict[str, Any]:
    """Compute dashboard metrics for events inside [now - days, now]."""
    start = now - timedelta(days=days)
    window = [e for e in events if start <= e["ts"] <= now + timedelta(minutes=5)]
    first_seen = first_seen or {}

    by_event: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in window:
        by_event[e["event"]].append(e)

    # ---- visitors / sessions -------------------------------------------------
    visitors = {a for e in window if (a := actor(e)) and a.startswith("v:")}
    sessions = {e["session_id"] for e in window if e.get("session_id")}

    daily: dict[str, dict[str, set[str]]] = defaultdict(lambda: {"v": set(), "s": set()})
    weekly: dict[str, dict[str, set[str]]] = defaultdict(lambda: {"v": set(), "s": set()})
    daily_counts: dict[str, Counter] = defaultdict(Counter)
    for e in window:
        lt = _local(e["ts"])
        d = lt.date().isoformat()
        wk = (lt.date() - timedelta(days=lt.weekday())).isoformat()
        a = actor(e)
        if a and a.startswith("v:"):
            daily[d]["v"].add(a)
            weekly[wk]["v"].add(a)
        if e.get("session_id"):
            daily[d]["s"].add(e["session_id"])
            weekly[wk]["s"].add(e["session_id"])
        daily_counts[d][e["event"]] += 1

    # Fill every day in range so charts have no gaps.
    day_list: list[str] = []
    cursor = _local(start).date()
    end_day = _local(now).date()
    while cursor <= end_day:
        day_list.append(cursor.isoformat())
        cursor += timedelta(days=1)

    daily_series = [
        {
            "day": d,
            "visitors": len(daily[d]["v"]) if d in daily else 0,
            "sessions": len(daily[d]["s"]) if d in daily else 0,
            "page_views": daily_counts[d]["page_view"],
            "gate_completed": daily_counts[d]["gate_completed"],
            "drafts_succeeded": daily_counts[d]["draft_succeeded"],
            "drafts_failed": daily_counts[d]["draft_failed"],
        }
        for d in day_list
    ]
    weekly_series = [
        {"week_start": w, "visitors": len(v["v"]), "sessions": len(v["s"])}
        for w, v in sorted(weekly.items())
    ]

    new_visitors = 0
    returning_visitors = 0
    for a in visitors:
        vid = a[2:]
        fs = first_seen.get(vid)
        if fs is not None and fs < start:
            returning_visitors += 1
        else:
            new_visitors += 1

    # ---- funnel (distinct visitors per step) ----------------------------------
    funnel = []
    prev: int | None = None
    top: int | None = None
    for name, names in FUNNEL_STEPS:
        actors = {a for n in names for e in by_event.get(n, []) if (a := actor(e))}
        count = len(actors)
        if top is None:
            top = count
        funnel.append(
            {
                "step": name,
                "visitors": count,
                "events": sum(len(by_event.get(n, [])) for n in names),
                "conversion_from_prev_pct": 100.0 if prev is None else _pct(count, prev),
                "drop_off_from_prev_pct": None
                if prev is None
                else (round(100.0 - 100.0 * count / prev, 1) if prev else None),
                "conversion_from_top_pct": _pct(count, top) if top else None,
            }
        )
        prev = count

    # ---- gate mix ------------------------------------------------------------
    gates = by_event.get("gate_completed", [])
    statuses = Counter(str(_props(e).get("status") or "unknown") for e in gates)

    # ---- drafts --------------------------------------------------------------
    ok = by_event.get("draft_succeeded", [])
    failed = by_event.get("draft_failed", [])
    lat = [float(_props(e)["latency_ms"]) for e in ok if isinstance(_props(e).get("latency_ms"), int | float)]
    llm_ok = [e for e in ok if _props(e).get("llm_used") is True]
    retries = sum(1 for e in llm_ok if _props(e).get("validator_retry") is True)
    providers = _breakdown(ok, "provider")

    # ---- follow-ups ----------------------------------------------------------
    fu_req = len(by_event.get("followup_requested", []))
    fu_ok = len(by_event.get("followup_succeeded", []))
    drafters = {a for e in ok if (a := actor(e))}
    fu_users = {a for e in by_event.get("followup_requested", []) if (a := actor(e))}

    # ---- friction ------------------------------------------------------------
    rl = by_event.get("rate_limited", [])
    rl_kinds = Counter(str(_props(e).get("kind") or "unknown") for e in rl)
    cold = by_event.get("cold_start_shown", [])
    waits = [
        float(_props(e)["wait_seconds"])
        for e in cold
        if isinstance(_props(e).get("wait_seconds"), int | float)
    ]
    fe_errors = by_event.get("frontend_error", [])

    # ---- feedback ------------------------------------------------------------
    fb = by_event.get("feedback", [])
    up = sum(1 for e in fb if _props(e).get("helpful") is True)
    down = sum(1 for e in fb if _props(e).get("helpful") is False)
    comments = [
        {
            "ts": e["ts"].isoformat(),
            "helpful": _props(e).get("helpful"),
            "track": _props(e).get("track"),
            "comment": _props(e).get("comment"),
        }
        for e in reversed(fb)
        if _props(e).get("comment")
    ][:20]

    # ---- acquisition ---------------------------------------------------------
    pv = by_event.get("page_view", [])
    referrers = Counter(str(_props(e).get("referrer_domain") or "direct") for e in pv)
    utm_sources = Counter(str(_props(e)["utm_source"]) for e in pv if _props(e).get("utm_source"))
    utm_campaigns = Counter(
        str(_props(e)["utm_campaign"]) for e in pv if _props(e).get("utm_campaign")
    )

    def _top(c: Counter) -> list[dict[str, Any]]:
        total = sum(c.values())
        return [
            {"key": k, "count": n, "share_pct": _pct(n, total)}
            for k, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        ]

    return {
        "days": days,
        "generated_at": now.isoformat(),
        "window_start": start.isoformat(),
        "timezone": "Asia/Kolkata",
        "totals": {
            "events": len(window),
            "unique_visitors": len(visitors),
            "sessions": len(sessions),
            "page_views": len(pv),
            "new_visitors": new_visitors,
            "returning_visitors": returning_visitors,
            "drafts_succeeded": len(ok),
            "drafts_failed": len(failed),
        },
        "daily": daily_series,
        "weekly": weekly_series,
        "funnel": funnel,
        "gate": {
            "completed": len(gates),
            "by_track": _breakdown(gates, "track"),
            "by_status": _breakdown(gates, "status"),
            "by_reason_code": _breakdown(gates, "reason_code"),
            "by_channel": _breakdown(gates, "recommended_channel"),
            "out_of_scope_pct": _pct(statuses.get("out_of_scope", 0), len(gates)),
            "wait_pct": _pct(statuses.get("wait", 0), len(gates)),
        },
        "drafts": {
            "requested": len(by_event.get("draft_requested", [])),
            "succeeded": len(ok),
            "failed": len(failed),
            "success_rate_pct": _pct(len(ok), len(ok) + len(failed)),
            "error_rate_pct": _pct(len(failed), len(ok) + len(failed)),
            "latency_p50_ms": percentile(lat, 0.5),
            "latency_p95_ms": percentile(lat, 0.95),
            "provider_share": providers,
            "fallback_share_pct": _pct(
                sum(
                    1
                    for e in llm_ok
                    if not str(_props(e).get("provider") or "gemini_").startswith("gemini_")
                ),
                len(llm_ok),
            ),
            "validator_retry_rate_pct": _pct(retries, len(llm_ok)),
            "failures_by_class": _breakdown(failed, "error_class"),
            "avg_citations": round(
                sum(float(_props(e).get("citations") or 0) for e in ok) / len(ok), 2
            )
            if ok
            else None,
        },
        "followups": {
            "requested": fu_req,
            "succeeded": fu_ok,
            "failed": len(by_event.get("followup_failed", [])),
            "usage_rate_pct": _pct(len(fu_users & drafters), len(drafters)),
        },
        "friction": {
            "rate_limited": len(rl),
            "rate_limited_by_kind": dict(rl_kinds),
            "cold_starts": len(cold),
            "cold_start_avg_wait_seconds": round(sum(waits) / len(waits), 1) if waits else None,
            "frontend_errors": len(fe_errors),
            "frontend_errors_by_kind": _breakdown(fe_errors, "kind"),
        },
        "feedback": {
            "total": len(fb),
            "up": up,
            "down": down,
            "up_rate_pct": _pct(up, up + down),
            "recent_comments": comments,
        },
        "acquisition": {
            "referrers": _top(referrers),
            "utm_sources": _top(utm_sources),
            "utm_campaigns": _top(utm_campaigns),
        },
        "output_usage": {
            "copy_draft": len(by_event.get("copy_draft", [])),
            "download": len(by_event.get("download", [])),
        },
    }
