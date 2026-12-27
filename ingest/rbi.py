"""RBI live lane: scrape rbi.org.in HTML. PDF-only schemes live in corpus/rbi/."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import httpx

log = logging.getLogger("nivarandesk.ingest.rbi")

HTML_SOURCES = [
    {
        "circular_no": "RB-IOS-2026-FAQ",
        "title": "RB-IOS 2026 FAQs",
        "url": "https://m.rbi.org.in/commonperson/English/Scripts/FAQs.aspx?Id=3407",
        "effective_from": "2026-07-01",
        "status": "active",
    },
    {
        "circular_no": "RBI-MASTER-DIRECTIONS-INDEX",
        "title": "RBI Master Directions index",
        "url": "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx",
        "effective_from": "2023-01-01",
        "status": "active",
    },
    {
        "circular_no": "RBI-NOTIFICATIONS-INDEX",
        "title": "RBI Notifications",
        "url": "https://www.rbi.org.in/Scripts/NotificationUser.aspx",
        "effective_from": "2023-01-01",
        "status": "active",
    },
]


def html_to_text(html: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text("\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


async def fetch_html(client: httpx.AsyncClient, url: str) -> str:
    resp = await client.get(url, follow_redirects=True, timeout=45.0)
    resp.raise_for_status()
    return html_to_text(resp.text)


def local_pdfs(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(folder.glob("*.pdf"))
