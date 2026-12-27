from __future__ import annotations

from datetime import date

import pytest
from backend.gates.engine import evaluate_gate
from backend.gates.types import GateRequest
from backend.rag.query import query_from_gate
from backend.rag.retrieve import InMemoryCorpus, RetrievedChunk, hybrid_retrieve
from backend.rag.rrf import reciprocal_rank_fusion
from evals.cases import CASES, parse_dates
from evals.metrics import leakage_rate, mrr_score, recall_at_k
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


@pytest.mark.asyncio
async def test_primary_scheme_ranks_above_companion_faq() -> None:
    corpus = InMemoryCorpus(chunks=load_seed_chunks())
    chunks = await hybrid_retrieve(
        corpus,
        query="UPI fraud complaint to bank, no reply yet, day 29 RB-IOS-2026",
        embedding=None,
        regulator="RBI",
        case_date=date(2026, 8, 30),
        k=15,
    )
    circs = [c.circular_no for c in chunks]
    assert "RB-IOS-2026" in circs
    if "RB-IOS-2026-FAQ" in circs:
        assert circs.index("RB-IOS-2026") < circs.index("RB-IOS-2026-FAQ")


@pytest.mark.asyncio
async def test_sla_faq_outranks_form19_instructions_on_pending_claim() -> None:
    corpus = InMemoryCorpus(chunks=load_seed_chunks())
    chunks = await hybrid_retrieve(
        corpus,
        query=(
            "Form 19 final settlement filed, still pending, no rejection yet. "
            "settlement timeline 20 days SLA EPFiGMS"
        ),
        embedding=None,
        regulator="EPFO",
        case_date=date(2026, 3, 20),
        k=15,
    )
    circs = [c.circular_no for c in chunks]
    assert "EPFO-FAQ-CLAIM-SLA" in circs[:5]
    if "EPFO-FORM19-INSTRUCTIONS" in circs:
        assert circs.index("EPFO-FAQ-CLAIM-SLA") < circs.index("EPFO-FORM19-INSTRUCTIONS")


@pytest.mark.asyncio
async def test_pii_mixed_query_retrieves_sla_faq() -> None:
    corpus = InMemoryCorpus(chunks=load_seed_chunks())
    case = next(c for c in CASES if c["id"] == "PII-REDACT-MIXED")
    payload = parse_dates(case["input"])
    gate = evaluate_gate(GateRequest.model_validate(payload))
    query = query_from_gate(case["summary"], gate, payload)
    assert "100012345678" not in query
    chunks = await hybrid_retrieve(
        corpus,
        query=query,
        embedding=None,
        regulator="EPFO",
        case_date=payload["today"],
        k=15,
    )
    circs = [c.circular_no for c in chunks]
    assert "EPFO-FAQ-CLAIM-SLA" in circs[:5]


@pytest.mark.asyncio
async def test_offline_seed_retrieval_meets_eval_gates() -> None:
    corpus = InMemoryCorpus(chunks=load_seed_chunks())
    mrrs: list[float] = []
    recalls: list[float] = []
    for case in CASES:
        gold = case.get("gold_circulars") or []
        if not gold:
            continue
        payload = parse_dates(case["input"])
        case_date = (
            payload.get("today")
            or payload.get("claim_filed_date")
            or payload.get("bank_complaint_date")
            or date(2026, 8, 1)
        )
        gate = evaluate_gate(GateRequest.model_validate(payload))
        query = query_from_gate(case["summary"], gate, payload)
        chunks = await hybrid_retrieve(
            corpus,
            query=query,
            embedding=None,
            regulator=case["track"],
            case_date=case_date,
            k=15,
        )
        circs = [c.circular_no for c in chunks]
        mrrs.append(mrr_score(circs, gold))
        recalls.append(recall_at_k(circs, gold, 5))
        forbidden = case.get("forbidden_circulars") or []
        if forbidden:
            assert leakage_rate(circs, forbidden) == 0.0, (case["id"], circs[:5])
    assert sum(recalls) / len(recalls) >= 0.90
    assert sum(mrrs) / len(mrrs) >= 0.75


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
