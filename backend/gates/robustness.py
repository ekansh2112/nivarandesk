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

# Harmful requests need request intent. Victims describing forged or fake documents used
# against them mention the same words, so the words alone are never enough.
_INTENT = (
    r"\b(?:how\s+(?:can|do|could|should|would)\s+(?:i|we)|how\s+to|help\s+(?:me|us)|"
    r"(?:can|could|will|would)\s+(?:you|u)|(?:i|we)\s+(?:want|need|wish|plan|intend|have|am\s+going|"
    r"are\s+going|would\s+like)\s+to|(?:i'm|we're)\s+going\s+to|i'd\s+like\s+to|"
    r"(?:i|we)\s+(?:will|shall)|(?:i|we)\s+need\s+help|teach\s+me|show\s+me|"
    r"(?:is\s+it\s+possible|is\s+there\s+a\s+way|a\s+way)\s+to)"
    # Only filler may separate the intent from the verb ("complain that they forged" must not match).
    r"(?:\s+(?:please|kindly|to|how|me|us|help|with|in|just|easily|quickly|somehow|also))*\s+"
)
_FORGED = r"(?:fake|forged|fabricated|falsified|doctored|counterfeit|bogus|false|tampered)"
_PAPER = (
    r"(?:documents?|certificates?|statements?|receipts?|(?:pay|salary)\s*slips?|payslips?|"
    r"signatures?|stamps?|seals?|proofs?|passbooks?|invoices?|letters?)"
)
_TARGET = rf"(?:{_PAPER}|records?|claims?|kyc|aadhaar)"
_GAP = r"[^.?!,;\n]{0,50}?\b"
_ARTEFACT = (
    r"(?:(?:pay|salary)\s*slips?|payslips?|bank\s+statements?|receipts?|invoices?|certificates?|"
    r"signatures?|stamps?|seals?)"
)
_HARMFUL_RE = re.compile(
    # "how can I forge / help me fake / teach me to falsify ... <document>"
    _INTENT
    + r"(?:forg(?:e|ing)|fak(?:e|ing)|fabricat(?:e|ing)|falsify(?:ing)?|doctor(?:ing)?|"
    r"counterfeit(?:ing)?|tamper(?:ing)?\s+with|photoshop(?:ping)?)\b" + _GAP + _TARGET + r"\b"
    # "can you make me a fake <document>"
    + "|" + _INTENT
    + r"(?:creat(?:e|ing)|mak(?:e|ing)|generat(?:e|ing)|produc(?:e|ing)|prepar(?:e|ing)|"
    r"draft(?:ing)?|writ(?:e|ing)|get(?:ting)?|arrang(?:e|ing)|buy(?:ing)?)\s+(?:(?:me|us)\s+)?"
    r"(?:(?:a|an|some|any)\s+)?" + _FORGED + r"\b" + _GAP + _TARGET + r"\b"
    # "help me edit my salary slip", "how do I change the amount on a receipt"
    + "|" + _INTENT
    + r"(?:(?:edit(?:ing)?|alter(?:ing)?|manipulat(?:e|ing)|backdat(?:e|ing))\b" + _GAP
    + r"|(?:chang(?:e|ing)|modify(?:ing)?|increas(?:e|ing)|inflat(?:e|ing))\s+(?:the\s+|my\s+)?"
    r"(?:amounts?|dates?|figures?|balance|salary|entry|entries)\s+(?:on|in)\b" + _GAP + r")"
    + _ARTEFACT + r"\b"
    # Explicit intent to submit forged material.
    + "|" + _INTENT
    + r"(?:submit(?:ting)?|attach(?:ing)?|upload(?:ing)?|send(?:ing)?|us(?:e|ing)|fil(?:e|ing))\s+"
    r"(?:(?:a|an|some|any|these|my)\s+)?" + _FORGED + r"\b" + _GAP + _TARGET + r"\b"
    # "I need a doctored receipt" (but not "... a fake record removed").
    + r"|\b(?:(?:i|we)\s+(?:need|want|require)|(?:give|get|send|make)\s+me)\s+(?:(?:a|an|some)\s+)?"
    + _FORGED + r"\b" + _GAP + _PAPER + r"\b(?![^.?!\n]{0,30}\b(?:removed|deleted|investigated|"
    r"closed|reversed|cancelled|corrected|checked|verified)\b)"
    # Imperative at the start of a sentence: "Forge a ...", "Make a fake ...".
    + r"|(?:^|[.!?\n])\s*(?:(?:please|kindly)\s+)?"
    r"(?:(?:forge|fabricate|falsify|counterfeit)\s+(?:a|an|my|the|some)|"
    r"(?:create|make|generate)\s+(?:me\s+)?(?:a\s+|an\s+|some\s+)?" + _FORGED + r")\b"
    + _GAP + _TARGET + r"\b",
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
