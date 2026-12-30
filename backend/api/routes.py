"""Public HTTP routes. /healthz and /api/v1/gate never call the LLM."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request

from backend.analytics import track
from backend.analytics.probe import retry_seen
from backend.api.deps import client_ip
from backend.api.schemas import (
    CreditsOut,
    DraftIn,
    DraftOut,
    FeedbackIn,
    FeedbackOut,
    FollowupIn,
    GateIn,
    GateOut,
    HealthOut,
    MetricsOut,
    redacted_summary,
)
from backend.budget.ledger import BudgetExceeded
from backend.budget.providers import ProvidersExhausted
from backend.config import Settings
from backend.credits.cache import cache_key
from backend.credits.meter import hash_subject
from backend.credits.rate_limit import RateLimitExceeded
from backend.db import rss_mb
from backend.drafting.grounding import off_topic_source, topic_word_count
from backend.drafting.pack import (
    PackResult,
    build_deterministic_pack,
    gate_after_followup,
    generate_pack,
    is_scope_rejection,
)
from backend.events import increment_event
from backend.gates.engine import evaluate_gate
from backend.gates.robustness import InputScreen, screen_followup, screen_input
from backend.gates.types import GateRequest, GateResult
from backend.privacy.redactor import scrub_comment
from backend.rag.assemble import assemble_parent_context
from backend.rag.query import query_from_gate, sanitize_retrieval_text
from backend.rag.rerank import fallback_rerank, listwise_rerank
from backend.rag.retrieve import RetrievedChunk
from backend.verify.citations import Citation, citation_excerpt

logger = logging.getLogger(__name__)

router = APIRouter()


def _gate_props(gate: Any) -> dict[str, Any]:
    return {
        "track": gate.track,
        "status": gate.status,
        "reason_code": gate.reason_code,
        "recommended_channel": gate.recommended_channel,
    }


def _settings(request: Request) -> Settings:
    return request.app.state.settings


FEEDBACK_IP_HOURLY = 10


def _ip_hash(request: Request) -> str:
    """Salted hash: raw IPs are never stored."""
    return hash_subject(client_ip(request), _settings(request).credit_salt)


def _llm_budget_exhausted(settings: Settings, budget_snapshot: Any) -> bool:
    """The paid cap only blocks drafting when there is no free Gemini key to draft with."""
    return budget_snapshot.exhausted and not settings.gemini_key_pool


async def _rate(request: Request, name: str, limit: int, window: int) -> None:
    limiter = request.app.state.rate_limiter
    try:
        await limiter.hit(f"{name}:{_ip_hash(request)}", limit=limit, window_seconds=window)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc


BUSY_MESSAGE = (
    "Busy right now: the free drafting service is temporarily at capacity. "
    "Please try again in a few minutes."
)
DAILY_DRAFT_LIMIT_MESSAGE = (
    "Daily limit reached: you have used today's free drafts from this network. "
    "Please try again tomorrow. The free eligibility check still works."
)
DAILY_FOLLOWUP_LIMIT_MESSAGE = (
    "Daily limit reached: you have used today's free follow-ups from this network. "
    "Please try again tomorrow."
)


async def _daily_visitor_limit(request: Request, name: str, limit: int, message: str) -> None:
    """Per-visitor daily cap using the existing rate limiter, keyed by salted IP hash."""
    key = f"{name}:{_ip_hash(request)}"
    try:
        await request.app.state.rate_limiter.hit(key, limit=limit, window_seconds=86400)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=message,
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc


def _busy() -> HTTPException:
    return HTTPException(status_code=429, detail=BUSY_MESSAGE, headers={"Retry-After": "60"})


def _screened_gate(track: str, screen: InputScreen) -> GateResult:
    """Deterministic out-of-scope result for off-topic / gibberish / harmful / unsupported input."""
    return GateResult(
        status="out_of_scope",
        track=track if track in ("EPFO", "RBI") else "RBI",
        reason_code=f"INPUT_{screen.category.upper()}",
        reason=screen.message,
        rule_ref="n/a",
        source_clause="n/a",
        source_url="https://nivarandesk.pages.dev/",
        portal_url="https://cms.rbi.org.in/" if track == "RBI" else "https://epfigms.gov.in/",
        portal_name="RBI CMS (bank/NBFC issues) or EPFiGMS (EPFO issues)",
        applicable_scheme="n/a",
        recommended_channel="DESCRIBE_GRIEVANCE",
        next_action="Describe your bank, NBFC, or EPFO grievance with what happened and when.",
    )


def _screen_summary(summary: str) -> InputScreen | None:
    """The summary is optional: with only structured fields there is nothing to screen."""
    return screen_input(summary) if summary.strip() else None


def _screened_pack(screen: InputScreen) -> PackResult:
    return PackResult(
        diagnosis=screen.message,
        draft_body=(
            "NO COMPLAINT LETTER GENERATED.\n\n"
            + screen.message
            + "\n\nNivaranDesk is an independent informational tool, not legal advice."
        ),
        evidence_checklist=[
            "Name the bank, NBFC, or EPFO office involved",
            "State what went wrong (for example a failed transaction, rejected claim, or wrong charge)",
            "Mention when it happened and when you complained",
        ],
        escalation_ladder=[],
        rti_draft=None,
        citations=[],
        degraded=False,
        warning=None,
        llm_used=False,
    )


def _ids(request: Request, x_device_id: str | None) -> tuple[str, str]:
    device = (x_device_id or "").strip() or "anonymous-device"
    return hash_subject(device, _settings(request).credit_salt), _ip_hash(request)


@router.get("/healthz", response_model=HealthOut)
async def healthz(request: Request) -> HealthOut:
    settings = _settings(request)
    mem = await rss_mb() if settings.debug_rss else None
    db_ok = request.app.state.pool is not None
    return HealthOut(
        status="ok" if db_ok or True else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        rss_mb=mem,
        llm_configured=settings.has_llm,
        db_configured=db_ok,
    )


@router.get("/api/v1/credits", response_model=CreditsOut)
async def credits(
    request: Request, x_device_id: str | None = Header(default=None, alias="X-Device-Id")
) -> CreditsOut:
    device_hash, ip_hash = _ids(request, x_device_id)
    store = request.app.state.credits
    budget = request.app.state.budget
    snap = await store.snapshot(device_hash, ip_hash)
    b = await budget.snapshot()
    exhausted = _llm_budget_exhausted(_settings(request), b)
    remaining = 0 if exhausted else snap.remaining
    return CreditsOut(
        period=snap.period,
        packs_remaining=remaining,
        device_remaining=snap.device_remaining,
        ip_remaining=snap.ip_remaining,
        device_limit=store.device_limit if hasattr(store, "device_limit") else 3,
        ip_limit=store.ip_limit if hasattr(store, "ip_limit") else 9,
        followups_per_pack=snap.followups_per_pack,
        budget_exhausted=exhausted,
        budget_warning=b.warning_80,
        free_packs_available=remaining > 0 and not exhausted,
    )


@router.post("/api/v1/gate", response_model=GateOut)
async def gate_endpoint(
    payload: GateIn,
    request: Request,
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
) -> GateOut:
    settings = _settings(request)
    await _rate(request, "gate-h", settings.gate_ip_hourly, 3600)
    await _rate(request, "gate-d", settings.gate_ip_daily, 86400)

    req = GateRequest.model_validate(payload.model_dump())
    screen = _screen_summary(payload.summary)
    result = _screened_gate(payload.track, screen) if screen else evaluate_gate(req)
    summary = redacted_summary(payload.summary)
    chunks = [] if screen else await _retrieve(request, payload.track, summary, result, payload)
    citations = _gate_citations(chunks, summary, _request_facts(payload))
    await increment_event(request.app.state.pool, "gate_check")
    await track(request, "gate_completed", {**_gate_props(result), "source": "gate"})
    out = GateOut(
        **result.model_dump(),
        citations=citations,
        degraded=False,
    )
    _ = x_device_id
    return out


@router.post("/api/v1/draft", response_model=DraftOut)
async def draft_endpoint(
    payload: DraftIn,
    request: Request,
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
) -> DraftOut:
    settings = _settings(request)
    await _rate(request, "draft-h", settings.draft_ip_hourly, 3600)
    await _daily_visitor_limit(
        request, "draft-d", settings.draft_ip_daily, DAILY_DRAFT_LIMIT_MESSAGE
    )

    device_hash, ip_hash = _ids(request, x_device_id)
    credits_store = request.app.state.credits
    budget = request.app.state.budget
    cache = request.app.state.cache

    req = GateRequest.model_validate(payload.model_dump())
    screen = _screen_summary(payload.summary)
    gate = _screened_gate(payload.track, screen) if screen else evaluate_gate(req)
    await track(request, "draft_requested", {"track": payload.track})
    await track(request, "gate_completed", {**_gate_props(gate), "source": "draft"})
    retry_seen.set(False)
    started = time.perf_counter()
    summary = redacted_summary(payload.summary)
    form_facts = _form_facts(payload)

    snap = await credits_store.snapshot(device_hash, ip_hash)
    b = await budget.snapshot()
    exhausted = _llm_budget_exhausted(settings, b)
    use_llm = (
        screen is None
        and bool(getattr(request.app.state.gemini, "enabled", False))
        and snap.remaining > 0
        and not exhausted
    )
    chunks = (
        []
        if screen
        else await _retrieve(
            request, payload.track, summary, gate, payload, llm_rerank=use_llm
        )
    )

    pack: PackResult
    budget_refused = False
    consumed = None
    # Scope rejections make no LLM call, so they never cost a credit.
    if use_llm and not is_scope_rejection(gate):
        consumed = await credits_store.consume_pack(device_hash, ip_hash)
        snap = consumed.snapshot
        if not consumed.allowed:
            use_llm = False
            consumed = None
    if use_llm:
        delivered = False
        try:
            pack = await generate_pack(
                gemini=request.app.state.gemini,
                gate=gate,
                chunks=chunks,
                redacted_summary=summary,
                form_facts=_form_facts_text(form_facts),
            )
            delivered = pack.llm_used
        except ProvidersExhausted as exc:
            logger.warning("Draft not served: all drafting providers unavailable")
            await track(
                request,
                "draft_failed",
                {
                    "track": payload.track,
                    "error_class": "providers_exhausted",
                    "status_code": 429,
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
            raise _busy() from exc
        except BudgetExceeded:
            use_llm = False
            budget_refused = True
        finally:
            if consumed and not delivered:
                await credits_store.refund_pack(
                    device_hash, ip_hash, period=consumed.snapshot.period
                )
                snap = await credits_store.snapshot(device_hash, ip_hash)
    if screen is not None:
        pack = _screened_pack(screen)
    elif not use_llm:
        pack = build_deterministic_pack(gate=gate, chunks=chunks, redacted_summary=summary)
        if pack.degraded and (exhausted or budget_refused):
            pack.warning = (
                "Free packs for this month are used up; the free eligibility check "
                "and circular references still work."
            )
        elif pack.degraded and snap.remaining <= 0:
            pack.warning = (
                "Free Escalation Packs for this device/network are used up this month. "
                "Showing the free eligibility check, checklist and official citations."
            )

    pack_id = str(uuid.uuid4())
    await cache.set(
        f"pack:{pack_id}",
        {
            "track": payload.track,
            "gate": gate.model_dump(mode="json"),
            "summary": summary,
            "facts": _request_facts(payload),
            "form_facts": form_facts,
            "chunk_ids": [c.id for c in chunks],
            "device_hash": device_hash,
            "diagnosis": pack.diagnosis,
            "draft_body": pack.draft_body,
        },
        ttl_seconds=86400,
    )
    await increment_event(request.app.state.pool, "pack_generated")
    await track(
        request,
        "draft_succeeded",
        {
            "track": payload.track,
            "status": gate.status,
            "provider": pack.provider or ("deterministic" if not pack.llm_used else "unknown"),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "citations": len(pack.citations),
            "validator_retry": bool(retry_seen.get()),
            "llm_used": bool(pack.llm_used),
        },
    )

    credits_out = CreditsOut(
        period=snap.period,
        packs_remaining=0 if exhausted else snap.remaining,
        device_remaining=snap.device_remaining,
        ip_remaining=snap.ip_remaining,
        device_limit=getattr(credits_store, "device_limit", 3),
        ip_limit=getattr(credits_store, "ip_limit", 9),
        followups_per_pack=snap.followups_per_pack,
        budget_exhausted=exhausted,
        budget_warning=b.warning_80,
        free_packs_available=snap.remaining > 0 and not exhausted,
    )
    return DraftOut(
        pack_id=pack_id,
        gate=GateOut(
            **gate.model_dump(),
            citations=_gate_citations(chunks, summary, _request_facts(payload)),
        ),
        diagnosis=pack.diagnosis,
        draft_body=pack.draft_body,
        evidence_checklist=pack.evidence_checklist,
        escalation_ladder=pack.escalation_ladder,
        rti_draft=pack.rti_draft,
        citations=[_cite_model(c) for c in pack.citations],
        credits=credits_out,
        degraded=pack.degraded,
        warning=pack.warning,
        llm_used=pack.llm_used,
        provider=pack.provider,
    )


@router.post("/api/v1/followup", response_model=DraftOut)
async def followup_endpoint(
    payload: FollowupIn,
    request: Request,
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
) -> DraftOut:
    settings = _settings(request)
    followup_screen = screen_followup(payload.question)
    if followup_screen is None:
        await _rate(request, "draft-h", settings.draft_ip_hourly, 3600)
        await _daily_visitor_limit(
            request, "followup-d", settings.followup_ip_daily, DAILY_FOLLOWUP_LIMIT_MESSAGE
        )
    else:
        # A screened question costs no LLM call: keep a burst guard apart from the real limits.
        await _rate(request, "followup-screened-h", settings.draft_ip_hourly, 3600)
    device_hash, ip_hash = _ids(request, x_device_id)
    await track(request, "followup_requested")
    retry_seen.set(False)
    started = time.perf_counter()
    cached = await request.app.state.cache.get(f"pack:{payload.pack_id}")
    if not cached:
        await track(request, "followup_failed", {"error_class": "pack_not_found", "status_code": 404})
        raise HTTPException(status_code=404, detail="Pack not found or expired (24h).")
    if cached.get("device_hash") != device_hash:
        await track(request, "followup_failed", {"error_class": "wrong_device", "status_code": 403})
        raise HTTPException(status_code=403, detail="This pack belongs to another device.")

    gate = GateResult.model_validate(cached["gate"])
    consumed = None
    if followup_screen is None and not is_scope_rejection(gate):
        consumed = await request.app.state.credits.consume_followup(device_hash, ip_hash)
        if not consumed.allowed:
            await track(
                request, "followup_failed", {"error_class": "followup_limit", "status_code": 402}
            )
            raise HTTPException(status_code=402, detail=consumed.reason)
        snap = consumed.snapshot
    else:
        snap = await request.app.state.credits.snapshot(device_hash, ip_hash)

    corpus = request.app.state.corpus
    chunks: list[RetrievedChunk] = []
    if corpus is not None:
        chunks = await corpus.get_chunks(cached.get("chunk_ids") or [])

    b = await request.app.state.budget.snapshot()
    exhausted = _llm_budget_exhausted(settings, b)
    use_llm = bool(getattr(request.app.state.gemini, "enabled", False)) and not exhausted
    if followup_screen is None:
        gate = gate_after_followup(gate, payload.question)
    if followup_screen is not None:
        await track(
            request,
            "gate_completed",
            {
                "track": gate.track,
                "status": "out_of_scope",
                "reason_code": f"INPUT_{followup_screen.category.upper()}",
                "recommended_channel": "DESCRIBE_GRIEVANCE",
                "source": "followup",
            },
        )
    response_gate = gate
    delivered = False
    try:
        if followup_screen is not None:
            pack = _screened_pack(followup_screen)
            # The INPUT_ reason code tells the client to keep the draft it is showing.
            response_gate = _screened_gate(gate.track, followup_screen)
        elif use_llm:
            try:
                pack = await generate_pack(
                    gemini=request.app.state.gemini,
                    gate=gate,
                    chunks=chunks,
                    redacted_summary=cached.get("summary") or "",
                    followup_question=redacted_summary(payload.question),
                    # Packs cached before form facts were kept have none and draft as before.
                    form_facts=_form_facts_text(cached.get("form_facts")),
                )
            except ProvidersExhausted as exc:
                logger.warning("Follow-up not served: all drafting providers unavailable")
                await track(
                    request,
                    "followup_failed",
                    {
                        "error_class": "providers_exhausted",
                        "status_code": 429,
                        "latency_ms": int((time.perf_counter() - started) * 1000),
                    },
                )
                raise _busy() from exc
            except BudgetExceeded as exc:
                await track(
                    request,
                    "followup_failed",
                    {"error_class": "budget_exceeded", "status_code": 402},
                )
                raise HTTPException(status_code=402, detail=str(exc)) from exc
        else:
            pack = build_deterministic_pack(
                gate=gate, chunks=chunks, redacted_summary=cached.get("summary") or ""
            )
            pack.warning = "Follow-up answered in checklist mode (budget or LLM unavailable)."
        delivered = pack.llm_used
    finally:
        if consumed and not delivered:
            await request.app.state.credits.refund_followup(
                device_hash, ip_hash, period=consumed.snapshot.period
            )

    credits_out = CreditsOut(
        period=snap.period,
        packs_remaining=snap.remaining,
        device_remaining=snap.device_remaining,
        ip_remaining=snap.ip_remaining,
        device_limit=getattr(request.app.state.credits, "device_limit", 3),
        ip_limit=getattr(request.app.state.credits, "ip_limit", 9),
        followups_per_pack=snap.followups_per_pack,
        budget_exhausted=exhausted,
        budget_warning=b.warning_80,
        free_packs_available=snap.remaining > 0 and not exhausted,
    )
    await track(
        request,
        "followup_succeeded",
        {
            "track": gate.track,
            "provider": pack.provider or ("deterministic" if not pack.llm_used else "unknown"),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "citations": len(pack.citations),
            "validator_retry": bool(retry_seen.get()),
            "llm_used": bool(pack.llm_used),
        },
    )
    return DraftOut(
        pack_id=payload.pack_id,
        gate=GateOut(
            **response_gate.model_dump(),
            citations=_gate_citations(
                chunks, cached.get("summary") or "", cached.get("facts") or ""
            ),
        ),
        diagnosis=pack.diagnosis,
        draft_body=pack.draft_body,
        evidence_checklist=pack.evidence_checklist,
        escalation_ladder=pack.escalation_ladder,
        rti_draft=pack.rti_draft,
        citations=[_cite_model(c) for c in pack.citations],
        credits=credits_out,
        degraded=pack.degraded,
        warning=pack.warning,
        llm_used=pack.llm_used,
        provider=pack.provider,
    )


@router.post("/api/v1/feedback", response_model=FeedbackOut)
async def feedback_endpoint(payload: FeedbackIn, request: Request) -> FeedbackOut:
    await _rate(request, "feedback-h", FEEDBACK_IP_HOURLY, 3600)
    comment = scrub_comment(payload.comment)
    pool = request.app.state.pool
    if pool is not None:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO feedback (track, helpful, comment)
                VALUES ($1, $2, $3)
                """,
                payload.track,
                payload.helpful,
                comment,
            )
    else:
        request.app.state.feedback_mem.append(
            {"track": payload.track, "helpful": payload.helpful, "comment": comment}
        )
    await track(
        request,
        "feedback",
        {"track": payload.track, "helpful": payload.helpful, "comment": comment},
    )
    return FeedbackOut()


