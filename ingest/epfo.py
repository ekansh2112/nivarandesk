"""EPFO live lane: scrape epfindia.gov.in/circulars/, SHA-256 dedupe, PDF extract/OCR."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from urllib.parse import urljoin

import httpx

log = logging.getLogger("nivarandesk.ingest.epfo")

CIRCULARS_URL = "https://www.epfindia.gov.in/circulars/"
MEMBER_HINTS = (
    "claim",
    "kyc",
    "joint declaration",
    "uan",
    "form 19",
    "form 10c",
    "form 31",
    "form 13",
    "transfer",
    "pension",
    "eps",
    "grievance",
    "citizen",
    "withdrawal",
    "settlement",
    "aadhaar",
    "aadhar",
)
SKIP_HINTS = ("seniority", "hr matter", "budget estimate", "cadre", "deputation")
PDF_HREF = re.compile(r'href=["\']([^"\']+\.pdf)["\']', re.IGNORECASE)


def filter_member_relevant(title: str) -> bool:
    t = title.lower()
    if any(s in t for s in SKIP_HINTS):
        return False
    return any(h in t for h in MEMBER_HINTS)


async def list_circular_pdfs(client: httpx.AsyncClient, url: str = CIRCULARS_URL) -> list[str]:
    resp = await client.get(url, follow_redirects=True, timeout=45.0)
    resp.raise_for_status()
    found: list[str] = []
    for match in PDF_HREF.finditer(resp.text):
        href = match.group(1)
        found.append(urljoin(str(resp.url), href))
    # Unique, stable order.
    return list(dict.fromkeys(found))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def download_pdf(client: httpx.AsyncClient, url: str, dest_dir: Path) -> Path | None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(url.encode()).hexdigest()[:16] + ".pdf"
    path = dest_dir / name
    try:
        resp = await client.get(url, follow_redirects=True, timeout=60.0)
        resp.raise_for_status()
        if "pdf" not in (resp.headers.get("content-type") or "").lower() and not url.lower().endswith(
            ".pdf"
        ):
            return None
        path.write_bytes(resp.content)
        return path
    except httpx.HTTPError as exc:
        log.warning("download failed %s: %s", url, exc)
        return None
