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
# Only strip explicit dangling ID prefixes (e.g. "UAN:", "A/C no:", "PAN:") — NEVER strip
# substantive domain words like "Aadhaar", "account", "bank account", or "phone".
_ID_LABEL_RE = re.compile(
    r"\b(?:UAN|U\.A\.N\.?|UIDAI|UID|PAN|A/?C\s*(?:no\.?|number)?|acct\s*(?:no\.?|number)?)"
    r"\s*[:#\-]\s*",
    re.IGNORECASE,
)
_LEFTOVER_DIGITS_RE = re.compile(r"(?<!\d)\d{6,}(?!\d)")
_WS_RE = re.compile(r"\s+")

# Domain-scoped expansions: (domain | None, pattern, extra)
# domain="EPFO" only fires for EPFO queries; domain="RBI" only fires for RBI queries.
_EXPANSIONS: list[tuple[str | None, re.Pattern[str], str]] = [
    (
        None,
        re.compile(
            r"\b(pending|unpaid|still|delay|\bsla\b|not settled|no reply|"
            r"not replied|not received|day\s*\d+|\d+\s+days)\b",
            re.IGNORECASE,
        ),
        "settlement timeline 20 days 30 days SLA EPFiGMS maintainable Ombudsman",
    ),
    (
        "EPFO",
        re.compile(r"\b(has not filed|not filed|how to file|who can apply)\b", re.IGNORECASE),
        "Form instructions who can apply file claim",
    ),
    (
        "RBI",
        re.compile(r"\b(ombudsman|cms portal|upi|nbfc|credit-?card|chargeback)\b", re.IGNORECASE),
        "Integrated Ombudsman Scheme RB-IOS Clause",
    ),
    (
        "RBI",
        re.compile(
            r"\b(unauthori[sz]ed|fraud|fraudulent|scam|debit\w*\s+without|not\s+done\s+by\s+me|dispute)\b",
            re.IGNORECASE,
        ),
        "DBR.No.Leg.BC.78 zero liability 3 working days shadow reversal T+10 burden of proof",
    ),
    (
        "RBI",
        re.compile(
            r"\b(failed\s*(?:upi|imps|atm|card|transaction|payment)|debited.*not\s*credited|"
            r"auto-?reversal|tat|"
            # Negated delivery/credit of cash or funds, allowing auxiliary words in between
            # ("cash not dispensed", "no cash was dispensed", "cash never dispensed").
            r"(?:cash|amount|money|funds?)\s+(?:was\s+|were\s+|is\s+|has\s+|had\s+)?"
            r"(?:not|never)\s+(?:been\s+)?(?:dispensed|credited|received|delivered)|"
            r"(?:no|without)\s+(?:cash|amount|money|funds?)\s+(?:was\s+|were\s+)?"
            r"(?:dispensed|credited|received|delivered)|"
            r"(?:did\s*n[o']t|didn\s*not|didnt)\s+(?:dispense|credit|receive)\s+(?:any\s+)?"
            r"(?:cash|amount|money|funds?))\b",
            re.IGNORECASE,
        ),
        "DPSS.CO.PD 629 TAT auto-reversal T+1 T+5 100 per day compensation",
    ),
    (
        "RBI",
        re.compile(
            r"\b(cibil|credit\s*(?:score|report|information|bureau)|\bcic\b|settled|overdue|written-?off|\bnoc\b)\b",
            re.IGNORECASE,
        ),
        "DoR.FIN.REC.48 CICRA 30 calendar days 21 days 9 days 100 per day compensation rectification",
    ),
    (
        "RBI",
        re.compile(
            r"\b(foreclos\w*|pre-?payment\s*(?:penalty|charge)|floating-?rate)\b",
            re.IGNORECASE,
        ),
        "DNBR floating rate term loan foreclosure charges pre-payment penalty individual borrower",
    ),
    (
        "RBI",
        re.compile(
            r"\b(recovery\s*agent|harass\w*|calling\s*(?:relatives|neighbours|friends|after)|"
            r"after\s*7\s*pm|after\s*8\s*pm|intimidat\w*|threaten\w*)\b",
            re.IGNORECASE,
        ),
        "DOR.ORG.REC.65 recovery agents 8:00 a.m. 7:00 p.m. harassment relatives privacy",
    ),
    (
        "RBI",
        re.compile(
            r"\b(appeal|appellate\s*authority|clause\s*17|clause\s*16|clause\s*15|"
            r"14\(8\)|award|closed\s*my\s*complaint)\b",
            re.IGNORECASE,
        ),
        "RB-IOS 2026 Clause 15 Award Clause 16 Rejection Clause 17 Appellate Authority 30 days",
    ),
    (
        "RBI",
        re.compile(r"\b(housing-?finance|\bhfc\b)\b", re.IGNORECASE),
        "Housing Finance Companies not covered excluded",
    ),
    (
        "EPFO",
        re.compile(r"\b(joint declaration|father(?:'s|s)? name|closed|shut\s*down|overlapping)\b", re.IGNORECASE),
        "Joint Declaration SOP v3 father name mismatch overlapping service closed establishment RPFC KYC",
    ),
    (
        "EPFO",
        re.compile(r"\b(date of exit|\bdoe\b|form 13|form13|transfer)\b", re.IGNORECASE),
        "Date of Exit Form 13 transfer previous employment Joint Declaration",
    ),
    (
        "EPFO",
        re.compile(r"\b(form\s*10c|form10c|\beps\b|15,?000|annexure\s*k|pension)\b", re.IGNORECASE),
        "EPS 1995 15000 wage ceiling G.S.R. 609 erroneous EPS contribution diversion EPF Form 10C Annexure K",
    ),
    (
        "EPFO",
        re.compile(r"\b(form\s*31|form31|68j|para 68)\b", re.IGNORECASE),
        "Form 31 advance Para 68J illness withdrawal",
    ),
    (
        "EPFO",
        re.compile(r"\b(kyc|not seeded|not approved|bank\s*(?:details?\s*)?mismatch|name\s*mismatch)\b", re.IGNORECASE),
        "KYC seeded Aadhaar bank details mismatch name mismatch Form 19 speaking order",
    ),
    (
        "EPFO",
        re.compile(r"\b(cpgrams|copy-paste|unsatisfactory|non-speaking|generic\s*reply)\b", re.IGNORECASE),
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


def _infer_domain(query: str, domain: str | None = None) -> str | None:
    if domain:
        d = domain.strip().upper()
        if d in ("EPFO", "RBI"):
            return d
    if re.search(r"\b(epfo|epf|uan|epfigms|form\s*(?:19|13|31|10c)|eps-?95|cpgrams)\b", query, re.IGNORECASE):
        return "EPFO"
    if re.search(r"\b(rb-?ios|rbi|ombudsman|nbfc|cibil|upi|imps|credit\s*card|cms\s*portal)\b", query, re.IGNORECASE):
        return "RBI"
    return None


def expand_retrieval_query(query: str, *, domain: str | None = None) -> str:
    active_domain = _infer_domain(query, domain)
    extras: list[str] = []
    seen: set[str] = set()
    for exp_domain, pattern, extra in _EXPANSIONS:
        if exp_domain is not None and active_domain is not None and exp_domain != active_domain:
            continue
        # Never fire EPFO "transfer" expansion on RBI/UPI/IMPS text even when domain is unset.
        if exp_domain == "EPFO" and active_domain is None and re.search(r"\b(upi|imps|neft|rtgs|bank\s+transfer)\b", query, re.IGNORECASE):
            continue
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
    track: str | None = None,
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
    inferred_track = track
    if not inferred_track:
        if scheme.upper().startswith("EPFO"):
            inferred_track = "EPFO"
        elif scheme.upper().startswith("RB-IOS") or entity_type:
            inferred_track = "RBI"
    query = expand_retrieval_query(query, domain=inferred_track)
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
        track=getattr(gate, "track", None),
    )
