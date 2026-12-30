"""Deterministic listwise Gemini rerank of top-15 → top-5 with generic diversity retention."""

from __future__ import annotations

import json
import re
import time

import httpx

from backend.budget.ledger import BudgetStore
from backend.config import Settings
from backend.rag.embed import _is_failover_response, available_keys, bench_key
from backend.rag.retrieve import RetrievedChunk

_INDEX_RE = re.compile(r"\d+")
_COMPANION_SUFFIXES = frozenset(
    {"FAQ", "CMS", "APPEALS", "INSTRUCTIONS", "CHARTER", "SOP", "GUIDE", "GUIDELINES"}
)
_HYBRID_SUBSTANTIVE_WINDOW = 6
_MAX_PER_CIRCULAR = 1
_MAX_PER_FAMILY = 2
_TIME_BUDGET_SECONDS = 30.0  # no further key is tried after this


def _doc_family(circular_no: str) -> str:
    """Group hyphen-suffixed companion docs (e.g. SCHEME-FAQ, SCHEME-CMS) under their parent."""
    head, sep, tail = circular_no.rpartition("-")
    if sep and tail.upper() in _COMPANION_SUFFIXES:
        return head
    return circular_no


def _is_companion(circular_no: str) -> bool:
    return _doc_family(circular_no) != circular_no


