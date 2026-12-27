from __future__ import annotations

from datetime import date

import pytest
from backend.rag.retrieve import InMemoryCorpus, RetrievedChunk, hybrid_retrieve
from backend.rag.rrf import reciprocal_rank_fusion
from ingest.loader import load_seed_chunks


def test_rrf_prefers_agreement() -> None:
    vector = ["A", "B", "C"]
    lexical = ["C", "A", "D"]
    fused = reciprocal_rank_fusion([vector, lexical])
    assert fused[0][0] == "A"  # rank 1 vector + rank 2 lexical beats C (3+1)


def test_rrf_k60_formula() -> None:
    fused = dict(reciprocal_rank_fusion([["only"]], k=60))
    assert fused["only"] == pytest.approx(1.0 / 61)


@pytest.mark.asyncio
async def test_superseded_2021_excluded_after_july_2026() -> None:
    corpus = InMemoryCorpus(chunks=load_seed_chunks())
    chunks = await hybrid_retrieve(
        corpus,
        query="RBI ombudsman 30 day wait CMS portal Clause 14",
        embedding=None,
        regulator="RBI",
        case_date=date(2026, 8, 15),
        k=15,
    )
    circs = {c.circular_no for c in chunks}
    assert "RB-IOS-2021" not in circs
    assert "RB-IOS-2021-FAQ" not in circs
    assert any(c.startswith("RB-IOS-2026") for c in circs)


@pytest.mark.asyncio
async def test_time_travel_june_2026_can_see_2021() -> None:
    corpus = InMemoryCorpus(chunks=load_seed_chunks())
    chunks = await hybrid_retrieve(
        corpus,
        query="Integrated Ombudsman Scheme 1-year limitation CMS",
        embedding=None,
        regulator="RBI",
        case_date=date(2026, 6, 15),
        k=15,
    )
    circs = {c.circular_no for c in chunks}
    assert "RB-IOS-2021" in circs
    assert "RB-IOS-2026" not in circs  # not yet in force


@pytest.mark.asyncio
async def test_parent_child_ids_present() -> None:
    chunks = load_seed_chunks()
    children = [c for c in chunks if c.parent_chunk_id]
    parents = {c.id for c in chunks if c.parent_chunk_id is None}
    assert children
    assert all(c.parent_chunk_id in parents for c in children)


def test_retrieved_chunk_header() -> None:
    c = RetrievedChunk(
        id="1",
        document_id="d",
        parent_chunk_id=None,
        section_ref="Clause 14(8)",
        page_no=12,
        content="closure grounds",
        circular_no="RB-IOS-2026",
        title="t",
        source_url="https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf",
        effective_from=date(2026, 7, 1),
        effective_to=None,
        status="active",
        regulator="RBI",
    )
    header = c.contextual_header()
    assert "RB-IOS-2026" in header
    assert "ACTIVE" in header
    assert "2026-07-01" in header
