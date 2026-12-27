from __future__ import annotations

from backend.privacy.redactor import redact, scrub_comment
from backend.rag.query import build_retrieval_query, sanitize_retrieval_text


def test_redacts_labelled_uan_aadhaar_pan() -> None:
    text = "UAN 100012345678 Aadhaar 2345 6789 0123 PAN ABCDE1234F"
    result = redact(text, for_llm=True)
    assert "100012345678" not in result.text
    assert "234567890123" not in result.text.replace(" ", "")
    assert "ABCDE1234F" not in result.text
    assert "[REDACTED_UAN]" in result.text
    assert "[REDACTED_AADHAAR]" in result.text
    assert "[REDACTED_PAN]" in result.text


def test_redacts_phone_email_ifsc_account() -> None:
    text = "Call +91 9876543210 or me@bank.example IFSC HDFC0001234 account 123456789012"
    result = redact(text, for_llm=True)
    assert "9876543210" not in result.text
    assert "me@bank.example" not in result.text
    assert "HDFC0001234" not in result.text
    assert "123456789012" not in result.text


def test_user_facing_placeholders() -> None:
    text = "UAN 100012345678"
    result = redact(text, for_llm=False)
    assert "[INSERT YOUR UAN]" in result.text
    assert "100012345678" not in result.text


def test_scrub_comment_clips_and_redacts() -> None:
    comment = "My UAN is 100012345678 " + ("x" * 600)
    out = scrub_comment(comment, max_len=80)
    assert out is not None
    assert "100012345678" not in out
    assert len(out) <= 80


def test_empty_passthrough() -> None:
    assert redact("").text == ""
    assert redact(None).count == 0


def test_retrieval_query_strips_pii_and_placeholders() -> None:
    raw = (
        "See redactor unit tests — UAN 100012345678, PAN ABCDE1234F, "
        "mobile 9876543210."
    )
    cleaned = sanitize_retrieval_text(raw)
    assert "100012345678" not in cleaned
    assert "ABCDE1234F" not in cleaned
    assert "9876543210" not in cleaned
    assert "[REDACTED" not in cleaned
    assert "[INSERT YOUR" not in cleaned
    query = build_retrieval_query(
        summary=raw,
        reason_code="SLA_BREACH_EPFIGMS",
        rule_ref="EPFO FAQ Q.21, Q.128",
        claim_type="form19",
    )
    assert "100012345678" not in query
    assert "[REDACTED" not in query
    assert "SLA_BREACH_EPFIGMS" in query
    assert "form19" in query
    assert "Q.128" in query