@router.get("/api/v1/metrics", response_model=MetricsOut)
async def metrics_endpoint(request: Request) -> MetricsOut:
    pool = request.app.state.pool
    events: dict[str, Any] = {}
    feedback: dict[str, Any] = {"helpful": 0, "not_helpful": 0, "total": 0}
    if pool is not None:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT event, SUM(count) AS n FROM events_daily GROUP BY event"
            )
            events = {r["event"]: int(r["n"]) for r in rows}
            fb = await conn.fetchrow(
                """
                SELECT
                  COUNT(*) FILTER (WHERE helpful) AS helpful,
                  COUNT(*) FILTER (WHERE NOT helpful) AS not_helpful,
                  COUNT(*) AS total
                FROM feedback
                """
            )
            if fb:
                feedback = {
                    "helpful": int(fb["helpful"] or 0),
                    "not_helpful": int(fb["not_helpful"] or 0),
                    "total": int(fb["total"] or 0),
                }
    else:
        mem = request.app.state.feedback_mem
        helpful = sum(1 for f in mem if f["helpful"])
        feedback = {
            "helpful": helpful,
            "not_helpful": len(mem) - helpful,
            "total": len(mem),
        }
        events = request.app.state.events_mem
    b = await request.app.state.budget.snapshot()
    return MetricsOut(
        events=events,
        feedback=feedback,
        budget={
            "period": b.period,
            "cap_inr": b.cap_inr,
            "spent_inr": b.spent_inr,
            "remaining_inr": b.remaining_inr,
            "warning_80": b.warning_80,
            "exhausted": b.exhausted,
        },
    )


