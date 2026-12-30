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
        # Kept whole (it must be a substring of the chunk); display excerpts it at a word boundary.
        quote = item.get("quote") or ""
        # Quote must be a substring of retrieved content (loose whitespace).
        if quote and _normalise(quote) not in _normalise(chunk.content):
            quote = citation_excerpt(chunk.content, 240)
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
                cleaned_draft = re.sub(r"(?<!\w)" + found, _GAP, cleaned_draft)
        cleaned_draft = close_list_gaps(cleaned_draft)
        stripped.extend(unverified_mentions)

    # Drop LLM-invented URLs; replace with verified ones if a circular is named.
    cleaned_draft = URL_RE.sub(_url_scrubber(retrieved), cleaned_draft)
    if cleaned_draft != draft_body:
        cleaned_draft = tidy_removed_gaps(cleaned_draft)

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
                    quote=citation_excerpt(chunk.content, 240),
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


_CHUNK_HEADER_RE = re.compile(r"^\s*\[Regulator:[^\]\n]*\]\s*")


def citation_excerpt(text: str, limit: int = 280) -> str:
    """User-facing excerpt: drop the internal "[Regulator: ... | Path: ...]" chunk header and
    cut at a word boundary with "…" when longer than ``limit`` (result is at most ``limit``)."""
    text = _CHUNK_HEADER_RE.sub("", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    if space > limit // 2:
        cut = cut[:space]
    return cut.rstrip(" ,;:") + "…"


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
    flat = [_trim_mention(m) for m in flat]
    flat.extend(URL_RE.findall(draft))
    return list(dict.fromkeys(m for m in flat if m))


def _trim_mention(mention: str) -> str:
    """Drop sentence punctuation captured by greedy patterns ("2020-21." / "2020-21,") so it
    stays in the letter when an unverified mention is removed."""
    while mention and mention[-1] in ".,;:)":
        if mention[-1] == ")" and mention.count("(") >= mention.count(")"):
            break
        mention = mention[:-1]
    return mention


# Connectors left with nothing to refer to once a reference is gone:
# "payable as per . Furthermore", "as per Furthermore, ...", "under , the bank".
_CONNECTOR = (
    r"(?:as\s+per|under|vide|pursuant\s+to|in\s+terms\s+of|in\s+accordance\s+with|"
    r"according\s+to|with\s+reference\s+to)(?:\s+the)?"
)
_REMOVAL_CONNECTOR = rf"(?:{_CONNECTOR}|at|via)"
_NEW_SENTENCE = (
    r"(?=(?-i:Furthermore|Further|However|Moreover|Therefore|Hence|Accordingly|Additionally|"
    r"Also|Thus|I)\b)"
)


def _connector_res(connector: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    return (
        re.compile(rf"[ \t]+\b{connector}[ \t]+{_NEW_SENTENCE}", re.IGNORECASE),
        re.compile(rf"[ \t]*\b{connector}[ \t]*(?=[.,;:!?)])", re.IGNORECASE),
    )


_DANGLING_RES = _connector_res(_CONNECTOR)
_REMOVAL_DANGLING_RES = _connector_res(_REMOVAL_CONNECTOR)


def repair_dangling_connectors(text: str, _res=_DANGLING_RES) -> str:
    """Drop "as per / under / vide / pursuant to" that is directly followed by punctuation or by
    a new sentence, so the sentence stays grammatical. Newlines are preserved."""
    before_sentence, before_punct = _res
    text = before_sentence.sub(". ", text or "")
    text = before_punct.sub("", text)
    # A sentence that now opens with a comma ("Under , the bank ...").
    text = re.sub(
        r"(^|[.!?][ \t]+)[,;:][ \t]*([a-z])",
        lambda m: m.group(1) + m.group(2).upper(),
        text,
        flags=re.MULTILINE,
    )
    text = re.sub(r"(?<!\.)\.[ \t]*\.(?!\.)", ".", text)
    return re.sub(r",[ \t]*(?=[.;:])", "", text)


# Marks where an unverified reference was removed, so list repairs act only at that spot and
# never on the user's own text ("terms and conditions", "(or its agent)").
_GAP = "\x00"
_CONJ = r"(?<!\w)(?:and|or|&)(?!\w)"
_GAP_LAST_ITEM_RE = re.compile(
    rf"(?:[ \t]*,)?(?:[ \t]*{_CONJ})?[ \t]*{_GAP}(?=[ \t]*(?:[).,;:!?\n]|$))", re.IGNORECASE
)
_GAP_FIRST_IN_BRACKET_RE = re.compile(rf"\([ \t]*{_GAP}[ \t]*(?:,|{_CONJ})[ \t]*", re.IGNORECASE)
_GAP_AFTER_CONNECTOR_RE = re.compile(
    rf"(\b{_REMOVAL_CONNECTOR})[ \t]*{_GAP}[ \t]*{_CONJ}[ \t]*", re.IGNORECASE
)
_EMPTY_BRACKETS_RE = re.compile(rf"[ \t]*\([ \t{_GAP}]*\)")


def close_list_gaps(text: str) -> str:
    """Repair a list a removed reference was part of, then drop the gap markers:
    "(Form 19 and <gap>)" -> "(Form 19)", "(Form 19, <gap>)" -> "(Form 19)",
    "(<gap>, Form 19)" -> "(Form 19)", "under <gap> and Form 19" -> "under Form 19",
    "claims (<gap>) rejected" -> "claims rejected"."""
    text = _GAP_FIRST_IN_BRACKET_RE.sub("(", text)
    text = _GAP_AFTER_CONNECTOR_RE.sub(r"\1 ", text)
    text = _GAP_LAST_ITEM_RE.sub("", text)
    text = _EMPTY_BRACKETS_RE.sub("", text)
    return text.replace(_GAP, "")


def tidy_removed_gaps(text: str) -> str:
    """Tidy the gap a removed reference or URL leaves: doubled spaces, a space before
    punctuation, and dangling connectors."""
    text = re.sub(r"[ \t]{2,}", " ", text or "")
    text = re.sub(r"[ \t]+(?=[.,;:!?)])", "", text)
    return repair_dangling_connectors(text, _REMOVAL_DANGLING_RES)


def _url_scrubber(retrieved: list[RetrievedChunk]):
    allowed = {c.source_url.rstrip("/") for c in retrieved}
    for c in retrieved:
        for u in URL_RE.findall(c.content):
            allowed.add(u.rstrip(".,);/"))

    def _sub(match: re.Match[str]) -> str:
        url = match.group(0).rstrip(".,);")
        return match.group(0) if url.rstrip("/") in allowed else ""

    return _sub