def _canonical_sort(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Deterministic ordering with explicit tie-breakers so identical scores never jitter."""
    return sorted(
        chunks,
        key=lambda c: (-round(c.score, 6), c.circular_no, c.section_ref or "", c.id),
    )


def enforce_substantive_diversity(
    ordered: list[RetrievedChunk],
    hybrid_pool: list[RetrievedChunk],
    *,
    top_n: int = 5,
) -> list[RetrievedChunk]:
    """Generic per-document diversity cap + substantive primary-circular preservation.

    1. First pass caps at 1 chunk per circular_no and 2 per document family so
       multiple procedural/FAQ chunks from one scheme cannot crowd out other docs.
    2. If the hybrid top-6 contains a primary (non-companion) document family not
       yet in top_n, swap out the lowest-ranked duplicate-family or companion chunk
       so substantive circulars are never silently dropped by reranker variance.
    """
    if not ordered:
        return []

    picked: list[RetrievedChunk] = []
    overflow: list[RetrievedChunk] = []
    per_circ: dict[str, int] = {}
    per_fam: dict[str, int] = {}

    for chunk in ordered:
        circ = chunk.circular_no
        fam = _doc_family(circ)
        if per_circ.get(circ, 0) < _MAX_PER_CIRCULAR and per_fam.get(fam, 0) < _MAX_PER_FAMILY:
            picked.append(chunk)
            per_circ[circ] = per_circ.get(circ, 0) + 1
            per_fam[fam] = per_fam.get(fam, 0) + 1
            if len(picked) >= top_n:
                break
        else:
            overflow.append(chunk)

    for chunk in overflow:
        if len(picked) >= top_n:
            break
        if chunk not in picked:
            picked.append(chunk)

    # Preserve highest-scoring missing primary document from the hybrid top window
    # if picked still holds a companion or duplicate-family chunk.
    if len(picked) >= top_n and hybrid_pool:
        picked_families = {_doc_family(c.circular_no) for c in picked}
        missing_primaries = [
            c
            for c in hybrid_pool[:_HYBRID_SUBSTANTIVE_WINDOW]
            if not _is_companion(c.circular_no) and _doc_family(c.circular_no) not in picked_families
        ]
        for candidate in missing_primaries:
            fam_counts: dict[str, int] = {}
            for c in picked:
                fam = _doc_family(c.circular_no)
                fam_counts[fam] = fam_counts.get(fam, 0) + 1
            # Prefer replacing the lowest-ranked chunk from an over-represented family (>1)
            # or a companion chunk (-FAQ/-CMS/etc.). Never evict the #1 ranked chunk.
            evict_idx: int | None = None
            for idx in range(len(picked) - 1, 0, -1):
                c = picked[idx]
                fam = _doc_family(c.circular_no)
                if fam_counts.get(fam, 0) > 1 or _is_companion(c.circular_no):
                    evict_idx = idx
                    break
            if evict_idx is None:
                break
            picked[evict_idx] = candidate
            picked_families.add(_doc_family(candidate.circular_no))

    return picked[:top_n]


def fallback_rerank(query: str, chunks: list[RetrievedChunk], top_n: int = 5) -> list[RetrievedChunk]:
    canonical = _canonical_sort(chunks)
    q = query.lower()
    scored: list[tuple[float, int, RetrievedChunk]] = []
    for idx, chunk in enumerate(canonical):
        boost = 0.0
        ref = (chunk.section_ref or "").lower()
        circ = chunk.circular_no.lower()
        if ref and ref in q:
            boost += 0.15
        if circ and circ in q:
            boost += 0.1
        for token in ("form 19", "form 10c", "form 31", "form 13", "clause 10", "clause 14"):
            if token in q and token in (chunk.content.lower() + " " + ref):
                boost += 0.08
        scored.append((round(chunk.score + boost, 6), idx, chunk))
    scored.sort(key=lambda t: (-t[0], t[1]))
    ordered = [c for _, _, c in scored]
    return enforce_substantive_diversity(ordered, canonical, top_n=top_n)


async def listwise_rerank(
    query: str,
    chunks: list[RetrievedChunk],
    settings: Settings,
    *,
    top_n: int = 5,
    client: httpx.AsyncClient | None = None,
    budget: BudgetStore | None = None,
) -> list[RetrievedChunk]:
    if not chunks:
        return []
    canonical = _canonical_sort(chunks)
    if not settings.embedding_api_keys or len(canonical) <= top_n:
        return fallback_rerank(query, canonical, top_n)
    keys = available_keys(settings, settings.gemini_model)
    if not keys:
        return fallback_rerank(query, canonical, top_n)

    numbered = []
    for i, chunk in enumerate(canonical, start=1):
        numbered.append(
            f"{i}. {chunk.circular_no} | {chunk.section_ref or ''} | {chunk.content[:400]}"
        )
    prompt = (
        "Rank the passages by relevance to the user query for an Indian regulatory grievance. "
        "Prioritise substantive circulars that directly govern the user's specific issue "
        "(rights, timelines, compensation, penalties, liability, rectification) ahead of "
        "redundant procedural or FAQ passages from the same scheme. "
        'Return JSON {"order": [best_index, ...]} using the 1-based indices. '
        f"Query: {query[:500]}\n\nPassages:\n" + "\n".join(numbered)
    )
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "topP": 1.0,
            "topK": 1,
            "seed": 42,
            "maxOutputTokens": 256,
            "responseMimeType": "application/json",
        },
    }
    own = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = None
        deadline = time.monotonic() + _TIME_BUDGET_SECONDS
        for api_key in keys:
            if time.monotonic() >= deadline:
                break
            try:
                resp = await http.post(url, headers={"x-goog-api-key": api_key}, json=payload)
                if resp.status_code == 400 and not _is_failover_response(resp):
                    # Some Gemini endpoints reject seed; retry deterministically without seed.
                    payload["generationConfig"].pop("seed", None)
                    resp = await http.post(url, headers={"x-goog-api-key": api_key}, json=payload)
            except (httpx.HTTPError, TimeoutError):
                resp = None
                continue
            if not _is_failover_response(resp):
                break
            bench_key(settings, settings.gemini_model, api_key, resp)
        if resp is None or resp.status_code >= 400:
            return fallback_rerank(query, canonical, top_n)
        body = resp.json()
        if budget is not None:  # free key: token counts are recorded at zero cost
            usage = body.get("usageMetadata") or {}
            rid = await budget.reserve(endpoint="rerank", model=settings.gemini_model, cost_inr=0.0)
            await budget.settle(
                rid,
                input_tokens=int(usage.get("promptTokenCount") or 0),
                output_tokens=int(usage.get("candidatesTokenCount") or 0),
                cost_inr=0.0,
            )
        text = _first_text(body)
        order = _parse_order(text, n=len(canonical))
        if not order:
            return fallback_rerank(query, canonical, top_n)
        ordered: list[RetrievedChunk] = []
        seen: set[int] = set()
        for idx in order:
            if idx in seen or idx < 1 or idx > len(canonical):
                continue
            seen.add(idx)
            ordered.append(canonical[idx - 1])
        for chunk in canonical:
            if chunk not in ordered:
                ordered.append(chunk)
        return enforce_substantive_diversity(ordered, canonical, top_n=top_n)
    except (httpx.HTTPError, json.JSONDecodeError, KeyError, TimeoutError):
        return fallback_rerank(query, canonical, top_n)
    finally:
        if own:
            await http.aclose()


def _first_text(body: dict) -> str:
    cands = body.get("candidates") or []
    if not cands:
        return ""
    parts = cands[0].get("content", {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts)


def _parse_order(text: str, *, n: int) -> list[int]:
    try:
        data = json.loads(text)
        raw = data.get("order") or data.get("indices") or data
        if isinstance(raw, list):
            return [int(x) for x in raw]
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    nums = [int(m) for m in _INDEX_RE.findall(text)]
    return [i for i in nums if 1 <= i <= n]