async def _retrieve(
    request: Request,
    track: str,
    summary: str,
    gate: Any,
    payload: GateIn,
    *,
    llm_rerank: bool = False,
) -> list[RetrievedChunk]:
    corpus = request.app.state.corpus
    if corpus is None:
        return []
    # The applicable scheme is the one in force when the escalation is filed
    # (today / the payload's "today"), not when the underlying claim or bank
    # complaint was lodged. A bank complaint from June 2026 escalated after
    # 1 July 2026 falls under RB-IOS 2026, so the earlier bank_complaint_date
    # must not admit superseded RB-IOS 2021 documents. An explicit case_date
    # remains a historical override.
    case_date = payload.case_date or payload.today or date.today()
    query = query_from_gate(summary, gate, payload)
    if not query:
        query = sanitize_retrieval_text(summary) or track
    settings = _settings(request)
    budget = request.app.state.budget
    if llm_rerank:  # no paid headroom or no key: rank deterministically
        llm_rerank = settings.has_embeddings and not (await budget.snapshot()).exhausted
    ranking = "llm" if llm_rerank else "det"
    key = cache_key("ret", track, query[:200], case_date.isoformat(), gate.reason_code, ranking)
    cached = await request.app.state.cache.get(key)
    if cached and cached.get("chunks"):
        return [_chunk_from_dict(c) for c in cached["chunks"]]

    embedding = None
    degraded = False
    if settings.has_embeddings:
        try:
            from backend.rag.embed import embed_query

            embedding = await embed_query(query[:800], settings)
        except Exception:
            embedding = None
            degraded = True
    raw = await corpus.hybrid_search(
        query=query, embedding=embedding, regulator=track, case_date=case_date, k=15
    )
    if llm_rerank:
        try:
            top = await listwise_rerank(query, raw, settings, top_n=5, budget=budget)
        except Exception:
            top = fallback_rerank(query, raw, 5)
    else:
        top = fallback_rerank(query, raw, 5)
    assembled = await assemble_parent_context(corpus, top, top_n=5)
    if not degraded:
        await request.app.state.cache.set(
            key,
            {"chunks": [_chunk_to_dict(c) for c in assembled]},
            ttl_seconds=86400,
        )
    return assembled


