"""Build a retrieval query that is safe for embeddings and Postgres FTS.

Raw PII, `[REDACTED_*]` tokens, and `[INSERT YOUR ...]` placeholders pollute
both Gemini embeddings and `websearch_to_tsquery` — they have no counterpart
in the corpus and crowd out the grievance terms that actually match circulars.
"""

from __future__ import annotations

import re
from typing import Any

from backend.privacy.redactor import redact

_REDACTION_TOKEN_RE = re.compile(
    r"\[(?:REDACTED_[A-Z]+|INSERT YOUR [A-Z /]+)\]",
    re.IGNORECASE,
)
# Labels left behind after numbers / tokens are stripped.
_ID_LABEL_RE = re.compile(
    r"\b(?:UAN|U\.A\.N\.?|Aadhaar|Aadhar|UIDAI|UID|PAN|IFSC|"
    r"A/?C|acct|account(?:\s+no(?:umber)?)?|bank\s+account|"
    r"mobile(?:\s+no(?:umber)?)?|phone|email)\b[:\s#\-]*",
    re.IGNORECASE,
)
_LEFTOVER_DIGITS_RE = re.compile(r"(?<!\d)\d{6,}(?!\d)")
_WS_RE = re.compile(r"\s+")

# Domain expansions — not case-id specific. Delay language should retrieve the
# SLA / 30-day maintainability passages rather than form-filling instructions.
_EXPANSIONS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(pending|unpaid|still|delay|\bsla\b|not settled|no reply|"
            r"not replied|not received|day\s*\d+|\d+\s+days)\b",
            re.IGNORECASE,
        ),
        "settlement timeline 20 days 30 days SLA EPFiGMS maintainable Ombudsman",
    ),
    (
        re.compile(r"\b(has not filed|not filed|how to file|who can apply)\b", re.IGNORECASE),
        "Form instructions who can apply file claim",
    ),
    (
        re.compile(r"\b(ombudsman|cms portal|upi|nbfc|credit-?card|chargeback)\b", re.IGNORECASE),
        "Integrated Ombudsman Scheme RB-IOS Clause",
    ),
    (
        re.compile(r"\b(joint declaration|father(?:'s|s)? name)\b", re.IGNORECASE),
        "Joint Declaration father name mismatch KYC",
    ),
    (
        re.compile(r"\b(date of exit|\bdoe\b|form 13|form13|transfer)\b", re.IGNORECASE),
        "Date of Exit Form 13 transfer previous employment",
    ),
    (
        re.compile(r"\b(housing-?finance|\bhfc\b)\b", re.IGNORECASE),
        "Housing Finance Companies not covered excluded",
    ),
    (
        re.compile(r"\b(form\s*10c|form10c|\beps\b)\b", re.IGNORECASE),
        "Form 10C pension withdrawal EPS Scheme Certificate",
    ),
    (
        re.compile(r"\b(form\s*31|form31|68j|para 68)\b", re.IGNORECASE),
        "Form 31 advance Para 68J illness withdrawal",
    ),
    (
        re.compile(r"\b(kyc|not seeded|not approved)\b", re.IGNORECASE),
        "KYC seeded Aadhaar bank approved",
    ),
    (
        re.compile(r"\b(cpgrams|copy-paste|unsatisfactory|non-speaking)\b", re.IGNORECASE),
        "CPGRAMS RTI EPFiGMS speaking order",
    ),
]


def sanitize_retrieval_text(text: str | None) -> str:
    """Redact PII, then drop redaction placeholders so they never reach FTS/embed."""
    if not text:
        return ""
    cleaned = redact(text, for_llm=True).text
    cleaned = _REDACTION_TOKEN_RE.sub(" ", cleaned)
    cleaned = _ID_LABEL_RE.sub(" ", cleaned)
    cleaned = _LEFTOVER_DIGITS_RE.sub(" ", cleaned)
    cleaned = _WS_RE.sub(" ", cleaned).strip(" -,;:.")
    return cleaned


def expand_retrieval_query(query: str) -> str:
    extras: list[str] = []
    seen: set[str] = set()
    for pattern, extra in _EXPANSIONS:
        if pattern.search(query) and extra not in seen:
            extras.append(extra)
            seen.add(extra)
    if not extras:
        return query
    return _WS_RE.sub(" ", f"{query} {' '.join(extras)}").strip()


def build_retrieval_query(
    *,
    summary: str = "",
    reason_code: str = "",
    rule_ref: str = "",
    rejection_code: str = "",
    claim_type: str = "",
    scheme: str = "",
    entity_type: str = "",
) -> str:
    """Same query the API and live eval send to hybrid retrieval."""
    parts = [
        sanitize_retrieval_text(summary),
        reason_code.strip(),
        rule_ref.strip(),
        (rejection_code or "").strip(),
        str(claim_type or "").strip(),
        str(scheme or "").strip(),
        str(entity_type or "").strip(),
    ]
    query = " ".join(p for p in parts if p)
    query = expand_retrieval_query(query)
    return query[:2000]


def query_from_gate(summary: str, gate: Any, payload: Any | None = None) -> str:
    rejection = ""
    claim_type = ""
    entity_type = ""
    if payload is not None:
        rejection = getattr(payload, "rejection_code", None) or ""
        if isinstance(payload, dict):
            rejection = payload.get("rejection_code") or ""
            claim_type = str(payload.get("claim_type") or "")
            entity_type = str(payload.get("entity_type") or "")
        else:
            claim_type = str(getattr(payload, "claim_type", None) or "")
            entity_type = str(getattr(payload, "entity_type", None) or "")
    return build_retrieval_query(
        summary=summary,
        reason_code=getattr(gate, "reason_code", "") or "",
        rule_ref=getattr(gate, "rule_ref", "") or "",
        rejection_code=str(rejection or ""),
        claim_type=claim_type,
        scheme=getattr(gate, "applicable_scheme", "") or "",
        entity_type=entity_type,
    )
