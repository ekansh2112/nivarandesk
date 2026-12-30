"""Unit tests for generic RAG hardening, unbiased prompts, validator, seed expansion, and key failover."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date

import httpx
import pytest
from backend.budget.gemini import GeminiResult, parse_json_object
from backend.config import Settings
from backend.drafting.pack import (
    FOLLOWUP_INSTRUCTIONS,
    build_system_prompt,
    channel_addressee_instruction,
    generate_pack,
    validate_draft_output,
)
from backend.gates.types import GateResult
from backend.rag.embed import EmbeddingError, embed_query, embed_texts
from backend.rag.rerank import enforce_substantive_diversity, fallback_rerank, listwise_rerank
from backend.rag.retrieve import RetrievedChunk
from ingest.loader import read_seed_documents
from ingest.seed_data import all_seed_documents


def _chunk(
    cid: str,
    circular_no: str,
    *,
    score: float = 0.05,
    section_ref: str = "Para 1",
    content: str = "Official regulatory text.",
) -> RetrievedChunk:
    return RetrievedChunk(
        id=cid,
        document_id=f"doc-{circular_no}",
        parent_chunk_id=f"parent-{cid}",
        section_ref=section_ref,
        page_no=1,
        content=content,
        circular_no=circular_no,
        title=f"Title for {circular_no}",
        source_url="https://www.rbi.org.in/scripts/FS_Notification.aspx?Id=1",
        effective_from=date(2024, 1, 1),
        effective_to=None,
        status="active",
        regulator="RBI",
        score=score,
    )


def _gate(channel: str = "RBI_CMS", track: str = "RBI", status: str = "eligible") -> GateResult:
    return GateResult(
        track=track,
        status=status,
        reason_code="TEST_CODE",
        reason="Test gate reason.",
        applicable_scheme="RB-IOS 2026" if track == "RBI" else "EPFO Charter",
        recommended_channel=channel,
        portal_name="RBI CMS Portal" if track == "RBI" else "EPFiGMS",
        portal_url="https://cms.rbi.org.in" if track == "RBI" else "https://epfigms.gov.in/",
        rule_ref="Clause 10",
        source_clause="Test clause.",
        source_url="https://www.rbi.org.in/",
        next_action="File formal complaint.",
    )


# ---------------------------------------------------------------------------
# 1. Reranker determinism & substantive-source diversity
# ---------------------------------------------------------------------------

def test_fallback_rerank_is_deterministic_with_tied_scores() -> None:
    chunks = [
        _chunk("c3", "DOC-C", score=0.05),
        _chunk("c1", "DOC-A", score=0.05),
        _chunk("c2", "DOC-B", score=0.05),
        _chunk("c4", "DOC-D", score=0.05),
        _chunk("c5", "DOC-E", score=0.05),
        _chunk("c6", "DOC-F", score=0.05),
    ]
    r1 = [c.id for c in fallback_rerank("delay in settlement", chunks, top_n=5)]
    r2 = [c.id for c in fallback_rerank("delay in settlement", list(reversed(chunks)), top_n=5)]
    assert r1 == r2


def test_enforce_substantive_diversity_preserves_hybrid_primary_circular() -> None:
    # Hybrid top-6 has 4 procedural/companion chunks + 1 substantive primary circular at rank 5
    p1 = _chunk("1", "SCHEME-2026", score=0.09, section_ref="Clause 10")
    p2 = _chunk("2", "SCHEME-2026-APPEALS", score=0.08, section_ref="Clause 17")
    p3 = _chunk("3", "SCHEME-2026-FAQ", score=0.07, section_ref="FAQ Q.16")
    p4 = _chunk("4", "SCHEME-2026-CMS", score=0.06, section_ref="CMS Portal")
    sub = _chunk("5", "SUBSTANTIVE-CIRC-2024", score=0.058, section_ref="Para 8")
    other = _chunk("6", "OTHER-PRIMARY-2023", score=0.04, section_ref="Para 2")
    other2 = _chunk("7", "THIRD-PRIMARY-2022", score=0.03, section_ref="Para 3")
    hybrid_pool = [p1, p2, p3, p4, sub, other, other2]

    # Suppose an LLM reranker puts all procedural chunks first and pushes sub to #7
    llm_order = [p1, p2, p3, p4, other, other2, sub]
    picked = enforce_substantive_diversity(llm_order, hybrid_pool, top_n=5)
    circs = [c.circular_no for c in picked]
    assert "SUBSTANTIVE-CIRC-2024" in circs
    # Document family SCHEME-2026 must not crowd out primary docs (<= 2)
    scheme_family_count = sum(1 for c in circs if c.startswith("SCHEME-2026"))
    assert scheme_family_count <= 2


def test_listwise_rerank_uses_deterministic_config_and_retries_without_seed() -> None:
    seen_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_payloads.append(body)
        if "seed" in body.get("generationConfig", {}):
            return httpx.Response(400, json={"error": {"message": "seed unsupported"}})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps({"order": [1, 2, 3, 4, 5, 6]})}]}}
                ]
            },
        )

    chunks = [_chunk(f"c{i}", f"DOC-{i}", score=0.1 - i * 0.01) for i in range(1, 7)]
    settings = Settings(gemini_api_key="test-key")

    async def _run() -> list[RetrievedChunk]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await listwise_rerank("test query", chunks, settings, top_n=5, client=client)

    out = asyncio.run(_run())
    assert len(out) == 5
    assert len(seen_payloads) == 2
    assert seen_payloads[0]["generationConfig"]["temperature"] == 0.0
    assert seen_payloads[0]["generationConfig"]["topK"] == 1
    assert seen_payloads[0]["generationConfig"]["seed"] == 42
    assert "seed" not in seen_payloads[1]["generationConfig"]


# ---------------------------------------------------------------------------
# 2. Programmatic prompt anti-overfitting audit
# ---------------------------------------------------------------------------

_FORBIDDEN_OVERFIT_STRINGS = [
    "DBR.No.Leg.BC.78",
    "DPSS.CO.PD",
    "DoR.FIN.REC.48",
    "DNBR.PD.CC",
    "DOR.ORG.REC.65",
    "EPFO-JD-SOP",
    "JD SOP",
    "FAQ Q.275",
    "G.S.R. 609",
    "Clause 14(8)",
    "Clause 17(3)",
    "EJ log",
    "CCTV",
    "ATM switch",
    "Bank Manager attestation",
]

_ALL_CHANNELS = [
    ("RBI_CMS", "RBI"),
    ("RBI_APPELLATE_AUTHORITY", "RBI"),
    ("WAIT_FOR_RE", "RBI"),
    ("COMPLAIN_TO_RE", "RBI"),
    ("TRACK_EXISTING", "RBI"),
    ("LIMITATION_RISK", "RBI"),
    ("WINDOW_CLOSED", "RBI"),
    ("NOT_RB_IOS", "RBI"),
    ("EPFIGMS", "EPFO"),
    ("CPGRAMS", "EPFO"),
    ("CPGRAMS_RTI", "EPFO"),
    ("EPFO_FIELD_OFFICE_CLOSED_EST", "EPFO"),
    ("JOINT_DECLARATION", "EPFO"),
    ("SEED_KYC", "EPFO"),
    ("MARK_EXIT", "EPFO"),
    ("FILE_CLAIM", "EPFO"),
    ("WAIT_CHARTER_SLA", "EPFO"),
    ("PROVIDE_DATES", "EPFO"),
]


@pytest.mark.parametrize(("channel", "track"), _ALL_CHANNELS)
def test_prompts_have_zero_test_case_overfitting(channel: str, track: str) -> None:
    gate = _gate(channel=channel, track=track)
    prompt = build_system_prompt(gate)
    combined = f"{prompt}\n{FOLLOWUP_INSTRUCTIONS}"
    for forbidden in _FORBIDDEN_OVERFIT_STRINGS:
        assert forbidden.lower() not in combined.lower(), f"Overfit string {forbidden!r} in {channel}"

    if channel == "RBI_APPELLATE_AUTHORITY":
        assert "Appellate Authority" in prompt
        assert "Consumer Education and Protection Department" in prompt
    else:
        assert "Appellate Authority" not in prompt
        assert "CEPD" not in prompt


def test_followup_instructions_contain_generic_rebuttal_guidance() -> None:
    text = FOLLOWUP_INSTRUCTIONS.lower()
    assert "rejection reason" in text
    assert "non-speaking" in text
    assert "audit logs" in text or "underlying records" in text
    assert "burden of proof" in text
    assert "speaking order" in text


def test_channel_addressee_fallback_uses_portal_name() -> None:
    gate = _gate(channel="CUSTOM_FUTURE_CHANNEL", track="RBI")
    assert "RBI CMS Portal" in channel_addressee_instruction(gate)


# ---------------------------------------------------------------------------
# 3. Hardened generic JSON parser
# ---------------------------------------------------------------------------

def test_parse_json_object_handles_fences_raw_newlines_and_trailing_prose() -> None:
    raw = (
        "Here is the JSON:\n"
        "```json\n"
        '{"diagnosis": "Line 1\nLine 2", "draft_body": "To\nThe Ombudsman\n\nSir,"}\n'
        "```\n"
        "Hope this helps!"
    )
    parsed = parse_json_object(raw)
    assert parsed["diagnosis"] == "Line 1\nLine 2"
    assert "The Ombudsman" in parsed["draft_body"]


# ---------------------------------------------------------------------------
# 4. Generic post-draft validator + single auto-retry
# ---------------------------------------------------------------------------

def test_validate_draft_output_catches_generic_defects() -> None:
    gate = _gate(channel="RBI_CMS", track="RBI")
    issues = validate_draft_output(
        data={
            "diagnosis": "As stated in the gate result, cite 123e4567-e89b-12d3-a456-426614174000.",
            "draft_body": "You should write to the Appellate Authority (CEPD) regarding 123e4567-e89b-12d3-a456-426614174000.",
        },
        gate=gate,
    )
    joined = " ".join(issues).lower()
    assert "advice" in joined
    assert "uuid" in joined
    assert "appellate authority" in joined
    assert "internal prompt wording" in joined


def test_generate_pack_triggers_at_most_one_retry_on_validation_issue() -> None:
    chunk = _chunk("123e4567-e89b-12d3-a456-426614174000", "CIRC-2024")

    class FakeGemini:
        enabled = True
        calls = 0

        async def generate(self, **kwargs) -> GeminiResult:
            self.calls += 1
            if self.calls == 1:
                payload = {
                    "diagnosis": "Short diagnosis.",
                    "citations": [
                        {
                            "chunk_id": chunk.id,
                            "circular_no": chunk.circular_no,
                            "clause_ref": "Para 1",
                            "quote": "Official regulatory text.",
                        }
                    ],
                    "draft_body": "You should send this to the Appellate Authority (CEPD).",
                    "evidence_checklist": ["Receipt"],
                    "escalation_ladder": ["Step 1"],
                    "rti_draft": "",
                }
            else:
                payload = {
                    "diagnosis": "Short diagnosis.",
                    "citations": [
                        {
                            "chunk_id": chunk.id,
                            "circular_no": chunk.circular_no,
                            "clause_ref": "Para 1",
                            "quote": "Official regulatory text.",
                        }
                    ],
                    "draft_body": "To\nThe Reserve Bank Ombudsman\n\nRespected Sir/Madam,\nI request redressal.",
                    "evidence_checklist": ["Receipt"],
                    "escalation_ladder": ["Step 1"],
                    "rti_draft": "",
                }
            return GeminiResult(text=json.dumps(payload), input_tokens=100, output_tokens=100, cost_inr=0.01, raw={})

    fake = FakeGemini()
    pack = asyncio.run(
        generate_pack(
            gemini=fake,
            gate=_gate(channel="RBI_CMS", track="RBI"),
            chunks=[chunk],
            redacted_summary="My bank delayed my credit card closure.",
            followup_question="The bank closed my complaint with a generic template reply.",
        )
    )
    assert fake.calls == 2
    assert "Reserve Bank Ombudsman" in pack.draft_body
    assert "Appellate Authority" not in pack.draft_body


# ---------------------------------------------------------------------------
# 5. New official RBI corpus seed entries
# ---------------------------------------------------------------------------

def test_new_rbi_circulars_present_in_seed_and_corpus_files() -> None:
    seed_by_no = {d["circular_no"]: d for d in all_seed_documents()}
    disk_by_no = {d["circular_no"]: d for d in read_seed_documents()}

    for store in (seed_by_no, disk_by_no):
        cc = store["DoR.AUT.REC.No.27/24.01.041/2022-23"]
        assert cc["status"] == "active"
        assert "rbi.org.in" in cc["source_url"]
        cc_blob = " ".join(s["content"] for s in cc["sections"])
        assert "seven working days" in cc_blob
        assert "₹500" in cc_blob
        assert "twice the value" in cc_blob

        prop = store["DoR.MCS.REC.38/01.01.001/2023-24"]
        assert prop["status"] == "active"
        assert "rbi.org.in" in prop["source_url"]
        prop_blob = " ".join(s["content"] for s in prop["sections"])
        assert "30 days" in prop_blob
        assert "₹5,000" in prop_blob


# ---------------------------------------------------------------------------
# 6. Multi-key Gemini embedding failover
# ---------------------------------------------------------------------------

def test_settings_embedding_api_keys_deduplicates_in_order() -> None:
    s = Settings(
        gemini_api_key="key-primary",
        gemini_api_keys="key-primary, key-second , key-third",
        gemini_embedding_fallback_key="key-second",
    )
    assert s.embedding_api_keys == ["key-primary", "key-second", "key-third"]
    assert s.has_embeddings is True


def test_embed_texts_fails_over_on_429_and_503_without_logging_secrets(caplog: pytest.LogCaptureFixture) -> None:
    seen_keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        key = request.headers.get("x-goog-api-key", "")
        seen_keys.append(key)
        if key == "secret-key-1":
            return httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}})
        if key == "secret-key-2":
            return httpx.Response(503, json={"error": {"message": "unavailable"}})
        return httpx.Response(200, json={"embeddings": [{"values": [0.1, 0.2, 0.3]}]})

    settings = Settings(
        gemini_api_key="secret-key-1",
        gemini_api_keys="secret-key-2",
        gemini_embedding_fallback_key="secret-key-3",
    )

    async def _run() -> list[float]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await embed_query("failed imps transaction", settings, client=client)

    with caplog.at_level(logging.WARNING):
        vec = asyncio.run(_run())

    assert vec == [0.1, 0.2, 0.3]
    assert seen_keys == ["secret-key-1", "secret-key-2", "secret-key-3"]
    for secret in ("secret-key-1", "secret-key-2", "secret-key-3"):
        assert secret not in caplog.text


def test_embed_texts_raises_safe_error_when_all_keys_exhausted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}})

    settings = Settings(gemini_api_key="secret-alpha", gemini_embedding_fallback_key="secret-beta")

    async def _run() -> list[list[float]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await embed_texts(["hello"], settings, client=client)

    with pytest.raises(EmbeddingError) as exc_info:
        asyncio.run(_run())
    msg = str(exc_info.value)
    assert "secret-alpha" not in msg
    assert "secret-beta" not in msg
    assert "429" in msg
