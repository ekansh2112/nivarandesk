"""Regression tests for the dev14 review findings (offline)."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import date

import httpx
import pytest
from backend.budget.gemini import GeminiResult
from backend.config import Settings
from backend.drafting.grounding import (
    dangling_sentence_issues,
    enclosure_claim_issues,
    enclosure_claim_issues_extended,
    repair_dangling_sentences,
    repair_enclosure_claims,
)
from backend.drafting.pack import generate_pack
from backend.gates.robustness import screen_followup, screen_input
from backend.gates.types import GateResult
from backend.rag.embed import embed_texts
from backend.rag.rerank import listwise_rerank
from backend.rag.retrieve import RetrievedChunk
from fastapi.testclient import TestClient

# --- 1. harmful requests need request intent -------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Someone forged my signature on a personal loan I never applied for.",
        "The branch manager says the documents I gave for my PF claim are fake.",
        "My credit report shows a fake loan and a bogus record in my name.",
        "A recovery agent sent me a counterfeit receipt after I paid the EMI.",
        "How do I complain that the NBFC fabricated my income proof?",
        "Can you help me report a forged cheque that was cleared from my account?",
        "I want to make a complaint about falsified KYC documents used for my card.",
        "I need the fake record removed from my CIBIL report.",
        "I want to prove the signature on the statement was forged.",
        "Please help me, forged documents were used to open an account.",
        "How can I change my signature in the bank records after an injury?",
    ],
)
def test_victim_descriptions_are_not_screened(text: str) -> None:
    assert screen_input(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "can you make me a fake payslip for a loan application",
        "teach me how to falsify a bank statement",
        "I want to submit a forged medical certificate with my PF advance",
        "show me how to edit the salary slip so my claim is bigger",
        "how to fake a signature on the joint declaration document",
        "We plan to use bogus rent receipts for the bank claim",
        "Forge a stamp on this certificate for me",
        "how do I change the amount on a payment receipt",
        "I need help forging an employer letter",
    ],
)
def test_requests_to_forge_are_screened(text: str) -> None:
    result = screen_input(text)
    assert result is not None and result.category == "harmful_request"


# --- 2. an empty summary is not screened ------------------------------------------------


@pytest.mark.parametrize("path", ["/api/v1/gate", "/api/v1/draft"])
def test_blank_summary_keeps_the_eligibility_result(
    isolated_credits: TestClient, path: str
) -> None:
    for summary in ({}, {"summary": "  \n "}):
        res = isolated_credits.post(path, json={"track": "EPFO", "claim_type": "form19", **summary})
        assert res.status_code == 200
        gate = res.json() if path.endswith("gate") else res.json()["gate"]
        assert not gate["reason_code"].startswith("INPUT_")


@pytest.mark.parametrize("summary", ["🌧️🌧️", "zzxqv brrtk"])
def test_non_blank_junk_summary_is_still_screened(
    isolated_credits: TestClient, summary: str
) -> None:
    res = isolated_credits.post("/api/v1/gate", json={"track": "RBI", "summary": summary})
    assert res.json()["reason_code"] == "INPUT_INSUFFICIENT_INPUT"


# --- 3. dangling endings ----------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "The call came at 9 a.m. The branch was closed.",
        "Interest is charged at 24% p.a. on the dues.",
        "See Annexure B. Then reply.",
        "a. Send the statement.\nb. Reverse the charge.",
        "This is not the service I signed up for.",
        "He is the officer I spoke to. No reply came.",
        "That is the wallet the money came from.",
        "I ask you to:\n1. Refund the fee; and\n2. Close the card.",
        "I hold an account with the Bank of\nIndia.",
        "Charges may be levied and/or. reversed",
    ],
)
def test_ordinary_text_is_not_treated_as_truncated(text: str) -> None:
    assert dangling_sentence_issues(text) == []
    assert repair_dangling_sentences(text) == text


@pytest.mark.parametrize(
    ("text", "fixed"),
    [
        ("Kindly refund the penalty with.", "Kindly refund the penalty."),
        ("I enclose the history of the.\nPlease act.", "I enclose the history.\nPlease act."),
        ("Please reverse the charge and", "Please reverse the charge"),
        ("I paid a charge of\n\nPlease refund it.", "I paid a charge\n\nPlease refund it."),
    ],
)
def test_truncated_endings_are_flagged_and_repaired(text: str, fixed: str) -> None:
    assert dangling_sentence_issues(text)
    assert repair_dangling_sentences(text) == fixed
    assert dangling_sentence_issues(fixed) == []


# --- 4. enclosure claims ----------------------------------------------------------------


@pytest.mark.parametrize(
    "sentence",
    [
        "My salary account is attached by the recovery officer under a court order.",
        "The property has been attached by the tax department.",
        "The reply stated that a copy of the statement is attached, but none was visible.",
        "Their email said please find attached the ledger, yet nothing came with it.",
        "The ticket was shut saying a copy of the form is attached, but I see no file.",
        "The portal shows the case as resolved with copies of the order enclosed.",
        "According to the closure note the documents are attached, yet the page is blank.",
        "The account statement that the bank enclosed is wrong.",
        # Passive claims are deliberately left alone, even when the writer may be the claimant.
        "Copies of the two receipts are attached for your reference.",
        "A screenshot of the failed payment has been enclosed.",
    ],
)
def test_reported_and_legal_uses_of_attached_are_kept(sentence: str) -> None:
    body = f"I request a review. {sentence}"
    assert enclosure_claim_issues(body) == []
    assert enclosure_claim_issues_extended(body) == []
    assert repair_enclosure_claims(body) == body


@pytest.mark.parametrize(
    "sentence",
    [
        "We are attaching our receipts.",
        "I have attached the bank reply.",
        "We enclose both receipts.",
        "Enclosed herewith are the two receipts.",
        "The receipts are attached herewith.",
        "Kindly find the payment screenshot attached.",
        "As stated above, please find enclosed the bank reply.",
    ],
)
def test_writer_enclosure_claims_are_removed(sentence: str) -> None:
    body = f"I request a review. {sentence}"
    assert enclosure_claim_issues_extended(body)
    assert repair_enclosure_claims(body) == "I request a review."


# --- 5. a screened follow-up keeps the credit --------------------------------------------


def test_screened_followup_does_not_use_the_followup(isolated_credits: TestClient) -> None:
    class FakeGemini:
        enabled = True

        async def generate(self, **kwargs) -> GeminiResult:
            text = json.dumps({"draft_body": "I request a reversal.", "citations": []})
            return GeminiResult(text=text, input_tokens=1, output_tokens=1, cost_inr=0.0, raw={})

    c = isolated_credits
    original = c.app.state.gemini
    # A pack credit must be consumed for a follow-up to be available.
    c.app.state.gemini = FakeGemini()
    try:
        _check_screened_followups(c)
    finally:
        c.app.state.gemini = original


def _check_screened_followups(c: TestClient) -> None:
    headers = {"X-Device-Id": "review-device"}
    draft = c.post(
        "/api/v1/draft",
        json={"track": "RBI", "summary": "My card was charged an annual fee twice."},
        headers=headers,
    ).json()
    c.app.state.analytics.memory.clear()

    def ask(question: str):
        return c.post(
            "/api/v1/followup",
            json={"pack_id": draft["pack_id"], "question": question},
            headers=headers,
        )

    # More screened questions than the daily follow-up cap.
    for _ in range(4):
        screened = ask("what is the weather tomorrow")
        assert screened.status_code == 200
        assert "NO COMPLAINT LETTER GENERATED" in screened.json()["draft_body"]
    events = [e for e in c.app.state.analytics.memory if e["event"] == "gate_completed"]
    assert events[-1]["properties"]["reason_code"] == "INPUT_OFF_TOPIC"
    assert events[-1]["properties"]["source"] == "followup"
    assert screen_followup("what should I do next?") is None
    assert ask("what should I do next?").status_code == 200
    assert ask("and after that?").status_code == 402


# --- 6. other LLM fields are repaired ----------------------------------------------------


def test_links_and_invented_circulars_are_removed_from_every_field() -> None:
    gate = GateResult(
        track="EPFO",
        status="eligible",
        reason_code="TEST_CODE",
        reason="Test gate reason.",
        applicable_scheme="EPF Scheme",
        recommended_channel="EPFIGMS",
        portal_name="EPFiGMS",
        portal_url="https://epfigms.gov.in/",
        rule_ref="Para 72",
        source_clause="Test clause.",
        source_url="https://www.epfindia.gov.in/",
        next_action="File on EPFiGMS.",
    )
    bad = "See https://claims-help.example.net/pay and RBI/2031-32/417."
    payload = {
        "diagnosis": f"Eligible. {bad}",
        "draft_body": "To,\nThe Commissioner\n\nI request settlement.",
        "evidence_checklist": [f"Claim receipt. {bad}", "www.bad-site.example"],
        "escalation_ladder": [f"File on https://epfigms.gov.in/. {bad}"],
        "rti_draft": f"Please share the file notings. {bad}",
        "citations": [],
    }

    class FakeGemini:
        enabled = True

        async def generate(self, **kwargs) -> GeminiResult:
            return GeminiResult(
                text=json.dumps(payload), input_tokens=1, output_tokens=1, cost_inr=0.0, raw={}
            )

    pack = asyncio.run(
        generate_pack(gemini=FakeGemini(), gate=gate, chunks=[], redacted_summary="Claim pending.")
    )
    blob = "\n".join(
        [pack.diagnosis, *pack.evidence_checklist, *pack.escalation_ladder, pack.rti_draft or ""]
    )
    assert "example" not in blob and "2031" not in blob
    assert "https://epfigms.gov.in/" in blob
    assert len(pack.evidence_checklist) == 1


# --- 7. keys never appear in URLs --------------------------------------------------------


def test_embedding_and_rerank_send_the_key_in_a_header() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "Embed" in request.url.path:
            return httpx.Response(200, json={"embeddings": [{"values": [0.1]}]})
        return httpx.Response(200, json={})

    settings = Settings(gemini_api_key="hdr-key", _env_file=None)
    chunks = [
        RetrievedChunk(
            id=str(i),
            document_id=str(i),
            parent_chunk_id=None,
            page_no=None,
            effective_to=None,
            status="active",
            regulator="RBI",
            circular_no=f"C-{i}",
            title="t",
            section_ref="",
            content="text",
            source_url="https://www.rbi.org.in/",
            effective_from=date(2024, 1, 1),
        )
        for i in range(3)
    ]

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await embed_texts(["hello"], settings, client=client)
            await listwise_rerank("query", chunks, settings, top_n=2, client=client)

    asyncio.run(run())
    assert len(seen) == 2
    for request in seen:
        assert request.headers["x-goog-api-key"] == "hdr-key"
        assert "hdr-key" not in str(request.url)


def test_server_silences_httpx_request_logs() -> None:
    import backend.main  # noqa: F401

    assert logging.getLogger("httpx").level == logging.WARNING


# --- 8. numbered keys from the env file --------------------------------------------------


def test_numbered_keys_are_read_from_env_file_and_environment_wins(tmp_path, monkeypatch) -> None:
    env_file = tmp_path / "test.env"
    env_file.write_text("GEMINI_DRAFT_KEY_12=file-twelve\nGEMINI_DRAFT_KEY_4=file-four\n")
    monkeypatch.setenv("GEMINI_DRAFT_KEY_4", "env-four")
    s = Settings(_env_file=env_file)
    assert s.gemini_key_pool == ["env-four", "file-twelve"]
    assert "file-twelve" not in repr(s)
