"""Clause-aware parent-child chunker with contextual headers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

CLAUSE_SPLIT = re.compile(
    r"(?=(?:^|\n)(?:Chapter\s+[IVXLC0-9]+|Clause\s+\d+|Para(?:graph)?\s+\d+"
    r"|Section\s+\d+|Q\.\s*\d+|FAQ\s+\d+|Article\s+\d+|Annex(?:ure)?\s+\w+))",
    re.IGNORECASE,
)


@dataclass
class RawSection:
    section_ref: str
    content: str
    page_no: int | None = None
    children: list[RawSection] = field(default_factory=list)


@dataclass
class PreparedChunk:
    role: str  # parent | child
    section_ref: str
    content: str
    page_no: int | None
    header: str
    parent_key: str | None
    key: str


def sha256_text(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
    return h.hexdigest()


def contextual_header(
    *,
    regulator: str,
    circular_no: str,
    status: str,
    effective_from: str,
    section_ref: str,
) -> str:
    return (
        f"[Regulator: {regulator} | Doc: {circular_no} | Status: {status.upper()} | "
        f"Effective: {effective_from} | Path: {section_ref}]"
    )


def split_clauses(text: str) -> list[str]:
    parts = [p.strip() for p in CLAUSE_SPLIT.split(text) if p and p.strip()]
    return parts or [text.strip()]


def sections_to_chunks(
    sections: list[RawSection],
    *,
    regulator: str,
    circular_no: str,
    status: str,
    effective_from: str,
) -> list[PreparedChunk]:
    out: list[PreparedChunk] = []
    for i, section in enumerate(sections):
        parent_key = f"{circular_no}:p:{i}"
        header = contextual_header(
            regulator=regulator,
            circular_no=circular_no,
            status=status,
            effective_from=effective_from,
            section_ref=section.section_ref,
        )
        parent_body = f"{header}\n{section.content}".strip()
        out.append(
            PreparedChunk(
                role="parent",
                section_ref=section.section_ref,
                content=parent_body,
                page_no=section.page_no,
                header=header,
                parent_key=None,
                key=parent_key,
            )
        )
        kids = section.children or _auto_children(section)
        if not kids:
            # Embed a child that points at the parent so retrieval still works.
            kids = [
                RawSection(
                    section_ref=section.section_ref,
                    content=section.content[:1200],
                    page_no=section.page_no,
                )
            ]
        for j, child in enumerate(kids):
            child_ref = child.section_ref or f"{section.section_ref}.{j + 1}"
            child_header = contextual_header(
                regulator=regulator,
                circular_no=circular_no,
                status=status,
                effective_from=effective_from,
                section_ref=child_ref,
            )
            out.append(
                PreparedChunk(
                    role="child",
                    section_ref=child_ref,
                    content=f"{child_header}\n{child.content}".strip(),
                    page_no=child.page_no or section.page_no,
                    header=child_header,
                    parent_key=parent_key,
                    key=f"{circular_no}:c:{i}:{j}",
                )
            )
    return out


def _auto_children(section: RawSection) -> list[RawSection]:
    text = section.content.strip()
    if len(text) < 500:
        return [
            RawSection(
                section_ref=section.section_ref, content=text, page_no=section.page_no
            )
        ]
    pieces = re.split(r"\n{2,}", text)
    children: list[RawSection] = []
    buf = ""
    idx = 1
    for piece in pieces:
        if len(buf) + len(piece) > 900 and buf:
            children.append(
                RawSection(
                    section_ref=f"{section.section_ref} ({idx})",
                    content=buf.strip(),
                    page_no=section.page_no,
                )
            )
            buf = piece
            idx += 1
        else:
            buf = f"{buf}\n\n{piece}".strip()
    if buf:
        children.append(
            RawSection(
                section_ref=f"{section.section_ref} ({idx})",
                content=buf.strip(),
                page_no=section.page_no,
            )
        )
    return children
