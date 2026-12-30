"""Gemini generateContent via httpx. Token usage is settled against the spend ledger."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from backend.budget.ledger import BudgetExceeded, BudgetStore
from backend.config import Settings

logger = logging.getLogger(__name__)

# Transient upstream failures worth retrying (Gemini 503 'high demand', 429, gateway errors).
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = (1.0, 2.5)

_KEY_QS = re.compile(r"([?&](?:key|api_key|access_token)=)[^&\s'\"\]]+", re.I)


_KEY_REJECTED_MARKERS = (
    "api key not valid",
    "api_key_invalid",
    "api key expired",
    "api_key_expired",
    "api_key_service_blocked",
    "permission_denied",
)


def key_rejected(status: int, text: str) -> bool:
    """True when the upstream refused the API key itself, not the request."""
    if status in (401, 403):
        return True
    low = (text or "").lower()
    return status == 400 and any(m in low for m in _KEY_REJECTED_MARKERS)


def safe_error_detail(exc: BaseException, secret: str | Sequence[str] | None = None) -> str:
    """Exception text safe for logs: strips request URLs (which may carry ?key=) and any API key."""
    secrets = [secret] if isinstance(secret, str) else list(secret or [])

    def scrub(text: str) -> str:
        text = re.sub(r"for url '[^']*'", "for url '[omitted]'", text)
        text = _KEY_QS.sub(r"\1[redacted]", text)
        # Longest first, so a key that prefixes another cannot leave a suffix behind.
        for value in sorted(secrets, key=len, reverse=True):
            if value:
                text = text.replace(value, "[redacted]")
        return text

    parts: list[str] = []
    resp = getattr(exc, "response", None)
    if resp is not None:
        try:
            parts.append(f"http_status={resp.status_code}")
            # Scrub before truncating, so a key cut at the limit cannot leak.
            parts.append("body=" + scrub(resp.text or "")[:600].replace("\n", " "))
        except Exception:
            pass
    parts.append(scrub(str(exc))[:600])
    cause = exc.__cause__ or exc.__context__
    if cause is not None and cause is not exc:
        parts.append(f"cause={type(cause).__name__}: {scrub(str(cause))[:300]}")
    return " | ".join(parts)


# Worst-case reservation for a full pack (input 6k + output 2.2k, plus one retry).
PACK_RESERVE_IN = 12_000
PACK_RESERVE_OUT = 4_400
FOLLOWUP_RESERVE_IN = 4_000
FOLLOWUP_RESERVE_OUT = 800
RERANK_RESERVE_IN = 6_000
RERANK_RESERVE_OUT = 200


@dataclass
class GeminiResult:
    text: str
    input_tokens: int
    output_tokens: int
    cost_inr: float
    raw: dict[str, Any]
    provider: str | None = None


class GeminiClient:
    def __init__(
        self,
        settings: Settings,
        budget: BudgetStore,
        *,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self.budget = budget
        self._http = http

    @property
    def enabled(self) -> bool:
        return bool(self.settings.gemini_api_key)

    async def _post_with_retry(
        self, http: httpx.AsyncClient, url: str, payload: dict[str, Any], endpoint: str
    ) -> httpx.Response:
        """POST to Gemini, retrying transient 429/5xx and network errors with short backoff."""
        headers = {"x-goog-api-key": self.settings.gemini_api_key}
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                resp = await http.post(url, headers=headers, json=payload)
            except httpx.TransportError as exc:
                if attempt >= MAX_ATTEMPTS:
                    raise
                logger.warning(
                    "Gemini transient network error: %s: %s (endpoint=%s attempt=%d/%d)",
                    type(exc).__name__,
                    safe_error_detail(exc, self.settings.gemini_api_key),
                    endpoint,
                    attempt,
                    MAX_ATTEMPTS,
                )
            else:
                if resp.status_code not in RETRYABLE_STATUS or attempt >= MAX_ATTEMPTS:
                    return resp
                logger.warning(
                    "Gemini transient HTTP %d (endpoint=%s attempt=%d/%d); retrying",
                    resp.status_code,
                    endpoint,
                    attempt,
                    MAX_ATTEMPTS,
                )
            await asyncio.sleep(RETRY_BACKOFF_SECONDS[min(attempt - 1, len(RETRY_BACKOFF_SECONDS) - 1)])
        raise RuntimeError("unreachable")

    async def generate(
        self,
        *,
        endpoint: str,
        system: str,
        user: str,
        max_output_tokens: int,
        reserve_in: int,
        reserve_out: int,
        temperature: float = 0.2,
        response_schema: dict | None = None,
    ) -> GeminiResult:
        if not self.enabled:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        reserve_cost = self.settings.token_cost_inr(reserve_in, reserve_out)
        rid = await self.budget.reserve(
            endpoint=endpoint, model=self.settings.gemini_model, cost_inr=reserve_cost
        )
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent"
        )
        gen: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        }
        if response_schema is not None:
            gen["responseMimeType"] = "application/json"
            gen["responseSchema"] = response_schema
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": gen,
        }
        own = self._http is None
        http = self._http or httpx.AsyncClient(timeout=60.0)
        try:
            # Header auth keeps the API key out of the request URL (and out of any
            # URL that httpx or proxies might include in error messages).
            resp = await self._post_with_retry(http, url, payload, endpoint)
            resp.raise_for_status()
            body = resp.json()
            text = _first_text(body)
            usage = body.get("usageMetadata") or {}
            inp = int(usage.get("promptTokenCount") or 0)
            out = int(usage.get("candidatesTokenCount") or usage.get("totalTokenCount") or 0)
            cost = self.settings.token_cost_inr(inp, out)
            await self.budget.settle(rid, input_tokens=inp, output_tokens=out, cost_inr=cost)
            return GeminiResult(text=text, input_tokens=inp, output_tokens=out, cost_inr=cost, raw=body)
        except BudgetExceeded:
            raise
        except Exception as exc:
            await self.budget.release(rid)
            logger.warning(
                "Gemini call failed: %s: %s (endpoint=%s model=%s)",
                type(exc).__name__,
                safe_error_detail(exc, self.settings.gemini_api_key),
                endpoint,
                self.settings.gemini_model,
            )
            raise
        finally:
            if own:
                await http.aclose()


def _first_text(body: dict) -> str:
    cands = body.get("candidates") or []
    if not cands:
        return ""
    parts = cands[0].get("content", {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts)


def _escape_control_chars_in_strings(raw: str) -> str:
    """Escape raw newlines/tabs/control chars inside JSON string literals."""
    out: list[str] = []
    in_string = False
    escaped = False
    for ch in raw:
        if in_string:
            if escaped:
                out.append(ch)
                escaped = False
            elif ch == "\\":
                out.append(ch)
                escaped = True
            elif ch == '"':
                out.append(ch)
                in_string = False
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\t":
                out.append("\\t")
            elif ord(ch) < 0x20:
                out.append(f"\\u{ord(ch):04x}")
            else:
                out.append(ch)
        else:
            if ch == '"':
                in_string = True
            out.append(ch)
    return "".join(out)


def _strip_markdown_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].lstrip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _extract_balanced_object(text: str) -> str | None:
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]
    end = text.rfind("}")
    return text[start : end + 1] if end > start else None


def parse_json_object(text: str) -> dict:
    """Parse a JSON object defensively (strips fences, repairs raw newlines, handles trailing prose)."""
    if not text:
        return {}
    cleaned = _strip_markdown_fences(text)
    candidates = [cleaned]
    extracted = _extract_balanced_object(cleaned)
    if extracted and extracted != cleaned:
        candidates.append(extracted)
    for cand in candidates:
        for attempt in (cand, _escape_control_chars_in_strings(cand)):
            try:
                data = json.loads(attempt)
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                continue
    return {}
