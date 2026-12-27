"""Gemini embeddings over httpx. 768-d Matryoshka. No local ML weights."""

from __future__ import annotations

from typing import Any

import httpx

from backend.config import Settings

EMBED_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"
BATCH_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
)


class EmbeddingError(RuntimeError):
    pass


async def embed_texts(
    texts: list[str],
    settings: Settings,
    *,
    task_type: str = "RETRIEVAL_DOCUMENT",
    client: httpx.AsyncClient | None = None,
) -> list[list[float]]:
    if not settings.gemini_api_key:
        raise EmbeddingError("GEMINI_API_KEY is not set")
    own = client is None
    http = client or httpx.AsyncClient(timeout=60.0)
    try:
        vectors: list[list[float]] = []
        # batchEmbedContents accepts up to 100; keep 16 to stay under free-tier RPM.
        for i in range(0, len(texts), 16):
            batch = texts[i : i + 16]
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
            resp = await http.post(
                url,
                params={"key": settings.gemini_api_key},
                json=payload,
            )
            if resp.status_code >= 400:
                # Fall back to single embedContent.
                for t in batch:
                    vectors.append(
                        await _embed_one(http, t, settings, task_type=task_type)
                    )
                continue
            data = resp.json()
            for emb in data.get("embeddings", []):
                vectors.append(emb["values"])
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
    settings: Settings,
    *,
    task_type: str,
) -> list[float]:
    url = EMBED_URL.format(model=settings.gemini_embedding_model)
    payload = {
        "model": f"models/{settings.gemini_embedding_model}",
        "content": {"parts": [{"text": text[:8000]}]},
        "taskType": task_type,
        "outputDimensionality": settings.gemini_embedding_dim,
    }
    resp = await http.post(url, params={"key": settings.gemini_api_key}, json=payload)
    resp.raise_for_status()
    return resp.json()["embedding"]["values"]
