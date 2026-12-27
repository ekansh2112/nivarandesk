"""Load curated seed JSON into PreparedChunk / RetrievedChunk structures."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from backend.rag.retrieve import RetrievedChunk

from ingest.chunker import PreparedChunk, RawSection, sections_to_chunks, sha256_text
from ingest.seed_data import all_seed_documents

ROOT = Path(__file__).resolve().parent.parent
SEED_DIR = ROOT / "corpus" / "seed"


def seed_dir() -> Path:
    return SEED_DIR


def write_seed_json(target: Path | None = None) -> list[Path]:
    """Materialise corpus/seed/{epfo,rbi}/*.json from seed_data.py."""
    target = target or SEED_DIR
    written: list[Path] = []
    for doc in all_seed_documents():
        sub = "epfo" if doc["regulator"] == "EPFO" else "rbi"
        folder = target / sub
        folder.mkdir(parents=True, exist_ok=True)
        slug = (
            doc["circular_no"].lower().replace(" ", "-").replace("/", "-") + ".json"
        )
        path = folder / slug
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(path)
    manifest = {
        "documents": len(written),
        "note": "Curated seed corpus. Every source_url is an official .gov.in / .org.in page.",
    }
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return written


def read_seed_documents(folder: Path | None = None) -> list[dict[str, Any]]:
    folder = folder or SEED_DIR
    if not folder.exists():
        return all_seed_documents()
    docs: list[dict[str, Any]] = []
    for path in sorted(folder.rglob("*.json")):
        if path.name == "manifest.json":
            continue
        docs.append(json.loads(path.read_text(encoding="utf-8")))
    return docs or all_seed_documents()


def document_sha256(doc: dict[str, Any]) -> str:
    payload = json.dumps(
        {k: doc[k] for k in ("regulator", "circular_no", "source_url", "sections") if k in doc},
        sort_keys=True,
        ensure_ascii=False,
    )
    return sha256_text(payload)


def prepared_from_doc(doc: dict[str, Any]) -> list[PreparedChunk]:
    sections = [
        RawSection(
            section_ref=s["section_ref"],
            content=s["content"],
            page_no=s.get("page_no"),
            children=[
                RawSection(
                    section_ref=c.get("section_ref") or s["section_ref"],
                    content=c["content"],
                    page_no=c.get("page_no"),
                )
                for c in (s.get("children") or [])
            ],
        )
        for s in doc["sections"]
    ]
    return sections_to_chunks(
        sections,
        regulator=doc["regulator"],
        circular_no=doc["circular_no"],
        status=doc["status"],
        effective_from=doc["effective_from"],
    )


def load_seed_chunks(folder: Path | None = None) -> list[RetrievedChunk]:
    """In-memory chunks for local / CI when Neon is not configured."""
    chunks: list[RetrievedChunk] = []
    for doc in read_seed_documents(folder):
        prepared = prepared_from_doc(doc)
        parents = {p.key: p for p in prepared if p.role == "parent"}
        doc_id = document_sha256(doc)[:32]
        # Stable UUIDs derived from keys so tests can assert identity.
        id_map = {p.key: _uuid5(p.key) for p in prepared}
        for item in prepared:
            parent_id = id_map[item.parent_key] if item.parent_key else None
            chunks.append(
                RetrievedChunk(
                    id=id_map[item.key],
                    document_id=_uuid5(doc_id),
                    parent_chunk_id=parent_id,
                    section_ref=item.section_ref,
                    page_no=item.page_no,
                    content=item.content,
                    circular_no=doc["circular_no"],
                    title=doc["title"],
                    source_url=doc["source_url"],
                    effective_from=date.fromisoformat(doc["effective_from"]),
                    effective_to=(
                        date.fromisoformat(doc["effective_to"]) if doc.get("effective_to") else None
                    ),
                    status=doc["status"],
                    regulator=doc["regulator"],
                )
            )
        _ = parents
    return chunks


def _uuid5(name: str) -> str:
    import uuid

    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"nivarandesk:{name}"))
