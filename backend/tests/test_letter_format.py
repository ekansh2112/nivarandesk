"""Letter layout, amount placeholders, citation-removal tidy-up, excerpts and gate sources."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from backend.api.routes import _cite, _cite_model, _gate_citations, _request_facts
from backend.api.schemas import GateIn
from backend.drafting.grounding import (
    fill_amount_placeholders,
    off_topic_source,
    restore_letter_layout,
    single_user_amount,
)
from backend.drafting.pack import build_system_prompt
from backend.gates.types import GateResult
from backend.rag.retrieve import RetrievedChunk
from backend.verify.citations import (
    citation_excerpt,
    repair_dangling_connectors,
    verify_citations,
)

FLAT = (
    "To, The Reserve Bank Ombudsman, Reserve Bank of India, Via RBI CMS Portal (cms.rbi.org.in). "
    "Subject: Complaint against the bank for a failed ATM withdrawal. Respected Sir/Madam, "
    "I, [INSERT YOUR NAME], hold an account with the bank. On 1 Nov 2026 the ATM did not dispense "
    "cash. I request: 1. Reversal of the debit. 2. Compensation for the delay. "
    "Yours faithfully, [INSERT YOUR NAME] [INSERT YOUR CONTACT NUMBER] [INSERT YOUR EMAIL ADDRESS]. "
    "Enclosures (attach if available): 1. Copy of complaint dated 3 Nov 2026. "
    "2. Bank statement showing the debit."
)


def _words(text: str) -> list[str]:
    return text.split()


# --- 1. flat letters ---------------------------------------------------------------------


def test_flat_letter_gets_structure_without_changing_words() -> None:
    out = restore_letter_layout(FLAT)
    assert _words(out) == _words(FLAT)
    lines = out.split("\n")
    assert lines[:4] == [
        "To,",
        "The Reserve Bank Ombudsman,",
        "Reserve Bank of India,",
        "Via RBI CMS Portal (cms.rbi.org.in).",
    ]
    assert "\n\nSubject: Complaint" in out
    assert "\n\nRespected Sir/Madam,\n\nI, [INSERT YOUR NAME]" in out
    assert "I request:\n1. Reversal of the debit.\n2. Compensation for the delay." in out
    assert (
        "\n\nYours faithfully,\n[INSERT YOUR NAME]\n[INSERT YOUR CONTACT NUMBER]\n"
        "[INSERT YOUR EMAIL ADDRESS]." in out
    )
    assert out.endswith(
        "\n\nEnclosures (attach if available):\n1. Copy of complaint dated 3 Nov 2026.\n"
        "2. Bank statement showing the debit."
    )


def test_letter_with_newlines_is_unchanged() -> None:
    letter = "To,\nThe Manager\n\nSubject: X. Respected Sir, body. Yours faithfully, A"
    assert restore_letter_layout(letter) == letter
    assert restore_letter_layout("") == ""


def test_layout_does_not_split_mid_sentence_references() -> None:
    text = "Respected Sir, as per Para 3. The bank failed to reply to me. Thanking you, Yours faithfully, A"
    out = restore_letter_layout(text)
    assert _words(out) == _words(text)
    assert "Para 3. The bank" in out
    assert "Thanking you,\nYours faithfully," in out


def test_numbered_items_without_punctuation_are_split() -> None:
    text = (
        "Respected Sir, the bank did not reply. Yours faithfully, A. "
        "Enclosures (attach if available): 1. Copy of the initial complaint "
        "[INSERT REFERENCE NUMBER/DATE] 2. Copy of the bank's reply 3. Copy of the deposit receipt"
    )
    out = restore_letter_layout(text)
    assert _words(out) == _words(text)
    assert out.endswith(
        "Enclosures (attach if available):\n1. Copy of the initial complaint "
        "[INSERT REFERENCE NUMBER/DATE]\n2. Copy of the bank's reply\n"
        "3. Copy of the deposit receipt"
    )


def test_numbers_outside_a_sequence_are_not_split() -> None:
    text = "Respected Sir, I request: 1. Refund of the 3 debits 5. Thanking you, Yours faithfully, A"
    out = restore_letter_layout(text)
    assert _words(out) == _words(text)
    assert "1. Refund of the 3 debits 5." in out
    no_list = "Respected Sir, I paid on 2. Nov and 3. Dec. Yours faithfully, A"
    assert "on 2. Nov and 3. Dec." in restore_letter_layout(no_list)


def test_prompt_asks_for_line_breaks_and_no_assumed_attributes() -> None:
    gate = GateResult(
        track="RBI",
        status="eligible",
        reason_code="X",
        reason="",
        rule_ref="",
        source_clause="",
        source_url="",
        portal_url="",
        portal_name="",
        applicable_scheme="",
        recommended_channel="RBI_OMBUDSMAN",
        next_action="",
    )
    prompt = build_system_prompt(gate)
    assert "line breaks" in prompt
    assert "savings, current, salary" in prompt


# --- 2. amount placeholders ---------------------------------------------------------------


def test_single_amount_fills_placeholders() -> None:
    user = "My ATM withdrawal of Rs 10,000 failed but the amount of Rs. 10000 was debited."
    assert single_user_amount(user) == "Rs 10,000"
    text = "reversal of [INSERT AMOUNT]; debited Rs. [INSERT DISPUTED AMOUNT] and [AMOUNT]."
    assert fill_amount_placeholders(text, user) == (
        "reversal of Rs 10,000; debited Rs 10,000 and Rs 10,000."
    )


def test_amount_forms_are_recognised() -> None:
    assert single_user_amount("lost ₹2,500 in a UPI transfer") == "₹2,500"
    assert single_user_amount("1.5 lakh was deducted") == "1.5 lakh"
    assert single_user_amount("INR 150000 and Rs 1.5 lakh") == "INR 150000"
    assert single_user_amount("500 rupees charged") == "500 rupees"


def test_amount_fill_drops_repeated_currency() -> None:
    assert fill_amount_placeholders("[INSERT AMOUNT] rupees", "5000 rupees lost") == "5000 rupees"
    assert fill_amount_placeholders("a sum of [AMOUNT]/- only", "lost 5000/-") == "a sum of 5000/- only"
    assert fill_amount_placeholders("Rupees [INSERT AMOUNT]", "lost Rs 5,000") == "Rs 5,000"
    assert fill_amount_placeholders("[AMOUNT] rupees", "lost Rs 5,000") == "Rs 5,000"
    # An amount without its own currency keeps the letter's unit words.
    assert fill_amount_placeholders("Rupees [AMOUNT]/-", "1.5 lakh was deducted") == (
        "Rupees 1.5 lakh/-"
    )
    assert fill_amount_placeholders("[AMOUNT] rupees", "1.5 lakh was deducted") == "1.5 lakh rupees"


def test_zero_or_several_amounts_leave_placeholders() -> None:
    text = "credit [INSERT AMOUNT]"
    assert fill_amount_placeholders(text, "My UPI payment failed on 1 Nov 2026.") == text
    assert fill_amount_placeholders(text, "Rs 10,000 debited and a Rs 25 fee charged") == text


def test_personal_and_qualified_placeholders_untouched() -> None:
    user = "Rs 10,000 was debited"
    text = "[INSERT YOUR ACCOUNT] [INSERT DATE] [INSERT REFERENCE NUMBER] [INSERT COMPENSATION AMOUNT]"
    assert fill_amount_placeholders(text, user) == text


# --- 3. citation removal leaves a grammatical sentence ------------------------------------

CHUNK = RetrievedChunk(
    id="chunk-1",
    document_id="doc-1",
    parent_chunk_id="parent-1",
    section_ref="Clause 10(1)(f)",
    page_no=1,
    content="[Regulator: RBI | Doc: RB-IOS-2026 | Status: ACTIVE | Effective: 2026-07-01 | "
    "Path: Clause 10] The Complainant has not received any reply within 30 days after the "
    "Regulated Entity received the complaint.",
    circular_no="RB-IOS-2026",
    title="RB-IOS 2026",
    source_url="https://rbidocs.rbi.org.in/x.pdf",
    effective_from=date(2026, 7, 1),
    effective_to=None,
    status="active",
    regulator="RBI",
)


def _verify(draft: str) -> str:
    return verify_citations(
        retrieved=[CHUNK], proposed=[{"chunk_id": "chunk-1"}], draft_body=draft
    ).draft_body


def test_unverified_circular_removal_keeps_sentence_boundary() -> None:
    out = _verify(
        "Compensation becomes payable as per CEPD.PRD.No.S1234/13.01.01/2020-21. "
        "Furthermore, the bank has failed to reply."
    )
    assert out == "Compensation becomes payable. Furthermore, the bank has failed to reply."


def test_unverified_circular_removal_keeps_comma() -> None:
    out = _verify("Under DBR.No.Leg.BC.99/01.02.003/2015-16, the bank must refund me.")
    assert out == "The bank must refund me."


def test_invented_url_removal_is_tidied() -> None:
    out = _verify("Details are available at https://example.com/fake. I request a refund.")
    assert out == "Details are available. I request a refund."


def _verify_form19_only(draft: str) -> str:
    # Form 19 is supported by the gate facts; Form 10C is not and gets removed.
    return verify_citations(
        retrieved=[CHUNK],
        proposed=[{"chunk_id": "chunk-1"}],
        draft_body=draft,
        gate_facts="Claim filed in Form 19.",
    ).draft_body


def test_removed_list_item_leaves_no_dangling_conjunction_or_comma() -> None:
    cases = {
        "rejection of my claim applications (Form 19 and Form 10C) submitted on 1 Jan.":
            "rejection of my claim applications (Form 19) submitted on 1 Jan.",
        "my claims under Form 10C and Form 19 were rejected.":
            "my claims under Form 19 were rejected.",
        "claims (Form 19, Form 10C) rejected.": "claims (Form 19) rejected.",
        "claims (Form 10C, Form 19) rejected.": "claims (Form 19) rejected.",
        "claims (Form 10C or Form 19) rejected.": "claims (Form 19) rejected.",
        "I submitted Form 19 and Form 10C.": "I submitted Form 19.",
        "claims (Form 10C) rejected.": "claims rejected.",
        "claims (Form 10C and Form 13) rejected.": "claims rejected.",
    }
    for draft, expected in cases.items():
        assert _verify_form19_only(draft) == expected, draft


def test_list_gap_repair_keeps_legitimate_text() -> None:
    draft = (
        "As per the terms and conditions (see below) and the bank's reply (or its agent), "
        "my claims (Form 19 and Form 10C) were rejected."
    )
    assert _verify_form19_only(draft) == (
        "As per the terms and conditions (see below) and the bank's reply (or its agent), "
        "my claims (Form 19) were rejected."
    )


def test_dangling_connector_repair() -> None:
    assert repair_dangling_connectors("payable as per Furthermore, it failed.") == (
        "payable. Furthermore, it failed."
    )
    assert repair_dangling_connectors("relief vide .\nNext line") == "relief.\nNext line"
    keep = "as per further instructions and under RB-IOS 2026."
    assert repair_dangling_connectors(keep) == keep


# --- excerpts -----------------------------------------------------------------------------


def test_excerpt_hides_header_and_cuts_at_word() -> None:
    assert citation_excerpt(CHUNK.content).startswith("The Complainant has not")
    long = "[Regulator: RBI | Doc: X | Status: ACTIVE | Effective: 2026 | Path: body] " + "word " * 100
    out = citation_excerpt(long)
    assert len(out) <= 280 and out.endswith("word…")
    assert citation_excerpt(out) == out
    assert _cite(CHUNK)["quote"].startswith("The Complainant")


def test_long_model_quote_is_excerpted_at_word_boundary() -> None:
    long_chunk = replace(CHUNK, content="alpha beta gamma " * 40)
    quote = ("alpha beta gamma " * 30).strip()
    cites = verify_citations(
        retrieved=[long_chunk], proposed=[{"chunk_id": "chunk-1", "quote": quote}], draft_body=""
    ).citations
    shown = _cite_model(cites[0])["quote"]
    assert len(shown) <= 400 and shown.endswith("…")
    assert shown[:-1].split()[-1] in {"alpha", "beta", "gamma"}


# --- 6. off-topic gate sources ------------------------------------------------------------


def test_gate_citations_drop_off_topic_circular() -> None:
    atm = "My ATM cash withdrawal of Rs 10,000 failed but the account was debited."
    property_chunk = replace(CHUNK, id="c-prop", circular_no="DoR.MCS.REC.38/01.01.001/2023-24")
    assert off_topic_source(property_chunk.circular_no, atm)
    assert not off_topic_source(property_chunk.circular_no, "Bank has not returned my property deed")
    assert not off_topic_source("RB-IOS-2026", atm)
    ids = [c["chunk_id"] for c in _gate_citations([property_chunk, CHUNK], atm)]
    assert ids == ["chunk-1"]


def test_gate_citations_keep_sources_for_vague_summary() -> None:
    advance = replace(CHUNK, id="c-adv", circular_no="EPFO-FORM31-ADVANCES")
    for summary in ("", "Claim pending", "no update yet"):
        assert [c["chunk_id"] for c in _gate_citations([advance], summary)] == ["c-adv"]


def test_gate_citations_use_form_facts() -> None:
    advance = replace(CHUNK, id="c-adv", circular_no="EPFO-FORM31-ADVANCES")
    jd = replace(CHUNK, id="c-jd", circular_no="EPFO-FAQ-JOINT-DECLARATION")
    summary = "Claim pending 25 days, no update"
    assert off_topic_source(advance.circular_no, summary)
    assert _gate_citations([advance, jd], summary) == []
    form31 = GateIn(track="EPFO", summary=summary, claim_type="form31")
    assert [c["chunk_id"] for c in _gate_citations([advance, jd], summary, _request_facts(form31))] == [
        "c-adv"
    ]
    father = GateIn(track="EPFO", summary=summary, father_name_mismatch=True)
    assert [c["chunk_id"] for c in _gate_citations([advance, jd], summary, _request_facts(father))] == [
        "c-jd"
    ]


def test_gate_citations_keep_transfer_sources() -> None:
    jd_sop = replace(CHUNK, id="c-sop", circular_no="EPFO-JD-SOP-V3-2024")
    jd_faq = replace(CHUNK, id="c-faq", circular_no="EPFO-FAQ-JOINT-DECLARATION")
    advance = replace(CHUNK, id="c-adv", circular_no="EPFO-FORM31-ADVANCES")
    summary = "Form 13 submitted in March, still pending with no response."
    assert _gate_citations([jd_sop, jd_faq], summary) == []
    for payload in (
        GateIn(track="EPFO", summary=summary, claim_type="transfer"),
        GateIn(track="EPFO", summary=summary, doe_present=False),
    ):
        facts = _request_facts(payload)
        ids = [c["chunk_id"] for c in _gate_citations([jd_sop, jd_faq, advance], summary, facts)]
        assert ids == ["c-sop", "c-faq"]
    assert "exit" not in _request_facts(GateIn(track="EPFO", summary=summary, doe_present=True))
