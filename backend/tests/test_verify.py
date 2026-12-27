from __future__ import annotations

from datetime import date

from backend.rag.retrieve import RetrievedChunk
from backend.verify.citations import verify_citations

CHUNK = RetrievedChunk(
    id="chunk-ios-10",
    document_id="doc-ios",
    parent_chunk_id="parent-ios-10",
    section_ref="Clause 10(1)(f)",
    page_no=7,
    content="The Complainant has not received any reply within 30 days after the Regulated Entity received the complaint.",
    circular_no="RB-IOS-2026",
    title="RB-IOS 2026",
    source_url="https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf",
    effective_from=date(2026, 7, 1),
    effective_to=None,
    status="active",
    regulator="RBI",
)


def test_accepts_grounded_citation() -> None:
    result = verify_citations(
        retrieved=[CHUNK],
        proposed=[
            {
                "chunk_id": "chunk-ios-10",
                "circular_no": "RB-IOS-2026",
                "clause_ref": "Clause 10(1)(f)",
                "quote": "not received any reply within 30 days",
            }
        ],
        draft_body="I rely on RB-IOS 2026 Clause 10(1)(f).",
    )
    assert result.citations[0].source_url.endswith("SCHEME16012026_A.pdf")
    assert result.citations[0].verified


def test_strips_hallucinated_chunk_and_url() -> None:
    result = verify_citations(
        retrieved=[CHUNK],
        proposed=[
            {
                "chunk_id": "not-retrieved",
                "circular_no": "RB-IOS-2021",
                "clause_ref": "Clause 99",
                "quote": "invented",
            }
        ],
        draft_body="See RB-IOS 2021 Clause 99 at https://evil.example/fake.pdf",
    )
    assert result.stripped
    assert "evil.example" not in result.draft_body
    assert all(c.chunk_id == "chunk-ios-10" or c.verified for c in result.citations)


def test_urls_hydrated_from_corpus_not_model() -> None:
    result = verify_citations(
        retrieved=[CHUNK],
        proposed=[
            {
                "chunk_id": "chunk-ios-10",
                "circular_no": "RB-IOS-2026",
                "clause_ref": "Clause 10(1)(f)",
                "quote": "not received any reply within 30 days",
                "source_url": "https://hallucinated.example/ios.pdf",
            }
        ],
        draft_body="RB-IOS 2026 Clause 10(1)(f)",
    )
    assert result.citations[0].source_url == CHUNK.source_url
