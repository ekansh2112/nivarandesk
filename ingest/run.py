"""CLI: python -m ingest.run --mode seed|live

seed: load curated corpus/seed JSON into Neon (Gemini 768-d embeddings when keyed).
live: scrape EPFO circulars + RBI HTML, OCR scanned PDFs, then upsert.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

from ingest.chunker import RawSection, sections_to_chunks, sha256_text
from ingest.loader import document_sha256, prepared_from_doc, read_seed_documents, write_seed_json
from ingest.ocr import ocr_pdf

log = logging.getLogger("nivarandesk.ingest")
ROOT = Path(__file__).resolve().parent.parent


def _database_url() -> str | None:
    return os.environ.get("DATABASE_URL")


async def upsert_document(
    conn: Any,
    doc: dict[str, Any],
    chunks: list[Any],
    embeddings: list[list[float] | None],
) -> str:
    sha = document_sha256(doc) if "sections" in doc else sha256_text(doc.get("title", ""), doc.get("body", ""))
    existing = await conn.fetchval("SELECT id FROM documents WHERE sha256 = $1", sha)
    if existing:
        await conn.execute("DELETE FROM chunks WHERE document_id = $1", existing)
        doc_id = existing
        await conn.execute(
            """
            UPDATE documents SET
              circular_no = $2, title = $3, source_url = $4, effective_from = $5,
              effective_to = $6, status = $7, ocr_used = $8, ingested_at = now()
            WHERE id = $1
            """,
            doc_id,
            doc["circular_no"],
            doc["title"],
            doc["source_url"],
            date.fromisoformat(doc["effective_from"]),
            date.fromisoformat(doc["effective_to"]) if doc.get("effective_to") else None,
            doc["status"],
            bool(doc.get("ocr_used")),
        )
    else:
        doc_id = await conn.fetchval(
            """
            INSERT INTO documents (
              regulator, circular_no, title, source_url, effective_from, effective_to,
              status, sha256, ocr_used
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
            RETURNING id
            """,
            doc["regulator"],
            doc["circular_no"],
            doc["title"],
            doc["source_url"],
            date.fromisoformat(doc["effective_from"]),
            date.fromisoformat(doc["effective_to"]) if doc.get("effective_to") else None,
            doc["status"],
            sha,
            bool(doc.get("ocr_used")),
        )

    parent_ids: dict[str, Any] = {}
    for item, emb in zip(chunks, embeddings, strict=False):
        if item.role != "parent":
            continue
        cid = await conn.fetchval(
            """
            INSERT INTO chunks (document_id, parent_chunk_id, section_ref, page_no, content, embedding)
            VALUES ($1, NULL, $2, $3, $4, $5::vector)
            RETURNING id
            """,
            doc_id,
            item.section_ref,
            item.page_no,
            item.content,
            _vec(emb),
        )
        parent_ids[item.key] = cid
    for item, emb in zip(chunks, embeddings, strict=False):
        if item.role != "child":
            continue
        await conn.execute(
            """
            INSERT INTO chunks (document_id, parent_chunk_id, section_ref, page_no, content, embedding)
            VALUES ($1, $2, $3, $4, $5, $6::vector)
            """,
            doc_id,
            parent_ids.get(item.parent_key),
            item.section_ref,
            item.page_no,
            item.content,
            _vec(emb),
        )
    return str(doc_id)


def _vec(emb: list[float] | None) -> str | None:
    if not emb:
        return None
    return "[" + ",".join(f"{x:.8f}" for x in emb) + "]"


async def embed_or_none(texts: list[str]) -> list[list[float] | None]:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        log.warning("GEMINI_API_KEY unset — inserting chunks without embeddings")
        return [None] * len(texts)
    from backend.config import Settings
    from backend.rag.embed import embed_texts

    settings = Settings()
    try:
        vectors = await embed_texts(texts, settings, task_type="RETRIEVAL_DOCUMENT")
        return list(vectors)
    except Exception as exc:  # noqa: BLE001
        log.warning("embedding failed: %s", exc)
        return [None] * len(texts)


async def run_seed(*, skip_embed: bool = False) -> int:
    write_seed_json()
    docs = read_seed_documents()
    url = _database_url()
    if not url:
        log.info("No DATABASE_URL — wrote %s seed JSON files only.", len(docs))
        return 0
    import asyncpg

    pool = await asyncpg.create_pool(url, min_size=1, max_size=2)
    inserted = 0
    try:
        async with pool.acquire() as conn:
            for doc in docs:
                prepared = prepared_from_doc(doc)
                texts = [p.content for p in prepared]
                embeddings: list[list[float] | None]
                if skip_embed:
                    embeddings = [None] * len(prepared)
                else:
                    embeddings = await embed_or_none(texts)
                await upsert_document(conn, doc, prepared, embeddings)
                inserted += 1
                log.info("upserted %s (%s chunks)", doc["circular_no"], len(prepared))
    finally:
        await pool.close()
    log.info("seed complete: %s documents", inserted)
    return inserted


async def run_live() -> int:
    """Scrape EPFO PDFs + RBI HTML. Heavy work; designed for GitHub Actions, not Render."""
    write_seed_json()
    import httpx

    from ingest.epfo import CIRCULARS_URL, download_pdf, list_circular_pdfs, sha256_bytes
    from ingest.rbi import HTML_SOURCES, fetch_html

    dest = ROOT / "corpus" / ".download"
    dest.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "NivaranDeskIngest/0.2 (+https://nivarandesk.pages.dev)"}
    count = 0
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        try:
            pdfs = await list_circular_pdfs(client, CIRCULARS_URL)
            log.info("EPFO circular PDF links: %s", len(pdfs))
            for url in pdfs[:40]:
                path = await download_pdf(client, url, dest)
                if path is None:
                    continue
                digest = sha256_bytes(path.read_bytes())
                text, ocr_used, low = ocr_pdf(
                    path,
                    gemini_api_key=os.environ.get("GEMINI_API_KEY"),
                    gemini_model=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
                )
                log.info(
                    "EPFO %s sha=%s chars=%s ocr=%s low_conf=%s",
                    url,
                    digest[:12],
                    len(text),
                    ocr_used,
                    low,
                )
                count += 1
        except Exception as exc:  # noqa: BLE001
            log.warning("EPFO scrape skipped: %s", exc)

        for src in HTML_SOURCES:
            try:
                text = await fetch_html(client, src["url"])
                log.info("RBI HTML %s chars=%s", src["circular_no"], len(text))
                if _database_url() and text:
                    sections = [
                        {
                            "section_ref": "body",
                            "content": text[:12000],
                            "page_no": 1,
                        }
                    ]
                    doc = {
                        **src,
                        "regulator": "RBI",
                        "source_url": src["url"],
                        "effective_to": None,
                        "ocr_used": False,
                        "sections": sections,
                    }
                    prepared = sections_to_chunks(
                        [RawSection(section_ref="body", content=text[:12000], page_no=1)],
                        regulator="RBI",
                        circular_no=src["circular_no"],
                        status=src["status"],
                        effective_from=src["effective_from"],
                    )
                    embeddings = await embed_or_none([p.content for p in prepared])
                    import asyncpg

                    pool = await asyncpg.create_pool(_database_url(), min_size=1, max_size=2)
                    try:
                        async with pool.acquire() as conn:
                            await upsert_document(conn, doc, prepared, embeddings)
                    finally:
                        await pool.close()
                count += 1
            except Exception as exc:  # noqa: BLE001
                log.warning("RBI fetch skipped %s: %s", src["url"], exc)

    # Always also seed the curated corpus (includes superseded 2021 docs).
    await run_seed()
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ingest.run")
    parser.add_argument("--mode", choices=("seed", "live"), default="seed")
    parser.add_argument("--skip-embed", action="store_true")
    parser.add_argument("--write-json-only", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.write_json_only:
        paths = write_seed_json()
        print(f"wrote {len(paths)} seed files")
        return 0
    if args.mode == "seed":
        return asyncio.run(run_seed(skip_embed=args.skip_embed))
    return asyncio.run(run_live())


if __name__ == "__main__":
    sys.exit(main() or 0)
