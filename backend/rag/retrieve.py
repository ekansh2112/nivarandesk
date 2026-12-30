"""Hybrid retriever: pgvector HNSW cosine + tsvector FTS + RRF, time-travel filter.

`status = 'active'` for the user's case_date is implemented as:

    effective_from <= case_date AND (effective_to IS NULL OR effective_to >= case_date)

so RB-IOS 2021 (effective_to = 2026-06-30) is retrieved for June 2026 cases and
hard-excluded for August 2026 cases — the superseded-leakage eval gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from backend.rag.rrf import RRF_K, reciprocal_rank_fusion

# Pull a wider candidate pool so document-aware ranking can surface primary
# circulars that FTS density (FAQs) would otherwise bury below rank 5.
CANDIDATE_POOL = 40
PER_DOCUMENT_CAP = 2

# Hyphen-suffixed companions of a shorter circular_no (RB-IOS-2026-FAQ of
# RB-IOS-2026). Not a denylist of every FAQ — EPFO-FAQ-CLAIM-SLA is primary.
_COMPANION_SUFFIXES = frozenset(
    {"FAQ", "CMS", "INSTRUCTIONS", "CHARTER", "SOP", "GUIDE", "GUIDELINES"}
)
_DELAY_QUERY = re.compile(
    r"\b(pending|unpaid|still|delay|\bsla\b|no reply|not replied|not received|"
    r"day\s*\d+|\d+\s+days)\b",
    re.IGNORECASE,
)
_DELAY_DOC = re.compile(
    r"\b(20 days|30 days|settlement timeline|citizen'?s charter|penal interest|"
    r"not received any reply|maintainable|90 days)\b",
    re.IGNORECASE,
)
_FILE_QUERY = re.compile(
    r"\b(not filed|has not filed|how to file|who can apply)\b",
    re.IGNORECASE,
)
_FILE_DOC = re.compile(
    r"\b(who can apply|form 19 for claiming|instructions)\b",
    re.IGNORECASE,
)
_FORM31_QUERY = re.compile(r"\b(form\s*31|form31|68j|illness)\b", re.IGNORECASE)
_FORM31_DOC = re.compile(r"\b(form 31|para 68j|advance)\b", re.IGNORECASE)
_EPS_QUERY = re.compile(r"\b(form\s*10c|form10c|\beps\b|pension)\b", re.IGNORECASE)
_EPS_DOC = re.compile(r"\b(form 10c|pension scheme|eps,?\s*1995)\b", re.IGNORECASE)
_KYC_QUERY = re.compile(r"\b(kyc|not seeded|not approved)\b", re.IGNORECASE)
_KYC_DOC = re.compile(r"\b(kyc|seeded|aadhaar)\b", re.IGNORECASE)
_ESC_QUERY = re.compile(r"\b(cpgrams|rti|copy-paste|unsatisfactory)\b", re.IGNORECASE)
_ESC_DOC = re.compile(r"\b(cpgrams|rti|epfigms)\b", re.IGNORECASE)
_HFC_QUERY = re.compile(r"\b(housing-?finance|\bhfc\b)\b", re.IGNORECASE)
_HFC_DOC = re.compile(
    r"\b(excluding housing finance|housing finance companies are not covered)\b",
    re.IGNORECASE,
)
_TERM_RE = re.compile(r"[a-z0-9]+")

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
         d.status, d.regulator,
         setweight(to_tsvector('english', coalesce(d.title, '')), 'A') ||
         setweight(to_tsvector('english', replace(coalesce(d.circular_no, ''), '-', ' ')), 'A') ||
         c.fts AS lex_fts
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
     AND (SELECT qvec FROM params) IS NOT NULL
   ORDER BY embedding <=> (SELECT qvec FROM params)
   LIMIT 30
),
lex AS (
  SELECT id,
         row_number() OVER (
           ORDER BY ts_rank_cd(lex_fts, (SELECT qts FROM params)) DESC
         ) AS rank
    FROM filtered
   WHERE (SELECT qts FROM params) IS NOT NULL
     AND lex_fts @@ (SELECT qts FROM params)
   ORDER BY ts_rank_cd(lex_fts, (SELECT qts FROM params)) DESC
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
 LIMIT 40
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
        terms = [t for t in q.replace("/", " ").replace("-", " ").split() if len(t) > 2]

        def lex_score(c: RetrievedChunk) -> float:
            # Title + circular_no weighted like FTS 'A'; body like 'B'.
            head = f"{c.section_ref or ''} {c.circular_no} {c.title}".lower()
            body = c.content.lower()
            return float(sum(3 * head.count(t) + body.count(t) for t in terms))

        lex_ranked = sorted(children, key=lex_score, reverse=True)
        # Vector: if embeddings missing, fall back to lexical order (deterministic).
        vec_ranked = lex_ranked
        fused = reciprocal_rank_fusion(
            [[c.id for c in vec_ranked], [c.id for c in lex_ranked]],
            k=RRF_K,
        )
        by_id = {c.id: c for c in children}
        out: list[RetrievedChunk] = []
        for cid, score in fused[: max(k, CANDIDATE_POOL)]:
            chunk = by_id[cid]
            chunk.score = score
            chunk.header = chunk.contextual_header()
            out.append(chunk)
        return apply_document_ranking(out, query, k=k)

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
        # No embedding (not configured or outage): the vector CTE is filtered out, lexical only.
        vec_literal = None
        if embedding is not None:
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
        for row in rows:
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
        return apply_document_ranking(out, query, k=k)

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


def _companion_parent(circular_no: str) -> str | None:
    head, sep, tail = circular_no.rpartition("-")
    if not sep or tail.upper() not in _COMPANION_SUFFIXES:
        return None
    return head


def _title_overlap(chunk: RetrievedChunk, query: str) -> float:
    terms = [t for t in _TERM_RE.findall(query.lower()) if len(t) > 2]
    if not terms:
        return 0.0
    blob = f"{chunk.title} {chunk.circular_no} {chunk.section_ref or ''}".lower()
    return 0.004 * sum(1 for t in terms if t in blob)


def _intent_adjust(chunk: RetrievedChunk, query: str) -> float:
    blob = f"{chunk.title} {chunk.section_ref or ''} {chunk.content}"
    boost = 0.0
    if _DELAY_QUERY.search(query) and _DELAY_DOC.search(blob):
        boost += 0.015
    if _FILE_QUERY.search(query) and _FILE_DOC.search(blob):
        boost += 0.015
    if _FORM31_QUERY.search(query) and _FORM31_DOC.search(blob):
        boost += 0.02
    if _EPS_QUERY.search(query) and _EPS_DOC.search(blob):
        boost += 0.02
    if _KYC_QUERY.search(query) and _KYC_DOC.search(blob):
        boost += 0.012
    if _ESC_QUERY.search(query) and _ESC_DOC.search(blob):
        boost += 0.02
    if _HFC_QUERY.search(query) and _HFC_DOC.search(blob):
        boost += 0.025
    return boost


def _authority_adjust(circular_no: str, peers: set[str]) -> float:
    """Prefer a primary circular over a hyphen-suffixed companion when both hit.

    RB-IOS-2026 outranks RB-IOS-2026-FAQ on near-ties. EPFO-FAQ-CLAIM-SLA is not
    a companion of another retrieved circular, so it is not penalised.
    """
    parent = _companion_parent(circular_no)
    if parent is not None:
        return -0.012 if parent in peers else -0.004
    if any(_companion_parent(other) == circular_no for other in peers if other != circular_no):
        return 0.012
    return 0.0


def apply_document_ranking(
    chunks: list[RetrievedChunk],
    query: str,
    *,
    k: int = 15,
) -> list[RetrievedChunk]:
    """Rerank RRF candidates: query-aware title/intent boosts, primary-over-companion,
    and a per-document cap so FAQ chunks cannot occupy the entire top-k.
    """
    if not chunks:
        return []
    peers = {c.circular_no for c in chunks}
    scored: list[tuple[float, int, RetrievedChunk]] = []
    for idx, chunk in enumerate(chunks):
        score = (
            chunk.score
            + _authority_adjust(chunk.circular_no, peers)
            + _intent_adjust(chunk, query)
            + _title_overlap(chunk, query)
        )
        scored.append((score, idx, chunk))
    scored.sort(key=lambda item: (-item[0], item[1]))

    out: list[RetrievedChunk] = []
    overflow: list[RetrievedChunk] = []
    seen: dict[str, int] = {}
    for score, _, chunk in scored:
        chunk.score = score
        n = seen.get(chunk.circular_no, 0)
        if n >= PER_DOCUMENT_CAP:
            overflow.append(chunk)
            continue
        seen[chunk.circular_no] = n + 1
        out.append(chunk)
        if len(out) >= k:
            break
    for chunk in overflow:
        if len(out) >= k:
            break
        out.append(chunk)
    return out[:k]