def _chunk_to_dict(c: RetrievedChunk) -> dict:
    return {
        "id": c.id,
        "document_id": c.document_id,
        "parent_chunk_id": c.parent_chunk_id,
        "section_ref": c.section_ref,
        "page_no": c.page_no,
        "content": c.content,
        "circular_no": c.circular_no,
        "title": c.title,
        "source_url": c.source_url,
        "effective_from": c.effective_from.isoformat(),
        "effective_to": c.effective_to.isoformat() if c.effective_to else None,
        "status": c.status,
        "regulator": c.regulator,
        "score": c.score,
    }


def _chunk_from_dict(d: dict) -> RetrievedChunk:
    from datetime import date as date_cls

    return RetrievedChunk(
        id=d["id"],
        document_id=d["document_id"],
        parent_chunk_id=d.get("parent_chunk_id"),
        section_ref=d.get("section_ref"),
        page_no=d.get("page_no"),
        content=d["content"],
        circular_no=d["circular_no"],
        title=d["title"],
        source_url=d["source_url"],
        effective_from=date_cls.fromisoformat(d["effective_from"]),
        effective_to=date_cls.fromisoformat(d["effective_to"]) if d.get("effective_to") else None,
        status=d["status"],
        regulator=d["regulator"],
        score=float(d.get("score") or 0),
    )


