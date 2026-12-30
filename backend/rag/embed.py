"""Gemini embeddings over httpx. 768-d Matryoshka with failover across the key pool."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from backend.config import Settings
from backend.keypool import failure_cooldown, key_rejected

logger = logging.getLogger(__name__)

EMBED_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"
BATCH_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
)
# No further key is tried for a batch once this much time has passed.
_TIME_BUDGET_SECONDS = 60.0


class EmbeddingError(RuntimeError):
    pass


def _is_failover_response(resp: httpx.Response) -> bool:
    if resp.status_code == 429 or resp.status_code >= 500:
        return True
    if key_rejected(resp.status_code, resp.text):
        return True
    if resp.status_code >= 400:
        body = (resp.text or "").lower()
        if "resource_exhausted" in body or "quota" in body or "rate limit" in body:
            return True
    return False


def available_keys(settings: Settings, model: str) -> list[str]:
    """Keys in round-robin order, skipping those cooling down for this model."""
    pool = settings.retrieval_pool
    keys = pool.rotated(settings.embedding_api_keys, model)
    return [k for k in keys if not pool.cooling_down((model, k))]


def bench_key(settings: Settings, model: str, api_key: str, resp: httpx.Response) -> None:
    seconds = failure_cooldown(resp.status_code, resp.text, settings.provider_cooldown_seconds)
    settings.retrieval_pool.start((model, api_key), seconds)


async def _embed_batch_with_key(
    http: httpx.AsyncClient,
    batch: list[str],
    api_key: str,
    settings: Settings,
    *,
    task_type: str,
) -> tuple[list[list[float]] | None, bool, int]:
    """Returns (vectors_or_none, should_failover, status_code). Cools down a failing key."""
    url = BATCH_URL.format(model=settings.gemini_embedding_model)
    payload: dict[str, Any] = {
        "requests": [
            {
                "model": f"models/{settings.gemini_embedding_model}",
                "content": {"parts": [{"text": t[:8000]}]},
                "taskType": task_type,
                "outputDimensionality": settings.gemini_embedding_dim,
            }
            for t in batch
        ]
    }
    resp = await http.post(url, headers={"x-goog-api-key": api_key}, json=payload)
    if _is_failover_response(resp):
        bench_key(settings, settings.gemini_embedding_model, api_key, resp)
        return None, True, resp.status_code
    if resp.status_code >= 400:
        # Fall back to single embedContent with the same key (detecting failover errors too).
        single_vecs: list[list[float]] = []
        for t in batch:
            vec, failover, status = await _embed_one(
                http, t, api_key, settings, task_type=task_type
            )
            if failover:
                return None, True, status
            if vec is None:
                return None, False, status
            single_vecs.append(vec)
        return single_vecs, False, 200
    data = resp.json()
    return [emb["values"] for emb in data.get("embeddings", [])], False, resp.status_code


async def embed_texts(
    texts: list[str],
    settings: Settings,
    *,
    task_type: str = "RETRIEVAL_DOCUMENT",
    client: httpx.AsyncClient | None = None,
) -> list[list[float]]:
    if not settings.embedding_api_keys:
        raise EmbeddingError("GEMINI_API_KEY is not set")
    own = client is None
    http = client or httpx.AsyncClient(timeout=60.0)
    try:
        vectors: list[list[float]] = []
        # batchEmbedContents accepts up to 100; keep 16 to stay under free-tier RPM.
        for i in range(0, len(texts), 16):
            batch = texts[i : i + 16]
            batch_vecs: list[list[float]] | None = None
            last_status = 0
            keys = available_keys(settings, settings.gemini_embedding_model)
            deadline = time.monotonic() + _TIME_BUDGET_SECONDS
            for tried, api_key in enumerate(keys):
                if tried and time.monotonic() >= deadline:
                    break
                try:
                    vecs, should_failover, status = await _embed_batch_with_key(
                        http, batch, api_key, settings, task_type=task_type
                    )
                except httpx.HTTPError as exc:
                    logger.warning(
                        "Gemini embedding request error on attempt %d of %d (%s); failing over",
                        tried + 1,
                        len(keys),
                        type(exc).__name__,
                    )
                    continue

                last_status = status
                if vecs is not None:
                    batch_vecs = vecs
                    break
                if should_failover and tried + 1 < len(keys):
                    logger.warning(
                        "Gemini embedding HTTP %d / quota on attempt %d of %d; failing over to next key",
                        status,
                        tried + 1,
                        len(keys),
                    )
                    continue
                break

            if batch_vecs is None:
                raise EmbeddingError(
                    f"Gemini embedding failed across {len(keys)} available key(s) "
                    f"(last HTTP {last_status})"
                )
            vectors.extend(batch_vecs)
        return vectors
    finally:
        if own:
            await http.aclose()


async def embed_query(
    text: str,
    settings: Settings,
    *,
    client: httpx.AsyncClient | None = None,
) -> list[float]:
    vecs = await embed_texts(
        [text], settings, task_type="RETRIEVAL_QUERY", client=client
    )
    return vecs[0]


async def _embed_one(
    http: httpx.AsyncClient,
    text: str,
    api_key: str,
    settings: Settings,
    *,
    task_type: str,
) -> tuple[list[float] | None, bool, int]:
    url = EMBED_URL.format(model=settings.gemini_embedding_model)
    payload = {
        "model": f"models/{settings.gemini_embedding_model}",
        "content": {"parts": [{"text": text[:8000]}]},
        "taskType": task_type,
        "outputDimensionality": settings.gemini_embedding_dim,
    }
    resp = await http.post(url, headers={"x-goog-api-key": api_key}, json=payload)
    if _is_failover_response(resp):
        bench_key(settings, settings.gemini_embedding_model, api_key, resp)
        return None, True, resp.status_code
    if resp.status_code >= 400:
        return None, False, resp.status_code
    return resp.json()["embedding"]["values"], False, resp.status_code
