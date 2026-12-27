from __future__ import annotations

from ingest.chunker import RawSection, sections_to_chunks
from ingest.epfo import filter_member_relevant
from ingest.loader import load_seed_chunks, read_seed_documents
from ingest.ocr import needs_ocr
from ingest.seed_data import SEED_DOCUMENTS


def test_seed_documents_have_official_urls_and_status() -> None:
    assert len(SEED_DOCUMENTS) >= 12
    statuses = {d["status"] for d in SEED_DOCUMENTS}
    assert "superseded" in statuses
    assert "active" in statuses
    superseded = [d for d in SEED_DOCUMENTS if d["status"] == "superseded"]
    assert any(d["circular_no"].startswith("RB-IOS-2021") for d in superseded)
    for doc in SEED_DOCUMENTS:
        assert doc["source_url"].startswith("http")
        assert ".gov.in" in doc["source_url"] or ".org.in" in doc["source_url"]
        assert doc["effective_from"]
        assert doc["circular_no"]
        assert doc["sections"]


def test_parent_child_chunking() -> None:
    chunks = sections_to_chunks(
        [
            RawSection(
                section_ref="Clause 14",
                content="Parent clause.\n\n(8) closure grounds " + ("word " * 200),
            )
        ],
        regulator="RBI",
        circular_no="RB-IOS-2026",
        status="active",
        effective_from="2026-07-01",
    )
    roles = {c.role for c in chunks}
    assert "parent" in roles and "child" in roles
    child = next(c for c in chunks if c.role == "child")
    assert child.parent_key
    assert "RB-IOS-2026" in child.header


def test_load_seed_chunks_roundtrip() -> None:
    docs = read_seed_documents()
    chunks = load_seed_chunks()
    assert docs
    assert len(chunks) > len(docs)
    assert any(c.circular_no == "RB-IOS-2026" for c in chunks)


def test_ocr_threshold() -> None:
    assert needs_ocr(20)
    assert not needs_ocr(100)
    assert not needs_ocr(500)


def test_member_filter_skips_hr() -> None:
    assert not filter_member_relevant("Seniority list of commissioners")
    assert filter_member_relevant("Joint Declaration SOP for KYC")
