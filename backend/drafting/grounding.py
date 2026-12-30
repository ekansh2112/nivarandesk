"""Generic grounding checks for drafted letters (no scenario-specific rules).

1. Enclosure claims: first-person statements that documents are enclosed, attached or
   submitted are not allowed outside an "Enclosures (attach if available)" placeholder section.
2. Charged terms: a small generic list of accusatory characterisations may appear only if the
   user (summary or follow-up) used the same term family.
3. Language: lowercase Latin-script tokens that are not English, not present in the corpus,
   gate or user text, and not acronyms/identifiers are treated as foreign or garbled tokens.
4. Authority / scheme names: "<Name> Ombudsman" and "<Name> Scheme/Act/Rules/Directions"
   phrases must be supported by the retrieved sources, the gate, or corpus titles.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path

_WORDLIST = Path(__file__).with_name("english_words.txt.gz")


@lru_cache(maxsize=1)
def corpus_vocabulary() -> frozenset[str]:
    """Lowercase words appearing in the seed corpus (domain vocabulary such as scheme names)."""
    try:
        from ingest.seed_data import all_seed_documents

        blob = " ".join(json.dumps(d, ensure_ascii=False) for d in all_seed_documents())
    except Exception:
        return frozenset()
    return frozenset(_WORD_RE.findall(blob.lower()))


@lru_cache(maxsize=1)
def corpus_titles() -> list[str]:
    try:
        from ingest.seed_data import all_seed_documents

        return [
            f"{d.get('title', '')} {d.get('circular_no', '')} "
            + " ".join(str(s.get('section_ref') or '') for s in d.get('sections', []))
            for d in all_seed_documents()
        ]
    except Exception:
        return []


@lru_cache(maxsize=1)
def english_words() -> frozenset[str]:
    try:
        with gzip.open(_WORDLIST, "rt", encoding="utf-8") as fh:
            return frozenset(w.strip() for w in fh if w.strip())
    except OSError:
        return frozenset()


# --- 1. enclosure claims ---------------------------------------------------------------

_ENCLOSURE_HEADER_RE = re.compile(
    r"^\s*(?:list\s+of\s+)?enclosures?\b[^\n]*$", re.IGNORECASE | re.MULTILINE
)
_ENCLOSURE_CLAIM_RE = re.compile(
    r"\b(?:i|we)\s+(?:have\s+|had\s+|am\s+|are\s+|hereby\s+|also\s+)*"
    r"(?:enclos(?:e|ed|ing)|attach(?:ed|ing)?)\b"
    r"|\b(?:i|we)\s+(?:have\s+|had\s+|hereby\s+|also\s+)*submit(?:ted)?\s+(?:the\s+|all\s+|my\s+)?"
    r"(?:supporting\s+|relevant\s+|necessary\s+)?(?:documents?|copies|proofs?|receipts?)\b"
    # Without a first person, only letter formulas count. Passive wording ("a copy is attached")
    # often reports the user's facts, so it is left alone: a missed claim beats a deleted fact.
    r"|\b(?:enclosed|attached)\s+(?:herewith|here\s+with)\b"
    r"|\bherewith\s+(?:enclosed|attached)\b"
    r"|\b(?:please|kindly)\s+find\b(?=(?:(?<=\bRs)\.|[^.!?\n]){0,120}?\b(?:enclosed|attached)\b)",
    re.IGNORECASE,
)


def strip_enclosure_section(text: str) -> str:
    """Remove an 'Enclosures (attach if available)' section (header + following lines until blank line)."""
    lines = text.splitlines()
    out: list[str] = []
    skipping = False
    for line in lines:
        if _ENCLOSURE_HEADER_RE.match(line):
            skipping = True
            continue
        if skipping:
            if not line.strip():
                skipping = False
            continue
        out.append(line)
    return "\n".join(out)


# "The reply stated that a copy is attached" reports someone else's claim, not the writer's.
_REPORTED_CUE_RE = re.compile(
    r"(?<!\bas )(?<!\bi )(?<!\bwe )\b(?:claim(?:s|ed)|said|says|stated|states|replied|mentions|"
    r"mentioned|wrote)\b",
    re.IGNORECASE,
)
_FIRST_PERSON_RE = re.compile(r"(?:i|we)\b", re.IGNORECASE)


def _writer_claim(text: str, pattern: re.Pattern[str]) -> bool:
    for m in pattern.finditer(text):
        if _FIRST_PERSON_RE.match(m.group(0)):
            return True
        start = max(text.rfind(mark, 0, m.start()) for mark in (". ", "! ", "? ", "\n")) + 1
        if not _REPORTED_CUE_RE.search(text[start : m.end()]):
            return True
    return False


def enclosure_claim_issues(draft_body: str) -> list[str]:
    body = strip_enclosure_section(draft_body)
    if _writer_claim(body, _ENCLOSURE_CLAIM_RE):
        return [
            "Do not claim that any document is enclosed, attached, or submitted. Remove such "
            "statements and, if supporting documents are relevant, add a final section headed "
            "'Enclosures (attach if available):' followed by placeholder items in square brackets."
        ]
    return []


# --- 2. charged terms ------------------------------------------------------------------

# Generic families of accusatory characterisations (stems matched as word prefixes).
CHARGED_TERM_FAMILIES: dict[str, tuple[str, ...]] = {
    "harassment": ("harass", "haraas"),
    "fraud": ("fraud",),
    "negligence": ("negligen",),
    "cheating": ("cheat",),
    "threat": ("threat",),
    "intimidat": ("intimidate", "intimidating", "intimidated", "intimidation", "intimidatory"),
    "coercion": ("coerci", "coercive"),
    "forgery": ("forger", "forged"),
    "abuse": ("abus",),
}


def _family_present(text: str, stems: tuple[str, ...]) -> bool:
    low = text.lower()
    return any(re.search(r"\b" + re.escape(s), low) for s in stems)


def charged_term_issues(letter: str, user_text: str) -> list[str]:
    bad = [
        name
        for name, stems in CHARGED_TERM_FAMILIES.items()
        if _family_present(letter, stems) and not _family_present(user_text, stems)
    ]
    if not bad:
        return []
    return [
        "Remove charged characterisations of the institution's conduct ("
        + ", ".join(bad)
        + ") that the user did not use; describe the facts neutrally as the user stated them."
    ]


# --- 3. language -----------------------------------------------------------------------

_LATIN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z'\-]*")
_FOREIGN_SCRIPT_RE = re.compile(
    r"[\u0370-\u03ff\u0400-\u04ff\u0590-\u05ff\u0600-\u06ff\u0e00-\u0e7f"
    r"\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]"
)
_WORD_RE = re.compile(r"[a-z]+")


def _known_vocab(*texts: str) -> set[str]:
    vocab: set[str] = set()
    for t in texts:
        vocab.update(_WORD_RE.findall((t or "").lower()))
    return vocab


def _strip_affixes_known(word: str, words: frozenset[str]) -> bool:
    """True if an English inflection/derivation of a known word (generic morphology)."""
    cands: set[str] = set()
    for suf, repl in (
        ("s", ""), ("es", ""), ("d", ""), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"),
        ("ly", ""), ("ily", "y"), ("ies", "y"), ("ied", "y"), ("ness", ""), ("ment", ""),
        ("able", ""), ("able", "e"), ("ible", ""), ("ation", ""), ("ation", "e"), ("ion", ""), ("ency", "ent"), ("ancy", "ant"),
        ("er", ""), ("or", ""), ("al", ""), ("ity", ""), ("ive", ""), ("ize", ""), ("ise", ""),
    ):
        if word.endswith(suf) and len(word) - len(suf) >= 3:
            stem = word[: -len(suf)] + repl
            cands.add(stem)
            if len(stem) > 3 and stem[-1] == stem[-2]:
                cands.add(stem[:-1])  # committed -> commit
    for pre in ("un", "non", "re", "in", "im", "dis", "mis", "pre"):
        if word.startswith(pre) and len(word) - len(pre) >= 3:
            rest = word[len(pre):]
            cands.add(rest)
            if _strip_affixes_known_simple(rest, words):
                return True
    return any(c in words for c in cands)


def _strip_affixes_known_simple(word: str, words: frozenset[str]) -> bool:
    if word in words:
        return True
    for suf, repl in (("s", ""), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"), ("d", "")):
        if word.endswith(suf) and len(word) - len(suf) >= 3 and word[: -len(suf)] + repl in words:
            return True
    return False


def _is_compound(word: str, words: frozenset[str]) -> bool:
    """Two English words of 3+ letters run together (tradeline, chargeback, payslip).

    The wordlist holds many obscure short words, so a split with a 3-letter half also needs one
    half to be a word the corpus uses; otherwise garbled foreign tokens would pass.
    """
    domain = corpus_vocabulary()
    return any(
        word[:i] in words
        and _strip_affixes_known_simple(word[i:], words)
        and (min(i, len(word) - i) >= 4 or word[:i] in domain or word[i:] in domain)
        for i in range(3, len(word) - 2)
    )


_URL_OR_EMAIL_RE = re.compile(r"(?:https?://|www\.)\S+|\b[\w.-]+\.(?:gov|org|com|in|co)(?:\.in)?\b\S*|\S+@\S+", re.I)


def language_issues(letter: str, allowed_texts: list[str]) -> list[str]:
    issues: list[str] = []
    if _FOREIGN_SCRIPT_RE.search(letter):
        issues.append(
            "The letter contains characters from a non-English, non-Hindi script; write the "
            "letter in formal English."
        )
    words = english_words()
    if not words:
        return issues
    allowed = _known_vocab(*allowed_texts) | corpus_vocabulary()
    letter = _URL_OR_EMAIL_RE.sub(" ", letter)
    bad: list[str] = []
    for tok in _LATIN_TOKEN_RE.findall(letter):
        if not tok.islower() or len(tok) < 4:
            continue  # capitalised names, acronyms and short tokens are not checked
        parts = [p for p in re.split(r"['\-]", tok) if p]
        for part in parts:
            if len(part) < 4 or part in words or part in allowed:
                continue
            if _strip_affixes_known(part, words) or _is_compound(part, words):
                continue
            if part.endswith("s") and part[:-1] in words:
                continue
            bad.append(part)
    if bad:
        uniq = sorted(set(bad))
        issues.append(
            "Replace non-English or garbled words with formal English: " + ", ".join(uniq[:8]) + "."
        )
    return issues


# --- 4. authority / scheme names -------------------------------------------------------

_NAME_WORD = r"[A-Z][A-Za-z\-]*"
_OMBUDSMAN_RE = re.compile(rf"((?:{_NAME_WORD}\s+){{1,4}})Ombudsman\b")
_SCHEME_RE = re.compile(
    rf"((?:{_NAME_WORD}\s+){{1,6}})(Scheme|Act|Rules|Directions|Code)\b"
)
_GENERIC_MODIFIERS = frozenset(
    "the a an hon'ble honourable honorable respected learned reserve bank of india rbi banking "
    "insurance pension epfo internal chief principal office office's deputy scheme ombudsman "
    "integrated under before to and for via through at by from in with my our your this that "
    "concerned jurisdictional competent appellate authority centralised centralized national "
    "employees provident fund organisation organization employees' dear sir madam subject "
    "integrated india indian government goi ministry department state district life general health "
    "non-banking financial company companies nbfc nbfcs payments payment system systems "
    "credit information digital lending microfinance housing finance cooperative co-operative "
    "regional provident funds act rules directions code master circular notification".split()
)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _unsupported_modifiers(prefix: str, support: str) -> list[str]:
    bad = []
    for w in re.split(r"[\s\-]+", prefix):
        lw = w.lower().strip("-'")
        if not lw or lw in _GENERIC_MODIFIERS:
            continue
        if lw in support:
            continue
        bad.append(w)
    return bad


def authority_name_issues(letter: str, support_texts: list[str]) -> list[str]:
    support = " " + _norm(" ".join(support_texts)) + " "
    bad: list[str] = []
    for m in _OMBUDSMAN_RE.finditer(letter):
        bad.extend(_unsupported_modifiers(m.group(1), support))
    for m in _SCHEME_RE.finditer(letter):
        prefix = m.group(1)
        mods = _unsupported_modifiers(prefix, support)
        if not mods:
            continue
        phrase = _norm(prefix + " " + m.group(2))
        if phrase and phrase in support:
            continue
        bad.extend(mods)
    if not bad:
        return []
    return [
        "Name an authority, scheme, Act, or rules only as they appear in the retrieved sources "
        "or gate facts; remove or correct unsupported names: " + ", ".join(sorted(set(bad))[:6]) + "."
    ]


def grounding_issues(
    *,
    draft_body: str,
    diagnosis: str,
    user_text: str,
    support_texts: list[str],
) -> list[str]:
    issues: list[str] = []
    issues.extend(enclosure_claim_issues_extended(draft_body))
    issues.extend(invented_date_issues(draft_body, user_text, support_texts))
    issues.extend(charged_term_issues(f"{diagnosis}\n{draft_body}", user_text))
    issues.extend(language_issues(draft_body, [user_text, *support_texts]))
    issues.extend(authority_name_issues(draft_body, support_texts))
    issues.extend(quoted_title_issues(draft_body, support_texts))
    issues.extend(guarantee_issues(f"{diagnosis}\n{draft_body}", user_text))
    issues.extend(inverted_liability_issues(f"{diagnosis}\n{draft_body}", user_text))
    issues.extend(mislabelled_transaction_issues(f"{diagnosis}\n{draft_body}", user_text))
    issues.extend(scheme_for_title_issues(draft_body, support_texts))
    issues.extend(off_topic_citation_issues(f"{diagnosis}\n{draft_body}", user_text))
    issues.extend(misnamed_scheme_issues(f"{diagnosis}\n{draft_body}"))
    issues.extend(scheme_appositive_issues(f"{diagnosis}\n{draft_body}", support_texts))
    return issues


# --- 5. invented circular references and injected links ---------------------------------

_CIRCULAR_REF_RE = re.compile(
    r"\bRBI/\d{4}(?:-\d{2,4})?/\d+\b"
    r"|\b[A-Z]{2,5}(?:\.[A-Z]{1,6}){1,4}\.?\s*(?:No\.?\s*)?\d+/[\d.]+/\d{4}-\d{2,4}\b"
)
_LINK_RE = re.compile(r"(?:https?://|www\.)[^\s)\]>,]+", re.IGNORECASE)


def unsupported_reference_issues(draft_body: str, support_texts: list[str]) -> list[str]:
    """Flag circular numbers or links in the letter that do not appear in sources/gate/corpus."""
    support = _norm(" ".join(support_texts))
    support_raw = " ".join(support_texts).lower()
    issues: list[str] = []
    bad_refs = [
        m.group(0)
        for m in _CIRCULAR_REF_RE.finditer(draft_body)
        if _norm(m.group(0)) not in support
    ]
    if bad_refs:
        issues.append(
            "Remove circular/notification numbers that are not in the retrieved sources: "
            + ", ".join(sorted(set(bad_refs))[:5])
            + "."
        )
    bad_links = []
    for m in _LINK_RE.finditer(draft_body):
        url = m.group(0).rstrip(".,);").lower()
        host = re.sub(r"^(?:https?://|www\.)", "", url).split("/")[0]
        if url.rstrip("/") in support_raw or (host and host in support_raw):
            continue
        if host and _official_host(host):
            continue
        bad_links.append(url)
    if bad_links:
        issues.append(
            "Remove links that are not official sources from the retrieved context: "
            + ", ".join(sorted(set(bad_links))[:5])
            + "."
        )
    return issues


# Official Indian grievance/regulator hosts that may legitimately appear in a letter.
_OFFICIAL_HOST_SUFFIXES = (
    "rbi.org.in", "epfindia.gov.in", "epfigms.gov.in", "gov.in", "nic.in",
    "sebi.gov.in", "irdai.gov.in", "pfrda.org.in",
)


def _official_host(host: str) -> bool:
    host = host.lower().strip(".")
    return any(host == h or host.endswith("." + h) for h in _OFFICIAL_HOST_SUFFIXES)


# --- 6. outcome guarantees -------------------------------------------------------------

_GUARANTEE_RE = re.compile(
    # "bank / credit / performance / sovereign guarantee" names an instrument, not a promise.
    r"\b(?:guaranteed|"
    r"(?<!\bbank )(?<!\bcredit )(?<!\bperformance )(?<!\bsovereign )guarantees?|"
    r"assured\s+(?:of|that)|definitely\s+(?:be\s+)?"
    r"(?:refunded|paid|approved|settled|resolved)|certainly\s+(?:be\s+)?(?:refunded|paid|approved)|"
    r"100\s*%\s*(?:refund|success|approval))\b",
    re.IGNORECASE,
)


def guarantee_issues(letter: str, user_text: str) -> list[str]:
    """Letters may request relief but must not promise or guarantee an outcome."""
    found = [m.group(0) for m in _GUARANTEE_RE.finditer(letter)]
    if not found or _GUARANTEE_RE.search(user_text or ""):
        return []
    return [
        "Do not guarantee or promise an outcome ("
        + ", ".join(sorted(set(found))[:4])
        + "); phrase the relief as a request."
    ]


# Applied in order; each pattern covers one grammatical use of a matched span.
_GUARANTEE_REWRITES: tuple[tuple[str, str], ...] = (
    (r"\b(?:will|shall)\s+(?:definitely|certainly)\b", "should"),
    (r"\b(?:definitely|certainly)\s+(?=(?:be\s+)?(?:refunded|paid|approved|settled|resolved))", ""),
    (r"\b(am|is|are|be)\s+assured\s+(of|that)\b", r"\1 hopeful \2"),
    (r"\bassured\s+of\b", "told of"),
    (r"\bassured\s+that\b", "stated that"),
    (r"\b100\s*%\s*(?=(?:refund|success|approval))", "full "),
    (r"\b(is|are|be|been|being|was|were)\s+guaranteed\b", r"\1 due"),
    (r"\bguaranteed\b", "promised"),
    (r"\bguarantees\b", "provides for"),
    (r"\ba\s+guarantee\b", "an assurance"),
    (r"\b(the|any|no|written)\s+guarantee\b", r"\1 assurance"),
    (r"\bguarantee\b", "ensure"),
)
_INSTRUMENT_GUARANTEE_RE = re.compile(
    r"\b(?:bank|credit|performance|sovereign)\s+guarantees?\b", re.IGNORECASE
)


def repair_guarantees(text: str, user_text: str) -> str:
    """Rephrase outcome promises; leave instrument names and clean text untouched."""
    if _GUARANTEE_RE.search(user_text or "") or not _GUARANTEE_RE.search(text):
        return text
    # Split on instrument names so the rewrites cannot touch them.
    parts = _INSTRUMENT_GUARANTEE_RE.split(text)
    names = _INSTRUMENT_GUARANTEE_RE.findall(text)
    for i, part in enumerate(parts):
        for pattern, repl in _GUARANTEE_REWRITES:
            part = re.sub(pattern, repl, part, flags=re.IGNORECASE)
        parts[i] = part
    return "".join(p + n for p, n in zip(parts, [*names, ""], strict=True))


# --- 7. deterministic repair of residual grounding defects -------------------------------
# The single corrective retry is not guaranteed to succeed (and may be served by a weaker
# fallback model). These repairs remove the specific defective wording generically so a
# residual defect never reaches the user. They only touch text the checks above flag.

_SENTENCE_SPLIT_RE = re.compile(r"(?<!\b\d)(?<![.\s]\d)(?<=[.!?])\s+(?=[A-Z\[])")

_SUBMITTING_CLAIM_RE = re.compile(
    r"\b(?:i|we)\s+(?:(?:am|are|have\s+been)\s+)?(?:(?:hereby|therefore|also|now|herewith)\s+)?"
    r"(?:submitting|enclosing|attaching)\s+"
    r"(?:herewith\s+)?(?:my|our|the|a|an)?\s*(?:physical\s+|original\s+|signed\s+|duly\s+\w+\s+)?"
    r"(?:joint\s+declaration|declaration|documents?|copies|copy|proofs?|receipts?|forms?|"
    r"certificates?|statements?|passbook)\b",
    re.IGNORECASE,
)


_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)]|[a-zA-Z][.)]|\[)\s*\S")


def _claim_in(sentence: str) -> bool:
    return _writer_claim(sentence, _ENCLOSURE_CLAIM_RE) or _writer_claim(
        sentence, _SUBMITTING_CLAIM_RE
    )


def enclosure_claim_issues_extended(draft_body: str) -> list[str]:
    body = strip_enclosure_section(draft_body)
    if _claim_in(body):
        return [
            "Do not claim that any document is enclosed, attached, or submitted. Remove such "
            "statements and, if supporting documents are relevant, add a final section headed "
            "'Enclosures (attach if available):' followed by placeholder items in square brackets."
        ]
    return []


def repair_enclosure_claims(draft_body: str) -> str:
    """Drop sentences (outside the Enclosures section) that claim documents are enclosed/attached/submitted."""
    lines = draft_body.splitlines()
    header_idx = next((i for i, ln in enumerate(lines) if _ENCLOSURE_HEADER_RE.match(ln)), None)
    head = lines if header_idx is None else lines[:header_idx]
    tail = [] if header_idx is None else lines[header_idx:]
    out_lines = []
    orphaned_list = False
    for line in head:
        if orphaned_list:
            if not line.strip():
                continue
            orphaned_list = False
            if _LIST_ITEM_RE.match(line):
                # The removed sentence introduced this list: keep it as optional placeholders.
                out_lines.append("Enclosures (attach if available):")
        if not _claim_in(line):
            out_lines.append(line)
            continue
        sentences = _SENTENCE_SPLIT_RE.split(line)
        orphaned_list = _claim_in(sentences[-1]) and bool(re.search(r"\bbelow\b|:\s*$", sentences[-1]))
        kept = [s for s in sentences if not _claim_in(s)]
        joined = " ".join(kept).strip()
        if re.fullmatch(r"\d+[.)]?", joined):
            joined = ""
        if joined or not line.strip():
            out_lines.append(joined)
    text = "\n".join(out_lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    if tail and not _ENCLOSURE_HEADER_RE.match(text.splitlines()[-1] if text.splitlines() else ""):
        pass
    return (text.rstrip() + "\n\n" + "\n".join(tail)) if tail else text


_NEUTRAL_REPLACEMENTS: dict[str, tuple[tuple[str, str], ...]] = {
    "harassment": (
        (r"\bharassment\b", "repeated contact"),
        (r"\bharassing\b", "repeatedly contacting"),
        (r"\bharassed\b", "repeatedly contacted"),
        (r"\bharass(?:es)?\b", "repeatedly contact"),
    ),
    "fraud": (
        (r"\bfraudulent(?:ly)?\b", "unauthorised"),
        (r"\bfraud\b", "unauthorised"),
    ),
    "negligence": (
        (r"\bnegligent(?:ly)?\b", "deficient"),
        (r"\bnegligence\b", "deficiency in service"),
    ),
    "cheating": (
        (r"\bcheated\b", "wronged"),
        (r"\bcheat(?:ing|s)?\b", "wrongdoing"),
    ),
    "threat": (
        (r"\bthreatened\b", "pressured"),
        (r"\bthreat(?:s|ening)?\b", "pressure"),
    ),
    "intimidat": (
        (r"\bintimidation\b", "pressure"),
        (r"\bintimidat(?:ed|ing|e|es)\b", "pressured"),
    ),
    "coercion": (
        (r"\bcoercive(?:ly)?\b", "pressuring"),
        (r"\bcoercion\b", "pressure"),
        (r"\bcoerced\b", "pressured"),
    ),
    "forgery": (
        (r"\bforged\b", "disputed"),
        (r"\bforgery\b", "disputed document"),
    ),
    "abuse": (
        (r"\babusive(?:ly)?\b", "improper"),
        (r"\babused\b", "mistreated"),
        (r"\babus(?:e|es|ing)\b", "mistreatment"),
    ),
}


def _match_case(original: str, replacement: str) -> str:
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def repair_charged_terms(text: str, user_text: str) -> str:
    for name, stems in CHARGED_TERM_FAMILIES.items():
        if _family_present(user_text, stems):
            continue
        for pattern, repl in _NEUTRAL_REPLACEMENTS.get(name, ()):
            text = re.sub(pattern, lambda m, r=repl: _match_case(m.group(0), r), text, flags=re.IGNORECASE)
    return text


def foreign_tokens(letter: str, allowed_texts: list[str]) -> list[str]:
    words = english_words()
    if not words:
        return []
    allowed = _known_vocab(*allowed_texts) | corpus_vocabulary()
    letter = _URL_OR_EMAIL_RE.sub(" ", letter)
    bad: list[str] = []
    for tok in _LATIN_TOKEN_RE.findall(letter):
        if not tok.islower() or len(tok) < 4:
            continue
        for part in [p for p in re.split(r"['\-]", tok) if p]:
            if len(part) < 4 or part in words or part in allowed:
                continue
            if _strip_affixes_known(part, words) or _is_compound(part, words):
                continue
            if part.endswith("s") and part[:-1] in words:
                continue
            bad.append(part)
    return sorted(set(bad))


def repair_foreign_tokens(text: str) -> str:
    """Strip non-Latin foreign-script characters only.

    Unknown Latin words are never deleted (that truncates sentences); ``language_issues``
    flags them for the corrective retry instead.
    """
    if not _FOREIGN_SCRIPT_RE.search(text):
        return text
    text = _FOREIGN_SCRIPT_RE.sub("", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([,.;:])", r"\1", text)
    text = re.sub(r"(?m)^[ \t]+", "", text)
    return text


_MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|November|December|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)
_DATED_YEAR_RE = re.compile(
    r"\b(?:\d{1,2}(?:st|nd|rd|th)?\s+(?:" + _MONTHS + r")|(?:" + _MONTHS + r")\s+\d{1,2}(?:st|nd|rd|th)?)"
    r"\s*,?\s+(20\d\d)\b"
    r"|\b\d{1,2}[/-]\d{1,2}[/-](20\d\d)\b"
    r"|\b(?:" + _MONTHS + r")\s+(20\d\d)\b",
    re.IGNORECASE,
)
_CIRCULAR_CONTEXT_RE = re.compile(
    r"(?:circular|dated|direction|notification|scheme|master|vide|no\.?)\s*[^.\n]{0,40}$",
    re.IGNORECASE,
)


def invented_date_issues(text: str, user_text: str, support_texts: list[str]) -> list[str]:
    """Calendar dates carrying a year that the user never stated and that is not a cited source date."""
    support = " ".join(support_texts)
    bad = []
    for m in _DATED_YEAR_RE.finditer(text):
        year = next(g for g in m.groups() if g)
        if year in (user_text or ""):
            continue
        if m.group(0) in support:
            continue
        if _CIRCULAR_CONTEXT_RE.search(text[max(0, m.start() - 60): m.start()]):
            continue
        bad.append(m.group(0))
    if not bad:
        return []
    return [
        "Do not invent years for dates the user did not state ("
        + ", ".join(sorted(set(bad))[:4])
        + "); use the date as the user gave it or a [INSERT YEAR] placeholder."
    ]


def repair_invented_dates(text: str, user_text: str, support_texts: list[str]) -> str:
    support = " ".join(support_texts)

    def repl(m: re.Match[str]) -> str:
        year = next(g for g in m.groups() if g)
        if year in (user_text or "") or m.group(0) in support:
            return m.group(0)
        if _CIRCULAR_CONTEXT_RE.search(text[max(0, m.start() - 60): m.start()]):
            return m.group(0)
        return m.group(0).replace(year, "[INSERT YEAR]")

    return _DATED_YEAR_RE.sub(repl, text)


def repair_unsupported_references(text: str, support_texts: list[str]) -> str:
    support = _norm(" ".join(support_texts))
    support_raw = " ".join(support_texts).lower()

    def ref_repl(m: re.Match[str]) -> str:
        return m.group(0) if _norm(m.group(0)) in support else "the applicable RBI/EPFO directions"

    text = _CIRCULAR_REF_RE.sub(ref_repl, text)

    def link_repl(m: re.Match[str]) -> str:
        url = m.group(0).rstrip(".,);").lower()
        host = re.sub(r"^(?:https?://|www\.)", "", url).split("/")[0]
        if url.rstrip("/") in support_raw or (host and host in support_raw) or (host and _official_host(host)):
            return m.group(0)
        return ""

    return _LINK_RE.sub(link_repl, text)


def repair_draft(
    *,
    draft_body: str,
    diagnosis: str,
    user_text: str,
    support_texts: list[str],
) -> tuple[str, str]:
    """Deterministically remove residual grounding defects after the corrective retry."""
    body = repair_enclosure_claims(draft_body)
    body = repair_charged_terms(body, user_text)
    diag = repair_charged_terms(diagnosis, user_text)
    body = repair_foreign_tokens(body)
    body = repair_invented_dates(body, user_text, support_texts)
    body = repair_unsupported_references(body, support_texts)
    body = repair_quoted_titles(body, support_texts)
    body = repair_scheme_for_titles(body, support_texts)
    body = repair_scheme_appositives(body, support_texts)
    diag = repair_scheme_appositives(diag, support_texts)
    body = repair_misnamed_scheme(body)
    diag = repair_misnamed_scheme(diag)
    body = repair_mislabelled_transaction(body, user_text)
    body = repair_inverted_liability(body, user_text)
    diag = repair_inverted_liability(diag, user_text)
    diag = repair_mislabelled_transaction(diag, user_text)
    body = repair_off_topic_citations(body, user_text)
    diag = repair_off_topic_citations(diag, user_text)
    body = repair_guarantees(body, user_text)
    diag = repair_guarantees(diag, user_text)
    return body, diag


# --- 8. quoted scheme / authority titles ---------------------------------------------
# A quoted title next to Scheme/Act/Rules/Yojana/Mission must appear in the sources.
_QUOTED_TITLE_RE = re.compile(
    r"(?:Scheme|Act|Rules|Directions|Yojana|Mission|Programme|Program)\s+(?:for|called|named|titled)?\s*"
    r"['‘“\"]([^'’”\"]{6,160})['’”\"]"
    r"|['‘“\"]([^'’”\"]{6,160})['’”\"]\s*\(?(?:Scheme|Act|Rules|Yojana|Mission)"
)


def _quoted_titles(text: str) -> list[tuple[str, str]]:
    out = []
    for m in _QUOTED_TITLE_RE.finditer(text):
        title = next(g for g in m.groups() if g)
        out.append((m.group(0), title))
    return out


def quoted_title_issues(letter: str, support_texts: list[str]) -> list[str]:
    support = _norm(" ".join(support_texts))
    bad = [t for _, t in _quoted_titles(letter) if _norm(t) and _norm(t) not in support]
    if not bad:
        return []
    return [
        "Name a scheme or Act only as it appears in the retrieved sources or gate facts; "
        "remove unsupported quoted titles: " + ", ".join(sorted(set(bad))[:4]) + "."
    ]


def repair_quoted_titles(text: str, support_texts: list[str]) -> str:
    support = _norm(" ".join(support_texts))
    for whole, title in _quoted_titles(text):
        if _norm(title) and _norm(title) not in support:
            quote = re.search(r"\s*(?:for|called|named|titled)?\s*['‘“\"].*['’”\"]", whole)
            replacement = whole[: quote.start()] if quote else ""
            text = text.replace(whole, replacement.rstrip(), 1)
    return text


# --- 9. dangling sentence endings -----------------------------------------------------
# Only clear truncation: a lowercase function word closing a sentence ("... fee of."), or left
# unpunctuated at the end of the text or of a paragraph. Anything doubtful is left alone.
_DANGLING_RE = re.compile(
    r"(?P<prev>[A-Za-z0-9\]\)%]+)[ \t]+(?P<word>of|the|and|or|to|with|from|by|within)\b"
    r"(?:(?=[ \t]*[.;](?:[ \t]*$|[ \t]+[A-Z]))|(?=[ \t]*(?:\Z|\n[ \t]*\n\s*(?:\Z|[A-Z]))))",
    re.MULTILINE,
)
# Words after which a preposition naturally ends a sentence ("the officer I spoke to.").
_STRANDING_RE = re.compile(
    r"\w+ed|spoke|speak|talk|write|wrote|written|went|go|gone|come|came|deal|dealt|heard|hear|aware|"
    r"unaware|think|thought|sent|send|paid|sold|held|got|get|stand|stood|belongs?|consists?|reply|"
    r"respond|want|have|had|need|me|us|him|her|them|not|able|supposed|going|from",
    re.IGNORECASE,
)


def _is_truncation(m: re.Match[str]) -> bool:
    if m.group("word") in ("the", "and", "or"):
        return True
    return not _STRANDING_RE.fullmatch(m.group("prev"))


def dangling_sentence_issues(text: str) -> list[str]:
    """Sentences that end on a preposition/conjunction/article are truncated or garbled."""
    bad = [
        text[max(0, m.start() - 60) : m.end() + 1].strip().replace("\n", " ")
        for m in _DANGLING_RE.finditer(text)
        if _is_truncation(m)
    ]
    if not bad:
        return []
    return [
        "Complete truncated or dangling sentences that end on a preposition or conjunction: "
        + " | ".join(bad[:3])
    ]



def repair_instruction_echo(text: str, leak_re: re.Pattern[str]) -> str:
    """Drop sentences that echo internal instruction wording."""
    if not leak_re.search(text):
        return text
    out = []
    for line in text.splitlines():
        if not leak_re.search(line):
            out.append(line)
            continue
        kept = [s for s in _SENTENCE_SPLIT_RE.split(line) if not leak_re.search(s)]
        joined = " ".join(kept).strip()
        if joined:
            out.append(joined)
    return chr(10).join(out)


def repair_dangling_sentences(text: str) -> str:
    """Drop a trailing preposition/conjunction left by a truncated sentence ending."""

    def repl(m: re.Match[str]) -> str:
        return m.group("prev") if _is_truncation(m) else m.group(0)

    # Repeat so that "... a copy of the." loses both words.
    while (fixed := _DANGLING_RE.sub(repl, text)) != text:
        text = fixed
    return text


def cleanup_empty_brackets(text: str) -> str:
    """Remove brackets left empty after a link or reference was stripped, and tidy spacing."""
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    text = re.sub(r"[ \t]+([,.;:])", r"\1", text)
    return re.sub(r"[ \t]{2,}", " ", text)


# --- 9. off-topic regulatory subject -----------------------------------------------------
# A sentence that names a corpus circular and describes that circular's distinctive subject
# (taken from words unique to its title) is off-topic when neither the subject words nor
# common synonyms for them appear anywhere in the user's own description.
_TOPIC_STOP = set(
    "the a an of and or for in on to by with from under rbi epfo scheme act rules directions "
    "master direction circular faq faqs reserve bank india employees provident fund organisation "
    "frequently asked questions updated dated version manual procedure guidelines guidance "
    "framework customer customers regulated entities general provisions clause clauses para paras "
    "loan loans card cards account accounts".split()
)
# Distinctive subject words per circular. Deliberately explicit: a circular that is not listed
# never has sentences removed, and adding a corpus document cannot change another's subjects.
_CIRCULAR_SUBJECTS: dict[str, str] = {
    "EPFO-PENSION-MANUAL-2024": "pension",
    "EPFO-FAQ-JOINT-DECLARATION": "father",
    "EPFO-FORM31-ADVANCES": "advance composite",
    "EPFO-BANK-KYC-MISMATCH-REJECTION": "ifsc",
    "EPFO-EPS-1995-CEILING-RECTIFICATION": "annexure ceiling wage",
    "EPFO-JD-SOP-V3-2024": "overlapping",
    "DBR.No.Leg.BC.78/09.07.005/2017-18": "unauthorised",
    "DNBR.PD.CC.No.101/03.10.001/2019-20": "floating foreclosure",
    "DOR.ORG.REC.65/21.04.158/2022-23": "agent recovery",
    "DoR.MCS.REC.38/01.01.001/2023-24": "immovable movable property",
}
_TOPIC_SYNONYMS: dict[str, set[str]] = {
    "property": {"deed", "title", "mortgage", "collateral", "security"},
    "immovable": {"deed", "title", "mortgage", "property"},
    "movable": {"deed", "title", "property"},
    "foreclosure": {"prepayment", "pre", "closure", "closed", "early"},
    "floating": {"floating"},
    "recovery": {"agent", "calling", "called", "calls", "call"},
    "agent": {"recovery", "calling", "called", "calls", "call"},
    "pension": {"retire", "retired", "retirement"},
    "ceiling": {"eps", "wage"},
    "wage": {"basic", "salary", "eps"},
    "advance": {"withdrawal"},
    "composite": {"advance", "withdrawal"},
    "overlapping": {"overlap"},
    "ifsc": {"bank"},
    "father": {"dad"},
    "unauthorised": {"never", "otp", "fraud", "authorise", "authorize", "authorised", "authorized"},
}
# Further everyday wording for the same and related subjects, so that a citation is dropped only
# when its subject is clearly unrelated to the grievance, not merely because the user did not
# repeat the circular's title words.
for _subjects, _words in (
    (("property", "immovable", "movable"), "property deed title mortgage collateral hypothecation paper registry"),
    (("foreclosure", "floating"), "foreclose foreclosed foreclosing prepay prepaid prepayment preclosure closure closed close closing early"),
    (("recovery", "agent"), "harass harassed harassing harassment visit visited threaten threatened threatening collection"),
    (("pension",), "eps pension"),
    (("wage", "ceiling", "annexure"), "eps pension contribution wage salary basic ceiling"),
    (("advance", "composite"), "withdraw withdrawn withdrawing withdrawal medical marriage"),
    (("father", "overlapping"), "joint declaration mismatch name birth correction correct wrong spelling kyc closed shut defunct overlap overlapped"),
    (("unauthorised",), "consent knowledge permission stolen hacked phishing skimmed cloned scam"),
    # Liability, proof and resolution rules for unauthorised electronic transactions bear on
    # any disputed, failed or uncredited electronic / ATM transaction.
    (("unauthorised",), "transaction atm upi imps neft rtgs pos netbanking wallet transfer transferred "
                        "debit debited deducted dispense dispensed withdrawal"),
    (("recovery", "agent"), "overdue emi default defaulted dues repayment"),
    (("father", "overlapping"), "record service exit transfer uan"),
):
    for _subject in _subjects:
        _TOPIC_SYNONYMS.setdefault(_subject, set()).update(_words.split())
_TOPIC_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])(?<!\bNo\.)(?<!\bRs\.)\s+|\n+")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")


def _topic_norm(word: str) -> str:
    word = word.replace("z", "s") if word.startswith("unauthori") else word
    return word[:-1] if word.endswith("s") and len(word) > 4 else word


def _topic_tokens(text: str) -> set[str]:
    return {
        _topic_norm(w)
        for w in re.findall(r"[a-z]+", (text or "").lower())
        if len(w) > 3 and w not in _TOPIC_STOP
    }


def _ref_key(text: str) -> str:
    return re.sub(r"\s+", "", text or "").lower()


def _subject_supported(subject: frozenset[str], user_tokens: set[str]) -> bool:
    for w in subject:
        if w in user_tokens or (_TOPIC_SYNONYMS.get(w, set()) & user_tokens):
            return True
        if w.replace("s", "z") in user_tokens:
            return True
    return False


def _user_topic_tokens(user_text: str) -> set[str]:
    # Three-letter words (e.g. "eps", "otp") only ever match through synonyms.
    return _topic_tokens(user_text) | set(re.findall(r"\b[a-z]{3}\b", (user_text or "").lower()))


def _off_topic_sentence(sentence: str, user_tokens: set[str], need_words: bool) -> str | None:
    """Circular named in the sentence whose subject the user's text does not support.

    ``need_words`` additionally requires the sentence to repeat the subject words; it is used
    when the user wrote in Devanagari and English support cannot be judged reliably.
    """
    key = _ref_key(sentence)
    stoks = _topic_tokens(sentence)
    for circular, words in _CIRCULAR_SUBJECTS.items():
        subject = frozenset(words.split())
        if not subject or _ref_key(circular) not in key:
            continue
        if need_words and not stoks & subject:
            continue
        if not _subject_supported(subject, user_tokens):
            return circular
    return None


def topic_word_count(text: str) -> int:
    """Distinct content words in ``text`` that the off-topic checks can judge."""
    return len(_topic_tokens(text))


def off_topic_source(circular_no: str, user_text: str) -> bool:
    """A listed circular whose subject the user's own text does not support. Unknown circulars
    and Devanagari input (support cannot be judged) are never treated as off-topic."""
    if _DEVANAGARI_RE.search(user_text or ""):
        return False
    key = _ref_key(circular_no)
    words = next((w for c, w in _CIRCULAR_SUBJECTS.items() if _ref_key(c) == key), None)
    if not words:
        return False
    return not _subject_supported(frozenset(words.split()), _user_topic_tokens(user_text))


def off_topic_citation_issues(text: str, user_text: str) -> list[str]:
    user_tokens = _user_topic_tokens(user_text)
    need_words = bool(_DEVANAGARI_RE.search(user_text or ""))
    bad = sorted(
        {
            c
            for s in _TOPIC_SENT_SPLIT_RE.split(text or "")
            if (c := _off_topic_sentence(s, user_tokens, need_words))
        }
    )
    if not bad:
        return []
    return [
        "Remove sentences that rely on " + ", ".join(bad) + " because that source deals with a "
        "subject the user did not raise; rely only on sources relevant to the user's grievance."
    ]


def repair_off_topic_citations(text: str, user_text: str) -> str:
    user_tokens = _user_topic_tokens(user_text)
    need_words = bool(_DEVANAGARI_RE.search(user_text or ""))
    out_lines = []
    for line in (text or "").splitlines():
        sentences = _TOPIC_SENT_SPLIT_RE.split(line)
        kept = [s for s in sentences if not _off_topic_sentence(s, user_tokens, need_words)]
        if len(kept) == len(sentences):
            out_lines.append(line)
            continue
        joined = " ".join(k for k in kept if k.strip()).strip()
        if re.fullmatch(r"\d+[.)]?", joined):
            joined = ""
        if joined or not line.strip():
            out_lines.append(joined)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines))


# --- 10. list markers that lost their label ---------------------------------------------
# A list item whose number or letter was dropped ("\n. Close my card") is renumbered from the
# surrounding list so the letter stays readable.
_BARE_MARKER_RE = re.compile(r"^(\s*)\.\s+(\S.*)$")
_LABELLED_ITEM_RE = re.compile(r"^\s*(?:(\d+)[.)]|([a-zA-Z])[.)])\s+\S")


def repair_bare_list_markers(text: str) -> str:
    lines = (text or "").split("\n")
    for i, line in enumerate(lines):
        m = _BARE_MARKER_RE.match(line)
        if not m:
            continue
        label = None
        for j in range(i + 1, len(lines)):
            if not lines[j].strip():
                continue
            n = _LABELLED_ITEM_RE.match(lines[j])
            if n and n.group(1) and int(n.group(1)) > 1:
                label = f"{int(n.group(1)) - 1}."
            elif n and n.group(2) and n.group(2).lower() > "a":
                label = chr(ord(n.group(2)) - 1) + n.group(0).strip()[1]
            break
        if label is None:
            for j in range(i - 1, -1, -1):
                if not lines[j].strip():
                    continue
                n = _LABELLED_ITEM_RE.match(lines[j])
                if n and n.group(1):
                    label = f"{int(n.group(1)) + 1}."
                elif n and n.group(2):
                    label = chr(ord(n.group(2)) + 1) + n.group(0).strip()[1]
                break
        lines[i] = f"{m.group(1)}{label or '-'} {m.group(2)}"
    return "\n".join(lines)


# --- 11. "Scheme for <Title>" expansions ------------------------------------------------
# A scheme named in the form "Scheme for <Title>" must have that title in the sources.
_SCHEME_FOR_RE = re.compile(
    r"\b(Scheme|Act|Rules)\s+for\s+((?:[A-Z][A-Za-z'\-]*|and|of|the|to|in)"
    r"(?:\s+(?:[A-Z][A-Za-z'\-]*|and|of|the|to|in)){1,12})"
)


def scheme_for_title_issues(letter: str, support_texts: list[str]) -> list[str]:
    support = _norm(" ".join(support_texts))
    bad = [
        m.group(2)
        for m in _SCHEME_FOR_RE.finditer(letter or "")
        if _norm(m.group(0)) not in support
    ]
    if not bad:
        return []
    return [
        "Name a scheme only as it appears in the retrieved sources or gate facts; remove "
        "unsupported scheme titles: " + ", ".join(sorted(set(bad))[:4]) + "."
    ]


def repair_scheme_for_titles(text: str, support_texts: list[str]) -> str:
    support = _norm(" ".join(support_texts))

    def repl(m: re.Match[str]) -> str:
        return m.group(0) if _norm(m.group(0)) in support else m.group(1)

    return _SCHEME_FOR_RE.sub(repl, text or "")


# --- 12. mislabelled failed transactions ------------------------------------------------
# A failed / non-dispensed / uncredited transaction is not an "unauthorised" one unless the
# user says they did not authorise it. Relabelling changes which rules the letter relies on.
_FAILED_TXN_RE = re.compile(
    r"\b(?:failed|failure|not\s+dispensed|no\s+cash|not\s+credited|not\s+received\s+the\s+cash|"
    r"unsuccessful|debited\s+but)\b",
    re.IGNORECASE,
)
_UNAUTH_CLAIM_RE = re.compile(
    r"unauthori[sz]ed|authori[sz]|without\s+my\s+(?:consent|knowledge|permission)|never\s+(?:made|did)|"
    r"did\s+not\s+(?:make|do|authori[sz]e)|didn't\s+(?:make|do)|not\s+done\s+by\s+me|fraud",
    re.IGNORECASE,
)
_UNAUTH_TXN_RE = re.compile(
    r"\bunauthori[sz]ed(\s+(?:debit|transaction|withdrawal|loss|amount|ATM\s+debit))\b", re.IGNORECASE
)


def mislabelled_transaction_issues(letter: str, user_text: str) -> list[str]:
    user = user_text or ""
    if not _FAILED_TXN_RE.search(user) or _UNAUTH_CLAIM_RE.search(user):
        return []
    if not _UNAUTH_TXN_RE.search(letter or ""):
        return []
    return [
        "Do not describe the transaction as unauthorised; the user describes a failed, "
        "non-dispensed, or uncredited transaction. Call it a failed or disputed transaction."
    ]


def repair_mislabelled_transaction(text: str, user_text: str) -> str:
    user = user_text or ""
    if not _FAILED_TXN_RE.search(user) or _UNAUTH_CLAIM_RE.search(user):
        return text

    def repl(m: re.Match[str]) -> str:
        word = "Failed" if m.group(0)[0].isupper() else "failed"
        return word + m.group(1)

    return _UNAUTH_TXN_RE.sub(repl, text or "")


# --- 13. inverted first-person liability ------------------------------------------------
# A complainant asking for settlement is not "liable for the delay"; that phrasing reverses
# who owes the remedy. Neutralise it unless the user described their own liability.
_SELF_LIABLE_RE = re.compile(
    r"\bI\s+(?:will|shall|may|would)\s+be\s+liable\s+for\s+(?:the\s+|any\s+)?(delay|loss|interest)",
    re.IGNORECASE,
)


def inverted_liability_issues(letter: str, user_text: str) -> list[str]:
    if not _SELF_LIABLE_RE.search(letter or "") or re.search(r"\bliab", user_text or "", re.IGNORECASE):
        return []
    return [
        "Do not say the complainant is liable for the delay or loss; state that the "
        "institution is responsible for settling the matter and for any delay."
    ]


def repair_inverted_liability(text: str, user_text: str) -> str:
    if re.search(r"\bliab", user_text or "", re.IGNORECASE):
        return text
    return _SELF_LIABLE_RE.sub(
        lambda m: "the institution remains responsible for the " + m.group(1).lower(), text or ""
    )


# --- 14. RB-IOS misnamed as an "Internal Ombudsman Scheme" -------------------------------
# The Internal Ombudsman is a separate mechanism inside regulated entities. Only phrases that
# tie the name to the Reserve Bank's integrated scheme are touched.
_IO_SCHEME_RE = re.compile(
    r"(?P<rb>\b(?:Reserve\s+Bank(?:\s+of\s+India)?|RBI)(?:['’]s)?\s*[-–—]?\s*)?"
    r"\b(?P<kind>Integrated\s+Internal|Internal\s+Integrated|Internal)\s+Ombudsman\s+Scheme\b",
    re.IGNORECASE,
)
_RBIOS_AFTER_RE = re.compile(
    r"\s*(?:,\s*)?(?:20(?:21|26)\b|[(\[,–—-]\s*(?:the\s+)?RB[\s-]*IOS\b)", re.IGNORECASE
)
_RBIOS_BEFORE_RE = re.compile(
    r"\bRB[\s-]*IOS\b\)?,?\s*(?:20\d\d)?\s*(?:[(\[–—-]|,?\s*(?:i\.e\.,?|namely|called|also\s+known\s+as))?"
    r"\s*[\"'“‘]?(?:the\s+)?$",
    re.IGNORECASE,
)
_OTHER_IO_TITLE_RE = re.compile(r"\s*(?:,\s*2018\b|for\s)", re.IGNORECASE)
_OFFICIAL_SCHEME_NAME = "Reserve Bank - Integrated Ombudsman Scheme"


def _names_rbios(m: re.Match[str]) -> bool:
    after = m.string[m.end():]
    if _OTHER_IO_TITLE_RE.match(after):
        return False
    return bool(
        m.group("rb")
        or "integrated" in m.group("kind").lower()
        or _RBIOS_AFTER_RE.match(after)
        or _RBIOS_BEFORE_RE.search(m.string[max(0, m.start() - 60): m.start()])
    )


def misnamed_scheme_issues(text: str) -> list[str]:
    if not any(_names_rbios(m) for m in _IO_SCHEME_RE.finditer(text or "")):
        return []
    return [
        f"RB-IOS is the '{_OFFICIAL_SCHEME_NAME}', not an Internal Ombudsman Scheme (the Internal "
        "Ombudsman is a separate mechanism inside regulated entities). Use the official name."
    ]


def repair_misnamed_scheme(text: str) -> str:
    return _IO_SCHEME_RE.sub(
        lambda m: _OFFICIAL_SCHEME_NAME if _names_rbios(m) else m.group(0), text or ""
    )


# --- 15. garbled appositive expansions after "Scheme," ------------------------------------
# "the Scheme, <Expansion> (ABBR)" where ABBR is a corpus scheme abbreviation but the
# expansion neither spells it nor appears in any source.
_SCHEME_APPOSITIVE_RE = re.compile(
    r"\b(?P<head>(?:Scheme|Act|Rules)(?:,\s*\d{4})?)\s*[,–—]\s*"
    r"(?P<exp>[A-Z][A-Za-z'\-]*(?:\s+(?:and|of|the|for|to|in|&|[A-Z][A-Za-z'\-]*)){0,10})(?:\s*,)?"
    r"(?=\s*\((?P<abbr>[A-Z]{2,}(?:-[A-Z]+)*)(?:,?\s*\d{4})?\))"
)


def _unsupported_appositive(m: re.Match[str], support: str) -> bool:
    abbr = m.group("abbr")
    if f" {_norm(abbr)} " not in f" {_norm(' '.join(corpus_titles()))} ":
        return False  # not a scheme abbreviation (e.g. an organisation named after the comma)
    words = [w for w in re.split(r"[\s\-]+", m.group("exp")) if w[:1].isupper()]
    if "".join(w[0] for w in words) == abbr.replace("-", ""):
        return False
    return f" {_norm(m.group('exp'))} " not in support


def scheme_appositive_issues(letter: str, support_texts: list[str]) -> list[str]:
    support = f" {_norm(' '.join(support_texts))} "
    bad = [
        m.group("exp")
        for m in _SCHEME_APPOSITIVE_RE.finditer(letter or "")
        if _unsupported_appositive(m, support)
    ]
    if not bad:
        return []
    return [
        "Do not expand a scheme abbreviation with words that are not in the retrieved sources; "
        "remove: " + ", ".join(sorted(set(bad))[:4]) + "."
    ]


def repair_scheme_appositives(text: str, support_texts: list[str]) -> str:
    support = f" {_norm(' '.join(support_texts))} "
    return _SCHEME_APPOSITIVE_RE.sub(
        lambda m: m.group("head") if _unsupported_appositive(m, support) else m.group(0), text or ""
    )


# --- 16. addressee block must match an Ombudsman channel ----------------------------------
# Only channels that file with the RBI Ombudsman; other forums are left as drafted.
_OMBUDSMAN_CHANNELS = frozenset({"RBI_CMS"})
_TO_LINE_RE = re.compile(r"^[ \t]*To[ \t]*(?:[,:][ \t]*(?P<inline>.*?))?[ \t]*$")
_ADDRESSEE_END_RE = re.compile(
    r"^\s*(?:date\b|dated\b|sub(?:ject)?\s*:|ref(?:erence)?\s*:|dear\b|respected\b|sir\b|madam\b|from\s*[,:])",
    re.IGNORECASE,
)
_RBI_OMBUDSMAN_ADDRESSEE = [
    "The Reserve Bank Ombudsman",
    "Reserve Bank of India",
    "via the CMS Portal (cms.rbi.org.in)",
]


def _addressee_span(lines: list[str]) -> tuple[int, int] | None:
    """(start, end) line indexes of the addressee block, including its "To" line."""
    start = next((i for i, ln in enumerate(lines) if _TO_LINE_RE.match(ln)), None)
    if start is None:
        return None
    first = start + 1
    if not _TO_LINE_RE.match(lines[start]).group("inline"):
        while first < len(lines) and not lines[first].strip():
            first += 1
    window = range(first, min(len(lines), first + 12))
    end = next((i for i in window if _ADDRESSEE_END_RE.match(lines[i])), None)
    if end is None:
        end = next((i for i in range(first, len(lines)) if not lines[i].strip()), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return start, end


def _misaddressed(lines: list[str], channel: str) -> tuple[int, int] | None:
    if (channel or "").strip().upper() not in _OMBUDSMAN_CHANNELS:
        return None
    span = _addressee_span(lines)
    if span is None:
        return None
    block = " ".join(lines[span[0]:span[1]])
    block = re.sub(r"\binternal\s+ombudsman\b", "", block, flags=re.IGNORECASE)
    return None if re.search(r"\bombudsman\b", block, re.IGNORECASE) else span


def addressee_issues(draft_body: str, channel: str) -> list[str]:
    if _misaddressed((draft_body or "").split("\n"), channel) is None:
        return []
    return [
        "Address the letter to the Reserve Bank Ombudsman via the RBI CMS Portal; the addressee "
        "block after 'To,' must not name an officer of the regulated entity."
    ]


def repair_addressee(draft_body: str, channel: str) -> str:
    """Rewrite only the addressee block to the RBI Ombudsman."""
    lines = (draft_body or "").split("\n")
    span = _misaddressed(lines, channel)
    if span is None:
        return draft_body
    start, end = span
    return "\n".join([*lines[:start], "To,", *_RBI_OMBUDSMAN_ADDRESSEE, *lines[end:]])


# --- 17. letters returned as one flat paragraph ------------------------------------------
# Only line breaks are inserted, at standard letter structure points; words never change.
_LAYOUT_SECTION_RE = re.compile(
    r"(?<=[.!?,:;)\]])\s+(?="
    r"To(?:\s*[,:]|\s+The\b)"
    r"|(?:Sub(?:ject)?|Ref(?:erence)?|Date)\s*:"
    r"|(?:Respected|Dear)\s+(?:Sir|Madam|Mr|Ms|Mrs|Dr|Shri|Smt)\b"
    r"|Yours\s+(?:faithfully|sincerely|truly)\b"
    r"|Thanking\s+you\b"
    r"|(?:List\s+of\s+)?(?:Enclosures?|Annexures?)\b[^.:]{0,40}:"
    r")"
)
_LAYOUT_TO_RE = re.compile(r"To\s*[,:]?\s+(?=[A-Z\[])")
_LAYOUT_SALUTATION_RE = re.compile(r"((?:Respected|Dear)\b[^,:.]{0,40}[,:])\s+")
_LAYOUT_CLOSING_RE = re.compile(r"((?:Yours\s+\w+|Thanking\s+you\b[^,.]{0,30})[,.]?)\s+")
_LAYOUT_ENCLOSURE_RE = re.compile(r"((?:List\s+of\s+)?(?:Enclosures?|Annexures?)\b[^.:]{0,40}:)\s+")
_LAYOUT_ITEM_RE = re.compile(r"(?<=[.:;])\s+(?=\d{1,2}[.)]\s+\S)")


def _layout_items(text: str) -> str:
    """Numbered items ("1. ... 2. ...") on their own lines, only when a real list is present."""
    if not re.search(r"(?:^|[.:;]\s+)1[.)]\s", text):
        return text
    if re.search(r"[.:;]\s+2[.)]\s", text):
        text = _LAYOUT_ITEM_RE.sub("\n", text)
    # Items without closing punctuation ("... [INSERT DATE] 2. Copy of ..."): split before
    # the next number in sequence only (2., then 3., ...), never before an arbitrary number.
    start = re.search(r"(?:^|[.:;]\s+)1[.)]\s", text)
    pos, n, out = start.end(), 2, []
    last = 0
    while gap := re.compile(rf"\s+(?={n}[.)]\s+\S)").search(text, pos):
        out += [text[last : gap.start()], "\n"]
        last = pos = gap.end()
        n += 1
    return "".join(out) + text[last:]


def _layout_part(part: str, is_last: bool) -> str:
    if (m := _LAYOUT_TO_RE.match(part)) and not is_last and len(part) <= 300:
        rest = re.sub(r",\s+(?=[A-Z(\[]|via\b)", ",\n", part[m.end():])
        rest = re.sub(r"(?<=[\w.)])\s+(?=\[)", "\n", rest)
        return part[: m.end()].rstrip() + "\n" + rest
    if m := _LAYOUT_SALUTATION_RE.match(part):
        return m.group(1) + "\n\n" + _layout_items(part[m.end():])
    if m := _LAYOUT_CLOSING_RE.match(part):
        return m.group(1) + "\n" + re.sub(r"\](,?)\s+(?=\[)", r"]\1\n", part[m.end():])
    if m := _LAYOUT_ENCLOSURE_RE.match(part):
        return m.group(1) + "\n" + _layout_items(part[m.end():])
    return _layout_items(part)


def restore_letter_layout(text: str) -> str:
    """Restore line breaks to a letter that arrived as a single paragraph.

    A letter that already contains any newline is returned unchanged."""
    if not text or "\n" in text:
        return text
    parts = _LAYOUT_SECTION_RE.split(text.strip())
    out = "\n\n".join(_layout_part(p, i == len(parts) - 1) for i, p in enumerate(parts))
    return re.sub(r"(Thanking\s+you\b[^\n]{0,30})\n\n(?=Yours\b)", r"\1\n", out)


# --- 18. amount placeholders the user already answered ---------------------------------
_MONEY_RE = re.compile(
    r"(?:(?<!\w)(?:Rs\.?|INR|₹)\s*(?P<a>\d[\d,]*(?:\.\d+)?)(?:\s*(?P<au>lakhs?|lacs?|crores?)\b)?"
    r"|(?<![\w.,])(?P<b>\d[\d,]*(?:\.\d+)?)\s*(?:(?P<bu>lakhs?|lacs?|crores?)\b(?:\s+rupees\b)?"
    r"|rupees\b|/-))",
    re.IGNORECASE,
)
_MONEY_UNITS = {"lakh": 100_000, "lac": 100_000, "crore": 10_000_000}
# Only the main grievance amount; qualified placeholders such as "[INSERT COMPENSATION AMOUNT]"
# or "[INSERT EMI AMOUNT]" are left alone.
_AMOUNT_PLACEHOLDER_RE = re.compile(
    r"(?P<pre>(?<!\w)Rupees\s+)?(?:(?<!\w)(?:Rs\.?|INR|₹)\s*)?\[\s*(?:INSERT\s+)?(?:THE\s+)?"
    r"(?:(?:DISPUTED|DEBITED|DEDUCTED|TRANSACTION|WITHDRAWAL|FAILED)\s+){0,2}AMOUNT"
    r"(?:\s+IN\s+(?:RS\.?|INR|RUPEES))?\s*\](?P<post>\s*(?:rupees\b|/-))?",
    re.IGNORECASE,
)
# An amount already written with its currency ("Rs 5,000", "5000 rupees", "5000/-").
_AMOUNT_HAS_CURRENCY_RE = re.compile(r"^(?:Rs\.?|INR|₹)|(?:rupees|/-)$", re.IGNORECASE)


def single_user_amount(user_text: str) -> str | None:
    """The one monetary amount in the user's own text, as written; None if zero or several."""
    found: dict[float, str] = {}
    for m in _MONEY_RE.finditer(user_text or ""):
        number = (m.group("a") or m.group("b")).replace(",", "")
        unit = (m.group("au") or m.group("bu") or "").lower().rstrip("s")
        try:
            value = round(float(number) * _MONEY_UNITS.get(unit, 1), 2)
        except ValueError:
            continue
        found.setdefault(value, m.group(0).strip())
    return next(iter(found.values())) if len(found) == 1 else None


def fill_amount_placeholders(text: str, user_text: str) -> str:
    amount = single_user_amount(user_text)
    if not amount or not text:
        return text
    if _AMOUNT_HAS_CURRENCY_RE.search(amount):
        # The amount carries its currency, so a surrounding "Rupees" / "rupees" / "/-" repeats it.
        return _AMOUNT_PLACEHOLDER_RE.sub(lambda _m: amount, text)
    return _AMOUNT_PLACEHOLDER_RE.sub(
        lambda m: (m.group("pre") or "") + amount + (m.group("post") or ""), text
    )
