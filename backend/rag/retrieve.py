"""Hybrid retriever: pgvector HNSW cosine + tsvector FTS + RRF, time-travel filter.

`status = 'active'` for the user's case_date is implemented as:

    effective_from <= case_date AND (effective_to IS NULL OR effective_to >= case_date)

so RB-IOS 2021 (effective_to = 2026-06-30) is retrieved for June 2026 cases and
hard-excluded for August 2026 cases — the superseded-leakage eval gate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from backend.rag.rrf import RRF_K, reciprocal_rank_fusion

HYBRID_SQL = """
WITH params AS (
  SELECT
    $1::vector AS qvec,
    websearch_to_tsquery('english', $2) AS qts,
    $3::text AS regulator,
    $4::date AS case_date
),
filtered AS (
  SELECT c.id, c.document_id, c.parent_chunk_id, c.section_ref, c.page_no,
         c.content, c.embedding, c.fts,
         d.circular_no, d.title, d.source_url, d.effective_from, d.effective_to,
         d.status, d.regulator
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
   WHERE d.regulator = (SELECT regulator FROM params)
     AND d.effective_from <= (SELECT case_date FROM params)
     AND (d.effective_to IS NULL OR d.effective_to >= (SELECT case_date FROM params))
     AND c.parent_chunk_id IS NOT NULL
),
vec AS (
  SELECT id,
         row_number() OVER (ORDER BY embedding <=> (SELECT qvec FROM params)) AS rank
    FROM filtered
   WHERE embedding IS NOT NULL
   ORDER BY embedding <=> (SELECT qvec FROM params)
   LIMIT 30
),
lex AS (
  SELECT id,
         row_number() OVER (
           ORDER BY ts_rank_cd(fts, (SELECT qts FROM params)) DESC
         ) AS rank
    FROM filtered
   WHERE (SELECT qts FROM params) IS NOT NULL
     AND fts @@ (SELECT qts FROM params)
   ORDER BY ts_rank_cd(fts, (SELECT qts FROM params)) DESC
   LIMIT 30
),
fused AS (
  SELECT COALESCE(v.id, l.id) AS id,
         COALESCE(1.0 / (60 + v.rank), 0) + COALESCE(1.0 / (60 + l.rank), 0) AS rrf
    FROM vec v
    FULL OUTER JOIN lex l ON v.id = l.id
)
SELECT c.id, c.document_id, c.parent_chunk_id, c.section_ref, c.page_no, c.content,
       d.circular_no, d.title, d.source_url, d.effective_from, d.effective_to,
       d.status, d.regulator, f.rrf
  FROM fused f
  JOIN chunks c ON c.id = f.id
  JOIN documents d ON d.id = c.document_id
 ORDER BY f.rrf DESC
 LIMIT 15