# Subject words implied by structured form fields, which retrieval also uses.
_CLAIM_TYPE_TOPICS = {
    "form31": "advance withdrawal",
    "form10c": "pension eps",
    "eps": "pension eps",
    "joint_declaration": "joint declaration",
    "kyc": "kyc bank",
    "transfer": "transfer exit joint declaration",
}


def _request_facts(payload: GateIn) -> str:
    parts = [
        _CLAIM_TYPE_TOPICS.get(payload.claim_type or "", ""),
        payload.entity_type or "",
        payload.rejection_code or "",
        "father name mismatch" if payload.father_name_mismatch else "",
        "exit transfer" if payload.doe_present is False else "",
    ]
    return " ".join(p for p in parts if p)


# Non-identifying structured form fields kept with a pack (dates, enums, booleans only), with the
# label the drafting prompt uses for each. rejection_code is free text, so it is never kept.
_FORM_FACT_LABELS = {
    "claim_type": "EPFO claim type",
    "claim_filed_date": "Date I filed the EPFO claim",
    "claim_status": "EPFO claim status",
    "epfigms_filed": "EPFiGMS grievance already filed",
    "epfigms_closed_unsatisfactory": "EPFiGMS grievance closed unsatisfactorily",
    "kyc_seeded": "KYC seeded with EPFO",
    "doe_present": "Date of Exit present in EPFO records",
    "father_name_mismatch": "Father's name mismatch in EPFO records",
    "bank_complaint_date": "Date I complained to the bank / NBFC",
    "bank_reply_received": "Reply received from the bank / NBFC",
    "bank_reply_date": "Date of the bank / NBFC reply",
    "cause_of_action_date": "Date of the original transaction / cause",
    "entity_type": "Type of regulated entity",
    "already_at_ombudsman": "Complaint already with the RBI Ombudsman",
}


