"""Listwise Gemini rerank of top-15 → top-5, with RRF + section_ref fallback."""

from __future__ import annotations

import json
import re

import httpx

from backend.config import Settings
from backend.rag.retrieve import RetrievedChunk

_INDEX_RE = re.compile(r"\d+")


def fallback_rerank(query: str, chunks: list[RetrievedChunk], top_n: int = 5) -> list[RetrievedChunk]:
    q = query.lower()
    scored: list[tuple[float, RetrievedChunk]] = []
    for chunk in chunks:
        boost = 0.0
        ref = (chunk.section_ref or "").lower()
        circ = chunk.circular_no.lower()
        if ref and ref in q:
            boost += 0.15
        if circ and circ.lower() in q:
            boost += 0.1
        for token in ("form 19", "form 10c", "form 31", "form 13", "clause 10", "clause 14"):
            if token in q and token in (chunk.content.lower() + " " + ref):
                boost += 0.08
        scored.append((chunk.score + boost, chunk))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [c for _, c in scored[:top_n]]


async def listwise_rerank(
    query: str,
    chunks: list[RetrievedChunk],
    settings: Settings,
    *,
    top_n: int = 5,
    client: httpx.AsyncClient | None = None,
) -> list[RetrievedChunk]:
    if not chunks:
        return []
    if not settings.gemini_api_key or len(chunks) <= top_n:
        return fallback_rerank(query, chunks, top_n)

    numbered = []
    for i, chunk in enumerate(chunks, start=1):
        numbered.append(
            f"{i}. {chunk.circular_no} | {chunk.section_ref or ''} | {chunk.content[:400]}"
        )
    prompt = (
        "Rank the passages by relevance to the user query for an Indian EPFO/RBI grievance. "
        "Return JSON {\"order\": [best_index, ...]} using the 1-based indices. "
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
            "maxOutputTokens": 256,
            "responseMimeType": "application/json",
        },
    }
    own = client is None
    http = client or httpx.AsyncClient(timeout=20.0)
    try:
        resp = await http.post(url, params={"key": settings.gemini_api_key}, json=payload)
        if resp.status_code >= 400:
            return fallback_rerank(query, chunks, top_n)
        text = _first_text(resp.json())
        order = _parse_order(text, n=len(chunks))
        if not order:
            return fallback_rerank(query, chunks, top_n)
        picked: list[RetrievedChunk] = []
        seen: set[int] = set()
        for idx in order:
            if idx in seen or idx < 1 or idx > len(chunks):
                continue
            seen.add(idx)
            picked.append(chunks[idx - 1])
            if len(picked) >= top_n:
                break
        for chunk in chunks:
            if len(picked) >= top_n:
                break
            if chunk not in picked:
                picked.append(chunk)
        return picked[:top_n]
    except (httpx.HTTPError, json.JSONDecodeError, KeyError, TimeoutError):
        return fallback_rerank(query, chunks, top_n)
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
    return [int(x) for x in _INDEX_RE.findall(text) if 1 <= int(x) <= n]