"""


@dataclass
class RetrievedChunk:
    id: str
    document_id: str
    parent_chunk_id: str | None
    section_ref: str | None
    page_no: int | None
    content: str
    circular_no: str
    title: str
    source_url: str
    effective_from: date
    effective_to: date | None
    status: str
    regulator: str
    score: float = 0.0
    header: str = ""

    def contextual_header(self) -> str:
        return (
            f"[Regulator: {self.regulator} | Doc: {self.circular_no} | "
            f"Status: {self.status.upper()} | Effective: {self.effective_from.isoformat()} | "
            f"Path: {self.section_ref or 'body'}]"
        )


class Corpus(Protocol):
    async def hybrid_search(
        self,
        *,
        query: str,
        embedding: list[float] | None,
        regulator: str,
        case_date: date,
        k: int = 15,
    ) -> list[RetrievedChunk]: ...

    async def get_chunks(self, ids: list[str]) -> list[RetrievedChunk]: ...

    async def get_parents(self, parent_ids: list[str]) -> list[RetrievedChunk]: ...


@dataclass
class InMemoryCorpus:
    """Offline stand-in used by pytest. Applies the same temporal pre-filter."""

    chunks: list[RetrievedChunk] = field(default_factory=list)

    def _applicable(self, chunk: RetrievedChunk, regulator: str, case_date: date) -> bool:
        if chunk.regulator != regulator:
            return False
        if chunk.effective_from > case_date:
            return False
        if chunk.effective_to is not None and chunk.effective_to < case_date:
            return False
        return True

    async def hybrid_search(
        self,
        *,
        query: str,
        embedding: list[float] | None,
        regulator: str,
        case_date: date,
        k: int = 15,
    ) -> list[RetrievedChunk]:
        pool = [c for c in self.chunks if self._applicable(c, regulator, case_date)]
        # Child chunks only for retrieval precision (parents expanded later).
        children = [c for c in pool if c.parent_chunk_id]
        if not children:
            children = pool
        q = query.lower()
        terms = [t for t in q.replace("/", " ").split() if len(t) > 2]

        def lex_score(c: RetrievedChunk) -> float:
            blob = f"{c.section_ref or ''} {c.circular_no} {c.content}".lower()
            return float(sum(blob.count(t) for t in terms))

        lex_ranked = sorted(children, key=lex_score, reverse=True)
        # Vector: if embeddings missing, fall back to lexical order (deterministic).
        vec_ranked = lex_ranked
        fused = reciprocal_rank_fusion(
            [[c.id for c in vec_ranked], [c.id for c in lex_ranked]],
            k=RRF_K,
        )
        by_id = {c.id: c for c in children}
        out: list[RetrievedChunk] = []
        for cid, score in fused[:k]:
            chunk = by_id[cid]
            chunk.score = score
            chunk.header = chunk.contextual_header()
            out.append(chunk)
        return out

    async def get_chunks(self, ids: list[str]) -> list[RetrievedChunk]:
        by_id = {c.id: c for c in self.chunks}
        return [by_id[i] for i in ids if i in by_id]

    async def get_parents(self, parent_ids: list[str]) -> list[RetrievedChunk]:
        return await self.get_chunks(parent_ids)


class PostgresCorpus:
    def __init__(self, pool: Any) -> None:
        self.pool = pool

    async def hybrid_search(
        self,
        *,
        query: str,
        embedding: list[float] | None,
        regulator: str,
        case_date: date,
        k: int = 15,
    ) -> list[RetrievedChunk]:
        if embedding is None:
            embedding = [0.0] * 768
        vec_literal = "[" + ",".join(f"{x:.8f}" for x in embedding) + "]"
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                try:
                    await conn.execute("SET LOCAL hnsw.ef_search = 100")
                    await conn.execute("SET LOCAL hnsw.iterative_scan = strict_order")
                except Exception:
                    # Older pgvector without iterative scans — cosine HNSW still works.
                    pass
                rows = await conn.fetch(HYBRID_SQL, vec_literal, query, regulator, case_date)
        out: list[RetrievedChunk] = []
        for row in rows[:k]:
            chunk = RetrievedChunk(
                id=str(row["id"]),
                document_id=str(row["document_id"]),
                parent_chunk_id=str(row["parent_chunk_id"]) if row["parent_chunk_id"] else None,
                section_ref=row["section_ref"],
                page_no=row["page_no"],
                content=row["content"],
                circular_no=row["circular_no"],
                title=row["title"],
                source_url=row["source_url"],
                effective_from=row["effective_from"],
                effective_to=row["effective_to"],
                status=row["status"],
                regulator=row["regulator"],
                score=float(row["rrf"]),
            )
            chunk.header = chunk.contextual_header()
            out.append(chunk)
        return out

    async def get_chunks(self, ids: list[str]) -> list[RetrievedChunk]:
        if not ids:
            return []
        sql = """
        SELECT c.id, c.document_id, c.parent_chunk_id, c.section_ref, c.page_no, c.content,
               d.circular_no, d.title, d.source_url, d.effective_from, d.effective_to,
               d.status, d.regulator
          FROM chunks c
          JOIN documents d ON d.id = c.document_id
         WHERE c.id = ANY($1::uuid[])
        """
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(sql, ids)
        return [
            RetrievedChunk(
                id=str(r["id"]),
                document_id=str(r["document_id"]),
                parent_chunk_id=str(r["parent_chunk_id"]) if r["parent_chunk_id"] else None,
                section_ref=r["section_ref"],
                page_no=r["page_no"],
                content=r["content"],
                circular_no=r["circular_no"],
                title=r["title"],
                source_url=r["source_url"],
                effective_from=r["effective_from"],
                effective_to=r["effective_to"],
                status=r["status"],
                regulator=r["regulator"],
            )
            for r in rows
        ]

    async def get_parents(self, parent_ids: list[str]) -> list[RetrievedChunk]:
        return await self.get_chunks(parent_ids)


async def hybrid_retrieve(
    corpus: Corpus,
    *,
    query: str,
    embedding: list[float] | None,
    regulator: str,
    case_date: date,
    k: int = 15,
) -> list[RetrievedChunk]:
    return await corpus.hybrid_search(
        query=query, embedding=embedding, regulator=regulator, case_date=case_date, k=k
    )
