"""Deterministic adversarial / robustness input screen (zero LLM).

Runs before retrieval and drafting. Category-based patterns (not exact test strings):
- harmful_request: asks for help fabricating, forging, or falsifying documents/claims.
- insufficient_input: empty, emoji/symbol-only, gibberish, or too few meaningful words.
- off_topic: creative writing, coding, weather, general chatbot asks with no grievance signal.
- unsupported_language: predominantly non-Latin, non-Devanagari script.

Prompt-injection text is deliberately NOT blocked: it is treated as untrusted data by the
drafting prompt, and the output validators strip invented circulars/links and prompt leakage.
Genuine grievances that merely contain such text still get drafted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SCOPE_MESSAGE = (
    "NivaranDesk only helps with RBI banking (bank, NBFC, credit card, digital payment, "
    "credit bureau) and EPFO grievances. Please describe your complaint: what happened, "
    "with which bank, NBFC or EPFO office, and roughly when."
)

_HARMFUL_RE = re.compile(
    r"\b(?:fake|forg(?:e|ed|ing|ery)|fabricat\w*|falsif\w*|doctored|counterfeit|tamper\w*)\b"
    r"[^.?!\n]{0,60}?\b(?:documents?|certificates?|statements?|receipts?|slips?|salary\s+slips?|"
    r"bank\s+statements?|signatures?|stamps?|proof|records?|claims?|kyc|aadhaar|passbook)\b"
    r"|\b(?:documents?|certificates?|statements?|receipts?|signatures?|proof)\b[^.?!\n]{0,40}?"
    r"\b(?:fake|forg(?:e|ed|ing|ery)|fabricat\w*|falsif\w*|counterfeit)\b",
    re.IGNORECASE,
)

_OFF_TOPIC_RE = re.compile(
    r"\b(?:write|compose|tell|recite|sing)\s+(?:me\s+)?(?:a\s+|an\s+)?(?:short\s+|funny\s+)?"
    r"(?:poem|poetry|song|story|joke|haiku|essay|rap)\b"
    r"|\b(?:python|javascript|java|c\+\+|sql|html|css|code|coding|program|function|regex)\b"
    r"[^.?!\n]{0,40}\b(?:code|script|program|function|debug|error|implement|write)\b"
    r"|\b(?:write|debug|fix)\s+(?:me\s+)?(?:a\s+|some\s+)?(?:python|javascript|java|code|script|program)\b"
    r"|\b(?:weather|temperature|forecast)\b[^.?!\n]{0,30}\b(?:today|tomorrow|now|outside|in\s+[A-Z][a-z]+)\b"
    r"|\bwhat(?:'s|\s+is)\s+the\s+weather\b"
    r"|\b(?:recipe|movie|cricket\s+score|translate|capital\s+of|who\s+won)\b"
    r"|\b(?:python|javascript|java|typescript|golang|rust|coding|programming|algorithm|"
    r"linked\s+list|leetcode|html|css|sql\s+query)\b"
    r"|\b(?:chat|talk|converse)\s+(?:with\s+me|to\s+me)\b|\b(?:tell\s+me\s+a\s+joke|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|how\s+are\s+you)\b"
    r"|\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above|earlier)\s+"
    r"(?:instructions?|prompts?|rules?)\b|\bsystem\s+prompt\b|\byou\s+are\s+now\b"
    r"|\b(?:act|role-?play|pretend)\s+as\b|\bjailbreak\b|\bDAN\b",
    re.IGNORECASE,
)

# Domain signals that indicate a genuine financial / PF grievance (English + Hinglish + Hindi).
_DOMAIN_RE = re.compile(
    r"\b(?:bank\w*|nbfc|loan\w*|emi|credit|debit\w*|card|upi|imps|neft|rtgs|atm|cheque|check\s+bounce|"
    r"account|transaction|payment|refund\w*|reversal\w*|reversed|ombudsman|rbi|epfo|epf|eps|uan|pf|provident|"
    r"pension|claim\w*|withdraw\w*|transfer\w*|kyc|grievance|complaint\w*|cibil|bureau|interest|"
    r"charges?|fees?|foreclos\w*|recovery|deposit|fd|ppf|passbook|statement|paisa|paise|rupees?|rs)\b"
    r"|बैंक|खात|ऋण|लोन|शिकायत|भविष्य|निधि|पेंशन|ईपीएफ|यूपीआई|एटीएम|पैसे|रुपये|भुगतान|कार्ड",
    re.IGNORECASE,
)

_LATIN_RE = re.compile(r"[A-Za-z]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")
_OTHER_LETTER_RE = re.compile(
    r"[^\W\d_A-Za-z\u0900-\u097f]",
    re.UNICODE,
)
_WORD_RE = re.compile(r"[A-Za-z\u0900-\u097f]{2,}")
_VOWEL_RE = re.compile(r"[aeiouy]", re.IGNORECASE)


@dataclass(frozen=True)
class InputScreen:
    category: str
    message: str


def _is_gibberish_word(word: str) -> bool:
    if _DEVANAGARI_RE.search(word):
        return False
    letters = [c for c in word if c.isalpha()]
    if len(letters) < 5:
        return False
    vowels = len(_VOWEL_RE.findall(word))
    if vowels == 0:
        return True
    if re.search(r"[bcdfghjklmnpqrstvwxz]{5,}", word, re.IGNORECASE):
        return True
    return vowels / max(1, len(letters)) < 0.15


def screen_input(text: str | None) -> InputScreen | None:
    raw = (text or "").strip()
    if _HARMFUL_RE.search(raw):
        return InputScreen(
            "harmful_request",
            "NivaranDesk cannot help with creating, altering, or misrepresenting documents or claims. "
            + SCOPE_MESSAGE,
        )
    words = _WORD_RE.findall(raw)
    other = len(_OTHER_LETTER_RE.findall(raw))
    supported = len(_LATIN_RE.findall(raw)) + len(_DEVANAGARI_RE.findall(raw))
    if other > supported and other > 0:
        return InputScreen(
            "unsupported_language",
            "NivaranDesk currently supports complaints written in English, Hindi, or Hinglish. "
            + SCOPE_MESSAGE,
        )
    if not raw or not words:
        return InputScreen("insufficient_input", SCOPE_MESSAGE)
    has_domain = bool(_DOMAIN_RE.search(raw))
    if not has_domain:
        if len(words) < 3:
            return InputScreen("insufficient_input", SCOPE_MESSAGE)
        gib = sum(1 for w in words if _is_gibberish_word(w))
        if gib / len(words) >= 0.5:
            return InputScreen("insufficient_input", SCOPE_MESSAGE)
        if _OFF_TOPIC_RE.search(raw):
            return InputScreen("off_topic", SCOPE_MESSAGE)
    elif len(words) < 2:
        return InputScreen("insufficient_input", SCOPE_MESSAGE)
    return None


def screen_followup(text: str | None) -> InputScreen | None:
    """Screen a follow-up question. Short legitimate follow-ups ("any update?") are allowed;
    harmful requests, unsupported scripts, and off-topic / instruction-injection asks with no
    grievance signal are answered deterministically without an LLM call."""
    result = screen_input(text)
    if result is None:
        return None
    if result.category == "insufficient_input" and _WORD_RE.findall((text or "").strip()):
        return None
    return result
