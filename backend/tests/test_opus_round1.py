"""Regression tests for the Opus round 1 review findings (all offline)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime

import httpx
import pytest
from backend.api.deps import client_ip
from backend.budget.gemini import GeminiResult
from backend.budget.ledger import BudgetExceeded, InMemoryBudgetStore
from backend.budget.providers import DraftingChain, ProvidersExhausted
from backend.config import Settings
from backend.credits.meter import InMemoryCreditStore
from backend.credits.rate_limit import InMemoryRateLimiter, window_floor
from backend.drafting.grounding import (
    foreign_tokens,
    off_topic_citation_issues,
    repair_draft,
    repair_guarantees,
)
from backend.drafting.pack import (
    build_deterministic_pack,
    channel_addressee_instruction,
    gate_after_followup,
    generate_pack,
    reports_institution_reply,
)
from backend.gates.engine import evaluate_gate
from backend.gates.types import GateRequest
from backend.privacy.redactor import redact
from backend.rag.embed import EmbeddingError, embed_query
from backend.rag.retrieve import RetrievedChunk
from backend.verify.citations import verify_citations
from fastapi.testclient import TestClient
from starlette.requests import Request

TODAY = date(2026, 12, 1)


def _request(*forwarded: str, **named: str) -> Request:
    headers = [(b"x-forwarded-for", v.encode()) for v in forwarded]
    headers += [(k.replace("_", "-").encode(), v.encode()) for k, v in named.items()]
    return Request({"type": "http", "headers": headers, "client": ("10.0.0.1", 1)})


def test_client_ip_takes_the_rightmost_hop() -> None:
    assert client_ip(_request("9.9.9.9, 1.2.3.4")) == "1.2.3.4"
    assert client_ip(_request("9.9.9.9", "1.2.3.4")) == "1.2.3.4"
    assert client_ip(_request("1.2.3.4")) == "1.2.3.4"
    assert client_ip(_request()) == "10.0.0.1"


def test_client_ip_prefers_edge_headers() -> None:
    chain = "9.9.9.9, 1.2.3.4, 172.16.0.1"
    both = _request(chain, true_client_ip=" 5.5.5.5 ", cf_connecting_ip="6.6.6.6")
    assert client_ip(both) == "5.5.5.5"
    assert client_ip(_request(chain, cf_connecting_ip="6.6.6.6")) == "6.6.6.6"
    assert client_ip(_request(chain, true_client_ip=" ")) == "172.16.0.1"


@pytest.mark.parametrize(("hops", "expected"), [(1, "172.16.0.1"), (2, "1.2.3.4"), (9, "9.9.9.9")])
def test_client_ip_counts_trusted_hops(monkeypatch, hops: int, expected: str) -> None:
    settings = Settings(trusted_proxy_hops=hops, _env_file=None)
    monkeypatch.setattr("backend.api.deps.get_settings", lambda: settings)
    assert client_ip(_request("9.9.9.9, 1.2.3.4, , 172.16.0.1")) == expected


def _chunk(content: str = "Clause 10(2) applies.", section: str = "Clause 10") -> RetrievedChunk:
    return RetrievedChunk(
        id="c1",
        document_id="d1",
        parent_chunk_id=None,
        section_ref=section,
        page_no=None,
        content=content,
        circular_no="RB-IOS-2026",
        title="Reserve Bank - Integrated Ombudsman Scheme, 2026",
        source_url="https://rbidocs.rbi.org.in/x.pdf",
        effective_from=date(2026, 7, 1),
        effective_to=None,
        status="active",
        regulator="RBI",
    )


def test_invented_clause_is_stripped() -> None:
    result = verify_citations(
        retrieved=[_chunk()],
        proposed=[],
        draft_body="Under Clause 99(4) and Clause 9 I seek relief under Clause 10(2).",
    )
    assert {"Clause 99(4)", "Clause 9"} <= set(result.stripped)
    assert "99" not in result.draft_body and "Clause 10(2)" in result.draft_body


def test_reference_spelling_variants_and_gate_lists_are_supported() -> None:
    result = verify_citations(
        retrieved=[_chunk()],
        proposed=[],
        draft_body="Under RB-IOS, 2026, Clause 16 and Form-19 apply.",
        gate_facts="Clauses 15, 16 and 17; Form 19 / 10C",
    )
    assert result.stripped == []


# --- budget: free Gemini vs paid TriStack -----------------------------------


def _run_chain(settings: Settings, budget: InMemoryBudgetStore, handler) -> GeminiResult:
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await DraftingChain(settings, budget, http=http).generate(
                endpoint="draft",
                system="s",
                user="u",
                max_output_tokens=100,
                reserve_in=1_000_000,
                reserve_out=1_000_000,
            )

    return asyncio.run(run())


def _gemini_response(_: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": "{}"}]}}],
            "usageMetadata": {"promptTokenCount": 900_000, "candidatesTokenCount": 900_000},
        },
    )


def test_free_gemini_never_counts_against_the_cap() -> None:
    budget = InMemoryBudgetStore(cap_inr=1)
    settings = Settings(gemini_api_keys="k1", _env_file=None)
    assert _run_chain(settings, budget, _gemini_response).cost_inr == 0.0
    snap = asyncio.run(budget.snapshot())
    assert snap.spent_inr == 0 and not snap.exhausted
    assert [r["input_tokens"] for r in budget.rows.values()] == [900_000]


def test_tristack_reserves_and_settles_real_cost() -> None:
    budget = InMemoryBudgetStore(cap_inr=750)
    settings = Settings(tristack_api_key="ts", _env_file=None)

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"content": "{}", "cost": {"paise": 75_000}})

    _run_chain(settings, budget, handler)
    assert asyncio.run(budget.snapshot()).exhausted
    with pytest.raises(BudgetExceeded):
        _run_chain(settings, budget, handler)
    # With a free key in the pool an exhausted cap never blocks Gemini.
    both = Settings(gemini_api_keys="k1", tristack_api_key="ts", _env_file=None)
    assert _run_chain(both, budget, _gemini_response).provider == "gemini_draft_1"


def test_non_json_success_body_fails_over() -> None:
    settings = Settings(gemini_api_keys="k1,k2", _env_file=None)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["x-goog-api-key"] == "k1":
            return httpx.Response(200, text="<html>oops</html>")
        return _gemini_response(request)

    res = _run_chain(settings, InMemoryBudgetStore(), handler)
    assert res.provider == "gemini_draft_2"


def test_rate_limited_embedding_key_is_skipped_next_time() -> None:
    settings = Settings(gemini_api_keys="k1,k2", _env_file=None)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["x-goog-api-key"])
        return httpx.Response(429, text="quota")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            for _ in range(2):
                with pytest.raises(EmbeddingError):
                    await embed_query("q", settings, client=http)

    asyncio.run(run())
    assert seen == ["k1", "k2"]


# --- credits -----------------------------------------------------------------

RBI_DRAFT = {
    "track": "RBI",
    "entity_type": "bank",
    "bank_complaint_date": "2026-10-01",
    "today": "2026-12-01",
    "summary": "UPI payment failed and money was not refunded by my bank.",
}
HEADERS = {"X-Device-Id": "round1-device", "X-Forwarded-For": "198.51.100.7"}


class _Chain:
    enabled = True

    def __init__(self, outcome) -> None:
        self.outcome = outcome
        self.calls = 0

    async def generate(self, **kwargs) -> GeminiResult:
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return GeminiResult(
            text=self.outcome, input_tokens=1, output_tokens=1, cost_inr=0.0, raw={}
        )


@pytest.fixture()
def api(client: TestClient):
    original = client.app.state.gemini
    client.app.state.credits = InMemoryCreditStore()
    client.app.state.budget = InMemoryBudgetStore(cap_inr=750)
    client.app.state.rate_limiter = InMemoryRateLimiter()
    yield client
    client.app.state.gemini = original


def _remaining(api: TestClient) -> int:
    return api.get("/api/v1/credits", headers=HEADERS).json()["packs_remaining"]


@pytest.mark.parametrize(
    ("outcome", "status"),
    [
        (ProvidersExhausted("down"), 429),
        (BudgetExceeded(750, 750), 200),
        (RuntimeError("boom"), 200),
        ("not json", 200),
    ],
)
def test_pack_credit_is_refunded_without_an_llm_draft(api: TestClient, outcome, status) -> None:
    api.app.state.gemini = _Chain(outcome)
    assert api.post("/api/v1/draft", json=RBI_DRAFT, headers=HEADERS).status_code == status
    assert _remaining(api) == 3


def test_followup_credit_is_refunded_and_screened_reply_keeps_gate_code(api: TestClient) -> None:
    letter = json.dumps({"draft_body": "To,\nThe Reserve Bank Ombudsman\n\nI request a refund."})
    api.app.state.gemini = _Chain(letter)
    pack_id = api.post("/api/v1/draft", json=RBI_DRAFT, headers=HEADERS).json()["pack_id"]
    assert _remaining(api) == 2

    screened = api.post(
        "/api/v1/followup",
        json={"pack_id": pack_id, "question": "what is the weather tomorrow"},
        headers=HEADERS,
    ).json()
    assert screened["gate"]["reason_code"] == "INPUT_OFF_TOPIC"

    body = {"pack_id": pack_id, "question": "Please shorten the letter."}
    api.app.state.gemini = _Chain(ProvidersExhausted("down"))
    assert api.post("/api/v1/followup", json=body, headers=HEADERS).status_code == 429
    api.app.state.gemini = _Chain(letter)
    assert api.post("/api/v1/followup", json=body, headers=HEADERS).status_code == 200


def test_out_of_scope_draft_costs_nothing(api: TestClient) -> None:
    api.app.state.gemini = chain = _Chain("{}")
    body = {"track": "RBI", "summary": "Star Health rejected my health insurance claim."}
    res = api.post("/api/v1/draft", json=body, headers=HEADERS).json()
    assert res["gate"]["reason_code"] == "OUT_OF_SCOPE_INSURANCE"
    assert "OUT OF SCOPE" in res["draft_body"]
    assert chain.calls == 0 and _remaining(api) == 3


@pytest.mark.parametrize(
    ("body", "reason_code"),
    [
        ({**RBI_DRAFT, "bank_complaint_date": "2026-01-01"}, "BEYOND_90_DAY_WINDOW"),
        ({"track": "EPFO", "summary": "My PF money."}, "EPFO_INSUFFICIENT_FACTS"),
    ],
)
def test_procedural_out_of_scope_draft_costs_a_credit(api: TestClient, body, reason_code) -> None:
    letter = json.dumps({"draft_body": "To,\nThe Grievance Officer\n\nPlease help."})
    api.app.state.gemini = chain = _Chain(letter)
    res = api.post("/api/v1/draft", json=body, headers=HEADERS).json()
    assert res["gate"]["status"] == "out_of_scope"
    assert res["gate"]["reason_code"] == reason_code
    assert res["llm_used"] and chain.calls >= 1 and _remaining(api) == 2
    followup = {"pack_id": res["pack_id"], "question": "Please shorten the letter."}
    assert api.post("/api/v1/followup", json=followup, headers=HEADERS).status_code == 200
    assert api.post("/api/v1/followup", json=followup, headers=HEADERS).status_code == 402


def test_screened_input_draft_costs_nothing(api: TestClient) -> None:
    api.app.state.gemini = chain = _Chain("{}")
    body = {"track": "RBI", "summary": "what is the weather tomorrow"}
    res = api.post("/api/v1/draft", json=body, headers=HEADERS).json()
    assert res["gate"]["reason_code"] == "INPUT_OFF_TOPIC"
    assert chain.calls == 0 and _remaining(api) == 3


def test_gate_never_calls_the_llm_reranker(api: TestClient, monkeypatch) -> None:
    from backend.api import routes

    async def forbidden(*args, **kwargs):
        raise AssertionError("rerank called on /gate")

    monkeypatch.setattr(routes, "listwise_rerank", forbidden)
    monkeypatch.setattr(api.app.state.settings, "gemini_api_keys", "k1")
    monkeypatch.setattr(routes, "cache_key", lambda *parts: "uncached-" + str(id(parts)))

    async def no_embedding(*args, **kwargs):
        raise EmbeddingError("down")

    monkeypatch.setattr("backend.rag.embed.embed_query", no_embedding)
    res = api.post("/api/v1/gate", json=RBI_DRAFT, headers=HEADERS)
    assert res.status_code == 200 and res.json()["citations"]


def test_feedback_is_rate_limited_and_raw_ip_is_not_a_key(api: TestClient) -> None:
    body = {"track": "RBI", "helpful": True}
    codes = [
        api.post("/api/v1/feedback", json=body, headers=HEADERS).status_code for _ in range(11)
    ]
    assert codes[:10] == [200] * 10 and codes[10] == 429
    assert not any("198.51.100.7" in k for k in api.app.state.rate_limiter._hits)


def test_minute_windows_bucket_per_minute() -> None:
    first = window_floor(datetime(2026, 1, 1, 10, 5, 1, tzinfo=UTC), 60)
    assert first == window_floor(datetime(2026, 1, 1, 10, 5, 59, tzinfo=UTC), 60)
    assert first == datetime(2026, 1, 1, 10, 5, tzinfo=UTC)


# --- gates, templates, follow-ups -------------------------------------------


def _gate(**kw):
    base = {"track": "RBI", "entity_type": "bank", "today": TODAY}
    base.update(kw)
    return evaluate_gate(GateRequest(**base))


@pytest.mark.parametrize(
    "summary",
    [
        "I reported to cybercrime/NCRP and asked the bank to freeze the fraudster's account "
        "but it didn't.",
        "Hotel pre-authorization hold on my credit card never released.",
        "I filed a police complaint; the beneficiary account was not frozen by my bank.",
    ],
)
def test_scope_false_positives(summary: str) -> None:
    assert not _gate(summary=summary).reason_code.startswith("OUT_OF_SCOPE_")


@pytest.mark.parametrize(
    "summary",
    [
        "My bank account was frozen on cyber police instructions.",
        "Police marked a lien on my salary account.",
        "Cyber cell asked the bank to freeze my account.",
        "I sent money to the recipient and now my account is frozen by police.",
    ],
)
def test_own_account_freeze_is_still_out_of_scope(summary: str) -> None:
    assert _gate(summary=summary).reason_code == "OUT_OF_SCOPE_POLICE_LIEN"


def test_fallback_letter_follows_the_channel() -> None:
    pack = build_deterministic_pack(gate=_gate(), chunks=[], redacted_summary="Fee charged.")
    assert "Grievance Redressal Officer" in pack.draft_body
    for claim in ("Ombudsman", "I first complained", "not a duplicate"):
        assert claim not in pack.draft_body


def test_hfc_pack_names_nhb_and_never_contradicts_itself() -> None:
    gate = _gate(entity_type="hfc")
    pack = build_deterministic_pack(gate=gate, chunks=[], redacted_summary="Charges.")
    assert "NHB" in gate.portal_name
    assert "DO NOT FILE" not in pack.draft_body
    assert "RBI CMS" not in " ".join(pack.escalation_ladder + pack.evidence_checklist)


@pytest.mark.parametrize(
    ("kw", "reason_code"),
    [
        ({"bank_complaint_date": date(2026, 1, 1)}, "BEYOND_90_DAY_WINDOW"),
        (
            {"bank_complaint_date": date(2026, 1, 1), "cause_of_action_date": date(2020, 1, 1)},
            "BEYOND_LIMITATION",
        ),
    ],
)
def test_nodal_officer_result_has_no_portal_link(kw, reason_code: str) -> None:
    gate = _gate(**kw)
    assert gate.reason_code == reason_code and gate.portal_url == ""
    pack = build_deterministic_pack(gate=gate, chunks=[], redacted_summary="Fee.")
    assert not any(line.endswith("— ") for line in pack.evidence_checklist)


def test_other_entity_does_not_call_the_helpline_a_regulator() -> None:
    gate = _gate(entity_type="other")
    assert gate.portal_name == "National Consumer Helpline (NCH)"
    assert gate.portal_url == "https://consumerhelpline.gov.in/"
    ladder = build_deterministic_pack(gate=gate, chunks=[], redacted_summary="x").escalation_ladder
    assert "Grievance Redressal Officer" in ladder[0]
    assert "National Consumer Helpline" in ladder[1] and "sector regulator" in ladder[1]
    assert "supervising regulator" not in " ".join(ladder)


def test_provide_dates_letter_is_addressed_to_the_rpfc() -> None:
    gate = evaluate_gate(GateRequest(track="EPFO", summary="My PF money.", today=TODAY))
    assert gate.recommended_channel == "PROVIDE_DATES"
    pack = build_deterministic_pack(gate=gate, chunks=[], redacted_summary="x")
    assert pack.draft_body.startswith("To\nThe Regional Provident Fund Commissioner (RPFC)")
    assert "EPFO FAQ" not in channel_addressee_instruction(gate)


def test_budget_exceeded_is_not_swallowed() -> None:
    with pytest.raises(BudgetExceeded):
        asyncio.run(
            generate_pack(
                gemini=_Chain(BudgetExceeded(1, 1)),
                gate=_gate(),
                chunks=[],
                redacted_summary="x",
            )
        )


def test_reported_reply_upgrades_a_waiting_gate() -> None:
    gate = _gate(bank_complaint_date=date(2026, 11, 20))
    assert gate.recommended_channel == "WAIT_FOR_RE"
    assert gate_after_followup(gate, "The bank rejected my complaint.").recommended_channel == (
        "RBI_CMS"
    )
    for text in (
        "The bank has not replied yet.",
        "What if they reject it?",
        "Add that I paid twice.",
    ):
        assert not reports_institution_reply(text)
        assert gate_after_followup(gate, text) is gate


# --- grounding and privacy ----------------------------------------------------


def test_compound_words_and_truncation() -> None:
    body = "I am maintaining the disputed tradeline."
    assert repair_draft(draft_body=body, diagnosis="", user_text="", support_texts=[])[0] == body
    assert foreign_tokens("tradeline chargeback passbook autodebit payslip", []) == []
    assert foreign_tokens("I melalui this", []) == ["melalui"]


def test_only_outcome_guarantees_are_rewritten() -> None:
    kept = "The invocation of the bank guarantee was wrong."
    assert repair_guarantees(kept, "") == kept
    fixed = repair_guarantees(f"Compensation is guaranteed. {kept}", "")
    assert fixed == f"Compensation is due. {kept}"


def test_new_corpus_document_does_not_shift_topic_matching(monkeypatch) -> None:
    from backend.drafting import grounding
    from ingest import seed_data

    letter = "I rely on DoR.MCS.REC.38/01.01.001/2023-24 for my property documents."
    before = off_topic_citation_issues(letter, "UPI payment failed.")
    docs = seed_data.all_seed_documents()
    extra = {"circular_no": "NEW-1", "title": "Release of immovable property", "sections": []}
    monkeypatch.setattr(seed_data, "all_seed_documents", lambda: [*docs, extra])
    grounding.corpus_titles.cache_clear()
    try:
        assert before and off_topic_citation_issues(letter, "UPI payment failed.") == before
    finally:
        grounding.corpus_titles.cache_clear()


@pytest.mark.parametrize(
    "value",
    ["98765 43210", "+91 98765 43210", "98765-43210", "1234-5678-9012", "Aadhaar 2345-6789-0123"],
)
def test_spaced_and_hyphenated_identifiers_are_redacted(value: str) -> None:
    out = redact(f"reach me on {value} today").text
    assert "REDACTED" in out and not any(ch.isdigit() for ch in out.replace("+91", ""))
