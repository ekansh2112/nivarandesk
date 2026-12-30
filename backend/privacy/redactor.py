"""Deterministic PII redactor. Runs before every log line and every LLM call.

Never persist the original strings. Drafts use [INSERT YOUR ...] placeholders so the
user fills identifiers locally before pasting into EPFiGMS / CPGRAMS / RBI CMS.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

PII_PLACEHOLDERS = {
    "uan": "[INSERT YOUR UAN]",
    "aadhaar": "[INSERT YOUR AADHAAR]",
    "pan": "[INSERT YOUR PAN]",
    "phone": "[INSERT YOUR MOBILE]",
    "email": "[INSERT YOUR EMAIL]",
    "bank": "[INSERT YOUR BANK ACCOUNT]",
    "card": "[INSERT YOUR CARD NUMBER]",
    "ifsc": "[INSERT YOUR IFSC]",
}

# Labelled captures first so 12-digit UAN vs Aadhaar can be distinguished.
_LABELLED: list[tuple[str, re.Pattern[str]]] = [
    (
        "uan",
        re.compile(
            r"\b(?:UAN|U\.A\.N\.?)[:\s#\-]*([0-9]{4}[\s\-]?[0-9]{4}[\s\-]?[0-9]{4})\b",
            re.IGNORECASE,
        ),
    ),
    (
        "aadhaar",
        re.compile(
            r"\b(?:Aadhaar|Aadhar|UIDAI|UID)[:\s#\-]*"
            r"([2-9][0-9]{3}[\s\-]?[0-9]{4}[\s\-]?[0-9]{4})\b",
            re.IGNORECASE,
        ),
    ),
    (
        "pan",
        re.compile(
            r"\b(?:PAN)[:\s#\-]*([A-Z]{5}[0-9]{4}[A-Z])\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ifsc",
        re.compile(
            r"\b(?:IFSC)[:\s#\-]*([A-Z]{4}0[A-Z0-9]{6})\b",
            re.IGNORECASE,
        ),
    ),
    (
        "bank",
        re.compile(
            r"\b(?:A/?C|acct|account(?:\s+no(?:umber)?)?|bank\s+account)[:\s#\-]*([0-9]{9,18})\b",
            re.IGNORECASE,
        ),
    ),
]

# 16-digit payment cards written in 4-digit groups (spaces or hyphens). Must run
# before the 12-digit UAN/Aadhaar pattern, which would otherwise mask only the
# first three groups and leave the last 4 digits visible.
_CARD_GROUPED = re.compile(r"(?<!\d)\d{4}(?:[ \-]\d{4}){3}(?![ \-]?\d)")

_UNLABELLED: list[tuple[str, re.Pattern[str]]] = [
    ("card", _CARD_GROUPED),
    ("pan", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")),
    ("ifsc", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
    ("email", re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.IGNORECASE)),
    (
        "phone",
        re.compile(
            r"(?<!\d)(?:\+91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?!\d)"
        ),
    ),
    # Remaining 12-digit Indian ID-like numbers (UAN or Aadhaar without a label).
    ("uan", re.compile(r"(?<!\d)(?:[0-9]{4}([\s\-])[0-9]{4}\1[0-9]{4}|[0-9]{12})(?!\d)")),
    ("bank", re.compile(r"(?<!\d)[0-9]{11,18}(?!\d)")),
]


@dataclass
class RedactionResult:
    text: str
    kinds_found: list[str] = field(default_factory=list)
    count: int = 0

    @property
    def redacted(self) -> bool:
        return self.count > 0


def redact(text: str | None, *, for_llm: bool = True) -> RedactionResult:
    """Replace PII with either LLM-safe tokens or user-facing insert placeholders.

    `for_llm=True` uses `[REDACTED_UAN]` style tokens so the model never sees IDs.
    `for_llm=False` uses `[INSERT YOUR UAN]` so the user can fill the draft locally.
    """
    if not text:
        return RedactionResult(text="" if text is None else text)

    found: list[str] = []
    count = 0
    out = text

    def _sub(kind: str, pattern: re.Pattern[str], body: str) -> str:
        nonlocal count
        token = f"[REDACTED_{kind.upper()}]" if for_llm else PII_PLACEHOLDERS[kind]

        def repl(match: re.Match[str]) -> str:
            nonlocal count
            count += 1
            found.append(kind)
            return token

        return pattern.sub(repl, body)

    for kind, pattern in _LABELLED:
        out = _sub(kind, pattern, out)
    for kind, pattern in _UNLABELLED:
        out = _sub(kind, pattern, out)

    # Stable unique order for tests / metrics.
    kinds = list(dict.fromkeys(found))
    return RedactionResult(text=out, kinds_found=kinds, count=count)


def scrub_comment(comment: str | None, *, max_len: int = 500) -> str | None:
    if not comment:
        return None
    return redact(comment.strip(), for_llm=True).text[:max_len]
