"""Scanned-PDF detection and OCR. Runs offline (CI / laptop), never on Render.

chars_per_page < 100 → pdftoppm + Gemini Vision, Tesseract fallback.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("nivarandesk.ocr")

CHARS_PER_PAGE_THRESHOLD = 100


def extract_digital_text(pdf_path: Path) -> tuple[str, int, float]:
    """Return (text, page_count, chars_per_page). Prefers pdftotext, else PyMuPDF."""
    text = ""
    pages = 1
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run(
            [pdftotext, "-layout", str(pdf_path), "-"],
            check=False,
            capture_output=True,
            text=True,
        )
        text = proc.stdout or ""
        info = subprocess.run(
            ["pdfinfo", str(pdf_path)], check=False, capture_output=True, text=True
        )
        for line in (info.stdout or "").splitlines():
            if line.lower().startswith("pages:"):
                try:
                    pages = int(line.split(":")[1].strip())
                except ValueError:
                    pages = max(1, text.count("\f") or 1)
                break
    else:
        try:
            import fitz  # PyMuPDF
        except ImportError:
            return "", 1, 0.0
        doc = fitz.open(pdf_path)
        pages = doc.page_count or 1
        text = "\n".join(page.get_text() for page in doc)
        doc.close()
    cpp = len(text) / max(pages, 1)
    return text, pages, cpp


def needs_ocr(chars_per_page: float) -> bool:
    return chars_per_page < CHARS_PER_PAGE_THRESHOLD


def ocr_pdf(
    pdf_path: Path,
    *,
    gemini_api_key: str | None = None,
    gemini_model: str = "gemini-3.5-flash-lite",
) -> tuple[str, bool, list[int]]:
    """Return (text, ocr_used, low_confidence_pages)."""
    text, pages, cpp = extract_digital_text(pdf_path)
    if not needs_ocr(cpp):
        return text, False, []
    log.info("Scanned PDF detected (%s chars/page) — routing to OCR: %s", f"{cpp:.1f}", pdf_path)
    rendered = _render_pages(pdf_path)
    if not rendered:
        tess = _tesseract_pdf(pdf_path)
        return tess or text, True, list(range(1, pages + 1))

    parts: list[str] = []
    low: list[int] = []
    for i, png in enumerate(rendered, start=1):
        page_text = ""
        if gemini_api_key:
            page_text = _gemini_vision(png, gemini_api_key, gemini_model)
        if len(page_text.strip()) < 40:
            tess = _tesseract_image(png)
            page_text = tess or page_text
            if len(page_text.strip()) < 40:
                low.append(i)
        parts.append(page_text)
    return "\n\n".join(parts), True, low


def _render_pages(pdf_path: Path) -> list[Path]:
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        return []
    tmp = Path(tempfile.mkdtemp(prefix="nd-ocr-"))
    subprocess.run(
        [pdftoppm, "-png", "-r", "200", str(pdf_path), str(tmp / "page")],
        check=False,
        capture_output=True,
    )
    return sorted(tmp.glob("page*.png"))


def _gemini_vision(png: Path, api_key: str, model: str) -> str:
    import base64

    import httpx

    b64 = base64.b64encode(png.read_bytes()).decode("ascii")
    prompt = (
        "Transcribe this official Indian government circular page VERBATIM. "
        "Preserve circular number, date, subject, clause/paragraph numbering and tables. "
        "Do not summarise. Return plain text only."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": prompt},
                    {"inlineData": {"mimeType": "image/png", "data": b64}},
                ],
            }
        ],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 4096},
    }
    try:
        resp = httpx.post(url, params={"key": api_key}, json=payload, timeout=90.0)
        resp.raise_for_status()
        cands = resp.json().get("candidates") or []
        if not cands:
            return ""
        parts = cands[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts)
    except Exception as exc:  # noqa: BLE001
        log.warning("Gemini Vision OCR failed: %s", exc)
        return ""


def _tesseract_image(png: Path) -> str:
    if not shutil.which("tesseract"):
        return ""
    proc = subprocess.run(
        ["tesseract", str(png), "stdout", "-l", "eng"],
        check=False,
        capture_output=True,
        text=True,
    )
    return proc.stdout or ""


def _tesseract_pdf(pdf_path: Path) -> str:
    rendered = _render_pages(pdf_path)
    if not rendered:
        return ""
    return "\n\n".join(_tesseract_image(p) for p in rendered)
