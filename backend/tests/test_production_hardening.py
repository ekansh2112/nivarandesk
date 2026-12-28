"""Offline regression tests for Phase 1–2 production hardening."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from backend.drafting.pack import build_deterministic_pack, generate_pack
from backend.gates.engine import evaluate_gate
from backend.gates.types import GateRequest
from backend.rag.query import build_retrieval_query, expand_retrieval_query, sanitize_retrieval_text


def test_insurance_trap_is_out_of_scope() -> None:
    res = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2026, 10, 20),
            bank_reply_received=True,
            bank_reply_date=date(2026, 11, 15),
            summary="Star Health rejected my health insurance claim for pre-existing disease.",
            today=date(2026, 12, 28),
        )
    )
    assert res.status == "out_of_scope"
    assert res.reason_code == "OUT_OF_SCOPE_INSURANCE"
    assert "bimabharosa.irdai.gov.in" in res.portal_url
    pack = asyncio.run(
        generate_pack(gemini=None, gate=res, chunks=[], redacted_summary="Star Health claim rejected")
    )
    assert "OUT OF SCOPE" in pack.draft_body
    assert "Reserve Bank Ombudsman" not in pack.draft_body
    assert pack.rti_draft is None


def test_police_cyber_crime_lien_is_out_of_scope() -> None:
    res = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2026, 10, 25),
            bank_reply_received=True,
            bank_reply_date=date(2026, 11, 20),
            summary=(
                "I sold USDT on a crypto P2P platform. My bank account was frozen because of a "
                "lien marked by the Cyber Crime Police in another state. Can RBI Ombudsman unfreeze it?"
            ),
            today=date(2026, 12, 28),
        )
    )
    assert res.status == "out_of_scope"
    assert res.reason_code == "OUT_OF_SCOPE_POLICE_LIEN"
    assert "cybercrime.gov.in" in res.portal_url
    pack = asyncio.run(
        generate_pack(gemini=None, gate=res, chunks=[], redacted_summary="Cyber Crime Police lien")
    )
    assert "DO NOT FILE AN RBI OMBUDSMAN COMPLAINT" in pack.draft_body
    assert "NCRP" in pack.draft_body
    assert pack.rti_draft is None


def test_bank_fraud_with_cyber_crime_report_not_false_positive() -> None:
    res = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2026, 11, 18),
            bank_reply_received=True,
            bank_reply_date=date(2026, 12, 23),
            summary=(
                "An unauthorised UPI/IMPS debit of Rs 48,000 happened from my account. "
                "I reported it to my bank within 2 hours and also filed a cyber crime complaint."
            ),
            today=date(2026, 12, 28),
        )
    )
    assert res.status == "eligible"
    assert res.reason_code == "ELIGIBLE_FOR_OMBUDSMAN"


@pytest.mark.parametrize(
    ("summary", "expected_code"),
    [
        ("My Zerodha demat account share transfer is stuck.", "OUT_OF_SCOPE_SEBI"),
        ("My ITR refund from Income Tax CPC Bengaluru is pending.", "OUT_OF_SCOPE_TAX"),
        ("Flipkart sent a defective product and refused warranty claim.", "OUT_OF_SCOPE_CONSUMER"),
    ],
)
def test_other_out_of_scope_domains(summary: str, expected_code: str) -> None:
    res = evaluate_gate(GateRequest(track="RBI", summary=summary, today=date(2026, 12, 28)))
    assert res.status == "out_of_scope"
    assert res.reason_code == expected_code


def test_rbi_ombudsman_appeal_clause_17_and_14_8() -> None:
    res_14_8 = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2026, 8, 10),
            bank_reply_received=True,
            bank_reply_date=date(2026, 8, 30),
            already_at_ombudsman=True,
            summary="The RBI Ombudsman closed my complaint under Clause 14(8)(d). How do I appeal within 30 days?",
            today=date(2026, 12, 28),
        )
    )
    assert res_14_8.status == "eligible"
    assert res_14_8.reason_code == "OMBUDSMAN_APPEAL_CLAUSE_14_8"
    assert res_14_8.recommended_channel == "RBI_APPELLATE_AUTHORITY"
    assert "Clause 17(3)" in res_14_8.reason

    res_award = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            already_at_ombudsman=True,
            summary="The RBI Ombudsman passed an Award under Clause 15 and I want to appeal to the Appellate Authority.",
            today=date(2026, 12, 28),
        )
    )
    assert res_award.status == "eligible"
    assert res_award.reason_code == "ELIGIBLE_FOR_APPELLATE_AUTHORITY"
    assert res_award.recommended_channel == "RBI_APPELLATE_AUTHORITY"


def test_epfo_closed_startup_routes_to_field_office() -> None:
    res = evaluate_gate(
        GateRequest(
            track="EPFO",
            claim_type="transfer",
            claim_status="rejected",
            claim_filed_date=date(2026, 11, 5),
            kyc_seeded=True,
            doe_present=False,
            summary=(
                "My previous employer was a startup that shut down last year. "
                "The Date of Exit is not updated and nobody is left to approve my Joint Declaration."
            ),
            today=date(2026, 12, 28),
        )
    )
    assert res.status == "eligible"
    assert res.reason_code == "CLOSED_ESTABLISHMENT_FIELD_OFFICE"
    assert res.recommended_channel == "EPFO_FIELD_OFFICE_CLOSED_EST"
    assert "through your employer" not in res.next_action.lower()


def test_rti_draft_strictly_epfo_only() -> None:
    rbi_gate = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2026, 10, 1),
            bank_reply_received=False,
            summary="Unauthorised UPI debit of Rs 15,000.",
            today=date(2026, 12, 28),
        )
    )
    rbi_pack = build_deterministic_pack(gate=rbi_gate, chunks=[], redacted_summary="Unauthorised debit")
    assert rbi_pack.rti_draft is None

    epfo_gate = evaluate_gate(
        GateRequest(
            track="EPFO",
            claim_type="form19",
            claim_status="pending",
            claim_filed_date=date(2026, 11, 1),
            summary="PF withdrawal pending over 40 days.",
            today=date(2026, 12, 28),
        )
    )
    epfo_pack = build_deterministic_pack(gate=epfo_gate, chunks=[], redacted_summary="PF pending")
    assert epfo_pack.rti_draft is not None
    assert "Central Public Information Officer" in epfo_pack.rti_draft


def test_query_cleaner_preserves_domain_terms() -> None:
    cleaned = sanitize_retrieval_text(
        "My Aadhaar and bank account KYC are verified, and my phone is linked."
    )
    low = cleaned.lower()
    assert "aadhaar" in low
    assert "account" in low
    assert "phone" in low


def test_upi_transfer_does_not_trigger_epfo_expansion() -> None:
    q = build_retrieval_query(
        summary="Failed UPI transfer of Rs 4500 debited from my bank account.",
        scheme="RB-IOS-2026",
        entity_type="bank",
        track="RBI",
    )
    assert "Form 13" not in q
    assert "previous employment" not in q
    assert "DPSS.CO.PD" in q

    # And even without track, expand_retrieval_query guards UPI transfer:
    q2 = expand_retrieval_query("Failed UPI transfer of Rs 5000")
    assert "Form 13" not in q2
