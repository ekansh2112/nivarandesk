"""Deterministic citation verifier. URLs are never taken from the LLM."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.rag.retrieve import RetrievedChunk

CIRCULAR_PATTERNS = [
    re.compile(r"\bRB-IOS[,\s]*20(21|26)\b", re.IGNORECASE),
    re.compile(r"\bCEPD\.?\s*PRD\.?\s*No\.?\s*S?\d+\S*", re.IGNORECASE),
    re.compile(r"\bDBR\.No\.Leg\.BC\.\d+/\S+", re.IGNORECASE),
    re.compile(r"\bDPSS\.CO\.PD\s*No\.\d+/\S+", re.IGNORECASE),
    re.compile(r"\bDoR\.FIN\.REC\.\d+/\S+", re.IGNORECASE),
    re.compile(r"\bDNBR\s*(?:\(PD\)|\.PD)\s*CC\.No\.\d+/\S+", re.IGNORECASE),
    re.compile(r"\bDOR\.ORG\.REC\.\d+/\S+", re.IGNORECASE),
    re.compile(r"\bG\.S\.R\.\s*609\(E\)", re.IGNORECASE),
    re.compile(r"\bForm[- ]?(?:19|10C|10D|31|13|20|5-IF)\b", re.IGNORECASE),
    re.compile(r"\bClause\s+\d+(?:\([^)]+\))*", re.IGNORECASE),
    re.compile(r"\bPara(?:graph)?\s+\d+[A-Z]?\b", re.IGNORECASE),
    re.compile(r"\bEPF Scheme(?:[,\s]+1952)?\b", re.IGNORECASE),
    re.compile(r"\bCitizen'?s Charter\b", re.IGNORECASE),
    re.compile(r"\bRTI Act(?:[,\s]+2005)?\b", re.IGNORECASE),
    re.compile(r"\bSection\s+6\(1\)\b", re.IGNORECASE),
]

URL_RE = re.compile(r"https?://[^\s)>\"]+", re.IGNORECASE)


@dataclass
class Citation:
    chunk_id: str
    circular_no: str
    clause_ref: str
    quote: str
    source_url: str
    effective_from: str
    title: str
    verified: bool = True
    warning: str | None = None


@dataclass
class VerificationResult:
    citations: list[Citation]
    draft_body: str
    stripped: list[str] = field(default_factory=list)
    valid: bool = True
    warning: str | None = None


def verify_citations(
    *,
    retrieved: list[RetrievedChunk],
    proposed: list[dict],
    draft_body: str,
    case_date_iso: str | None = None,
    gate_facts: str = "",
) -> VerificationResult:
    by_id = {c.id: c for c in retrieved}
    # Everything a mention may be grounded in, each normalised the same way as the mention.
    support = [
        _normalise_ref(text)
        for c in retrieved
        for text in (c.circular_no, c.section_ref or "", c.title, c.content)
        if text
    ]
    if gate_facts:
        support.append(_normalise_ref(gate_facts))

    citations: list[Citation] = []
    stripped: list[str] = []
    seen_ids: set[str] = set()

    for item in proposed:
        cid = str(item.get("chunk_id") or "")
        chunk = by_id.get(cid)
        if chunk is None:
            stripped.append(cid or item.get("circular_no") or "unknown")
            continue
        if cid in seen_ids:
            continue
        seen_ids.add(cid)
        quote = (item.get("quote") or "")[:400]
        # Quote must be a substring of retrieved content (loose whitespace).
        if quote and _normalise(quote) not in _normalise(chunk.content):
            quote = chunk.content[:240]
        citations.append(
            Citation(
                chunk_id=chunk.id,
                circular_no=chunk.circular_no,
                clause_ref=str(item.get("clause_ref") or chunk.section_ref or ""),
                quote=quote,
                source_url=chunk.source_url,  # hydrated from corpus, never LLM
                effective_from=chunk.effective_from.isoformat(),
                title=chunk.title,
                verified=True,
            )
        )

    # Every circular/clause mentioned in the draft must match retrieved chunks.
    mentioned = _extract_mentions(draft_body)
    unverified_mentions: list[str] = []
    for mention in mentioned:
        key = mention.lower()
        if key.startswith("http"):
            allowed_urls = {c.source_url.lower().rstrip("/") for c in retrieved}
            for c in retrieved:
                for u in URL_RE.findall(c.content):
                    allowed_urls.add(u.lower().rstrip(".,);/"))
            if key.rstrip(".,);/") not in allowed_urls:
                unverified_mentions.append(mention)
            continue
        # Bounded match: "Clause 9" is not supported by "Clause 99".
        bounded = re.compile(r"(?<!\w)" + re.escape(_normalise_ref(mention)) + r"(?!\w)")
        if not any(bounded.search(text) for text in support):
            unverified_mentions.append(mention)

    cleaned_draft = draft_body
    if unverified_mentions:
        for m in sorted(unverified_mentions, key=len, reverse=True):
            found = re.escape(m) + r"(?![\w(])"
            if re.match(r"(?:clause|para)", m, re.IGNORECASE):
                cleaned_draft = re.sub(
                    r"(?:\bthe\s+)?(?<!\w)" + found,
                    "the applicable provision",
                    cleaned_draft,
                    flags=re.IGNORECASE,
                )
            else:
                cleaned_draft = re.sub(r"(?<!\w)" + found, "", cleaned_draft)
        stripped.extend(unverified_mentions)

    # Drop LLM-invented URLs; replace with verified ones if a circular is named.
    cleaned_draft = URL_RE.sub(_url_scrubber(retrieved), cleaned_draft)

    warning = None
    valid = not stripped
    if stripped:
        warning = (
            "Some model-proposed citations were not in the retrieved official set and were "
            "removed. Only verified .gov.in / .org.in sources are shown."
        )
        valid = len(citations) > 0 and not unverified_mentions

    # If the model cited nothing, attach top retrieved chunks so the user still has sources.
    if not citations:
        for chunk in retrieved[:5]:
            citations.append(
                Citation(
                    chunk_id=chunk.id,
                    circular_no=chunk.circular_no,
                    clause_ref=chunk.section_ref or "",
                    quote=chunk.content[:240],
                    source_url=chunk.source_url,
                    effective_from=chunk.effective_from.isoformat(),
                    title=chunk.title,
                    verified=True,
                    warning="Attached from retrieval because the model omitted citations.",
                )
            )

    return VerificationResult(
        citations=citations,
        draft_body=cleaned_draft.strip(),
        stripped=list(dict.fromkeys(stripped)),
        valid=valid or (not unverified_mentions and bool(citations)),
        warning=warning,
    )


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


_REF_ITEM = r"\d+[a-z]?(?![a-z])(?:\([^)\s]+\))*"
_REF_LIST_RE = re.compile(
    rf"\b(clause|para|form)s?\s+({_REF_ITEM}(?:\s*(?:,|/|&|\band\b)\s*{_REF_ITEM})+)"
)


def _normalise_ref(text: str) -> str:
    """Spelling-insensitive form of references: "Form-19", "Paragraph 3", "RB-IOS, 2026",
    and lists such as "Clauses 15, 16 and 17" (expanded to one reference per number)."""
    low = _normalise(text).replace("’", "'")
    low = re.sub(r"\bparagraph", "para", low)
    low = re.sub(r"\brb-ios[,\s-]*", "rb-ios ", low)
    low = re.sub(r"\bform[\s-]*(?=\d)", "form ", low)
    low = re.sub(r"(?<=scheme),(?=\s*1952)|(?<=act),(?=\s*2005)", "", low)

    def expand(m: re.Match[str]) -> str:
        return " ".join(f"{m.group(1)} {n}" for n in re.findall(_REF_ITEM, m.group(2)))

    return _REF_LIST_RE.sub(expand, low)


def _extract_mentions(draft: str) -> list[str]:
    found: list[str] = []
    for pattern in CIRCULAR_PATTERNS:
        found.extend(pattern.findall(draft) if pattern.groups == 0 else [
            m.group(0) for m in pattern.finditer(draft)
        ])
    # findall on grouped patterns returns tuples; normalise to strings
    flat: list[str] = []
    for item in found:
        if isinstance(item, tuple):
            flat.append("".join(item))
        else:
            flat.append(item)
    flat.extend(URL_RE.findall(draft))
    return list(dict.fromkeys(flat))


def _url_scrubber(retrieved: list[RetrievedChunk]):
    allowed = {c.source_url.rstrip("/") for c in retrieved}
    for c in retrieved:
        for u in URL_RE.findall(c.content):
            allowed.add(u.rstrip(".,);/"))

    def _sub(match: re.Match[str]) -> str:
        url = match.group(0).rstrip(".,);")
        return match.group(0) if url.rstrip("/") in allowed else ""

    return _sub
