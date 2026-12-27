"""Parent-clause assembly so provisos are never cut off. Cap ~4,500 tokens."""

from __future__ import annotations

from backend.rag.retrieve import Corpus, RetrievedChunk

MAX_CHARS = 18_000  # ~4,500 tokens


async def assemble_parent_context(
    corpus: Corpus,
    children: list[RetrievedChunk],
    *,
    top_n: int = 5,
) -> list[RetrievedChunk]:
    seen: set[str] = set()
    assembled: list[RetrievedChunk] = []
    parent_ids = [c.parent_chunk_id for c in children if c.parent_chunk_id]
    parents = {p.id: p for p in await corpus.get_parents(parent_ids)} if parent_ids else {}

    for child in children:
        key = child.parent_chunk_id or child.id
        if key in seen:
            continue
        seen.add(key)
        parent = parents.get(key) if child.parent_chunk_id else None
        chosen = parent or child
        chosen.score = child.score
        chosen.header = chosen.contextual_header()
        assembled.append(chosen)
        if len(assembled) >= top_n:
            break

    total = 0
    capped: list[RetrievedChunk] = []
    for chunk in assembled:
        piece = len(chunk.content) + len(chunk.header)
        if total + piece > MAX_CHARS and capped:
            break
        capped.append(chunk)
        total += piece
    return capped


def format_context(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for i, chunk in enumerate(chunks, start=1):
        blocks.append(
            f"<source index=\"{i}\" chunk_id=\"{chunk.id}\" circular_no=\"{chunk.circular_no}\" "
            f"section_ref=\"{chunk.section_ref or ''}\" source_url=\"{chunk.source_url}\">\n"
            f"{chunk.header}\n{chunk.content}\n</source>"
        )
    return "\n\n".join(blocks)