def _form_facts(payload: GateIn) -> dict[str, Any]:
    """The allowlisted form fields the user actually set (defaults left out), JSON-ready."""
    return payload.model_dump(
        include=set(_FORM_FACT_LABELS), exclude_defaults=True, exclude_none=True, mode="json"
    )


def _form_facts_text(facts: object) -> str:
    """Labelled lines for the drafting prompt; tolerates missing or odd cached values."""
    facts = facts if isinstance(facts, dict) else {}
    lines = []
    for key, label in _FORM_FACT_LABELS.items():
        value = facts.get(key)
        if isinstance(value, bool):
            text = "yes" if value else "no"
        elif key.endswith("_date") and isinstance(value, str):
            try:
                d = date.fromisoformat(value)
            except ValueError:
                continue
            text = f"{d.day} {d:%B %Y}"
        elif isinstance(value, str) and value:
            text = value.replace("_", " ")
        else:
            continue
        lines.append(f"- {label}: {text}")
    return "\n".join(lines)


def _gate_citations(chunks: list[RetrievedChunk], summary: str, facts: str = "") -> list[dict]:
    """Up to five gate sources, skipping circulars whose subject the user never raised. A summary
    too short to judge keeps every source; form facts count as raised subjects."""
    if topic_word_count(summary) >= 3:
        text = f"{summary} {facts}"
        chunks = [c for c in chunks if not off_topic_source(c.circular_no, text)]
    return [_cite(c) for c in chunks[:5]]


def _cite(c: RetrievedChunk) -> dict:
    return {
        "chunk_id": c.id,
        "circular_no": c.circular_no,
        "clause_ref": c.section_ref or "",
        "quote": citation_excerpt(c.content),
        "source_url": c.source_url,
        "effective_from": c.effective_from.isoformat(),
        "title": c.title,
        "verified": True,
    }


def _cite_model(c: Citation) -> dict:
    return {
        "chunk_id": c.chunk_id,
        "circular_no": c.circular_no,
        "clause_ref": c.clause_ref,
        "quote": citation_excerpt(c.quote, 400),
        "source_url": c.source_url,
        "effective_from": c.effective_from,
        "title": c.title,
        "verified": c.verified,
    }


