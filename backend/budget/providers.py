"""Zero-cost drafting provider chain.

Order: GEMINI_DRAFT_KEY_1 -> GEMINI_DRAFT_KEY_2 -> TriStack ``nova-lite`` (last resort).
If no draft keys are configured, GEMINI_API_KEY is used as the single Gemini drafting key
(backwards compatibility). GEMINI_API_KEY otherwise stays reserved for embeddings.

A provider that answers 429 / quota / resource-exhausted is put on a short cooldown so it is
not hammered. Logs record only the provider label, never a key.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx

from backend.budget.gemini import (
    GeminiResult,
    _first_text,
    safe_error_detail,
)
from backend.budget.ledger import BudgetExceeded, BudgetStore
from backend.config import Settings

logger = logging.getLogger(__name__)

TRISTACK_URL = "https://api.tristack.tech/v1/manifold/messages"
TRISTACK_MIN_MAX_TOKENS = 4000
TRANSIENT_RETRY_DELAY_SECONDS = 1.5
PROVIDER_GEMINI_1 = "gemini_draft_1"
PROVIDER_GEMINI_2 = "gemini_draft_2"
PROVIDER_TRISTACK = "tristack_nova_lite"

_QUOTA_MARKERS = ("resource_exhausted", "quota", "rate limit", "rate_limit", "too many requests")

# Generic output-format instruction for providers without an enforced response schema.
JSON_OUTPUT_INSTRUCTION = (
    "\n\nOUTPUT FORMAT: Respond with ONLY one valid JSON object (no markdown fences, no "
    "commentary) with exactly these keys: \"diagnosis\" (string), \"citations\" (array of "
    "objects with \"chunk_id\", \"circular_no\", \"clause_ref\", \"quote\"), \"draft_body\" "
    "(string), \"evidence_checklist\" (array of strings), \"escalation_ladder\" (array of "
    "strings), \"rti_draft\" (string). Escape newlines inside JSON strings as \\n."
)


class ProvidersExhausted(RuntimeError):
    """Every configured drafting provider failed or is cooling down."""


@dataclass(frozen=True)
class Provider:
    label: str
    kind: str  # "gemini" | "tristack"
    key: str
    model: str


def build_providers(settings: Settings) -> list[Provider]:
    providers: list[Provider] = []
    k1 = (settings.gemini_draft_key_1 or "").strip()
    k2 = (settings.gemini_draft_key_2 or "").strip()
    if not k1 and not k2 and settings.gemini_api_key:
        k1 = settings.gemini_api_key.strip()
    if k1:
        providers.append(Provider(PROVIDER_GEMINI_1, "gemini", k1, settings.gemini_model))
    if k2 and k2 != k1:
        providers.append(Provider(PROVIDER_GEMINI_2, "gemini", k2, settings.gemini_model))
    if settings.tristack_api_key:
        label = (
            PROVIDER_TRISTACK
            if settings.tristack_model == "nova-lite"
            else f"tristack_{settings.tristack_model.replace('-', '_')}"
        )
        providers.append(Provider(label, "tristack", settings.tristack_api_key.strip(), settings.tristack_model))
    return providers


def _quota_text(text: str) -> bool:
    low = (text or "").lower()
    return any(m in low for m in _QUOTA_MARKERS)


def tristack_text(body: dict[str, Any]) -> str:
    """Join text blocks from an Anthropic-style TriStack response."""
    content = body.get("content")
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content or []:
        if isinstance(block, dict) and block.get("type", "text") == "text":
            parts.append(str(block.get("text") or ""))
    return "".join(parts)


def tristack_payload(
    *,
    model: str,
    system: str,
    user: str,
    max_output_tokens: int,
    temperature: float,
) -> dict[str, Any]:
    return {
        "model": model,
        "max_tokens": max(TRISTACK_MIN_MAX_TOKENS, int(max_output_tokens)),
        "temperature": temperature,
        "system": system + JSON_OUTPUT_INSTRUCTION,
        "messages": [{"role": "user", "content": user}],
    }


class DraftingChain:
    """Drop-in replacement for GeminiClient exposing ``generate`` and ``enabled``."""

    def __init__(
        self,
        settings: Settings,
        budget: BudgetStore,
        *,
        http: httpx.AsyncClient | None = None,
        clock=time.monotonic,
    ) -> None:
        self.settings = settings
        self.budget = budget
        self._http = http
        self._clock = clock
        self._cooldown_until: dict[str, float] = {}

    @property
    def providers(self) -> list[Provider]:
        return build_providers(self.settings)

    @property
    def enabled(self) -> bool:
        return bool(self.providers)

    def cooling_down(self, label: str) -> bool:
        return self._cooldown_until.get(label, 0.0) > self._clock()

    def _start_cooldown(self, label: str) -> None:
        self._cooldown_until[label] = self._clock() + float(
            self.settings.provider_cooldown_seconds
        )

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
        providers = self.providers
        if not providers:
            raise ProvidersExhausted("No drafting provider is configured")
        reserve_cost = self.settings.token_cost_inr(reserve_in, reserve_out)
        rid = await self.budget.reserve(
            endpoint=endpoint, model=self.settings.gemini_model, cost_inr=reserve_cost
        )
        own = self._http is None
        http = self._http or httpx.AsyncClient(timeout=60.0)
        failures: list[str] = []
        try:
            for provider in providers:
                if self.cooling_down(provider.label):
                    failures.append(f"{provider.label}:cooldown")
                    logger.info(
                        "Drafting provider skipped (cooldown) provider=%s endpoint=%s",
                        provider.label,
                        endpoint,
                    )
                    continue
                result: GeminiResult | None = None
                fail: _ProviderFailure | None = None
                # A 503 is transient overload ("high demand"), not quota: retry the same
                # provider once after a short pause before moving down the chain.
                for attempt in (1, 2):
                    try:
                        if provider.kind == "gemini":
                            result = await self._call_gemini(
                                http,
                                provider,
                                system=system,
                                user=user,
                                max_output_tokens=max_output_tokens,
                                temperature=temperature,
                                response_schema=response_schema,
                            )
                        else:
                            result = await self._call_tristack(
                                http,
                                provider,
                                system=system,
                                user=user,
                                max_output_tokens=max_output_tokens,
                                temperature=temperature,
                            )
                        fail = None
                        break
                    except _ProviderFailure as exc:
                        fail = exc
                        if exc.reason == "http_503" and attempt == 1:
                            logger.info(
                                "Drafting provider transient 503 provider=%s endpoint=%s; retrying once",
                                provider.label,
                                endpoint,
                            )
                            await asyncio.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
                            continue
                        break
                if fail is not None or result is None:
                    reason = fail.reason if fail else "unknown"
                    failures.append(f"{provider.label}:{reason}")
                    if fail is not None and fail.cooldown:
                        self._start_cooldown(provider.label)
                    logger.warning(
                        "Drafting provider failed provider=%s reason=%s cooldown=%s endpoint=%s; trying next",
                        provider.label,
                        reason,
                        bool(fail and fail.cooldown),
                        endpoint,
                    )
                    continue
                cost = result.cost_inr
                await self.budget.settle(
                    rid,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    cost_inr=cost,
                )
                logger.info(
                    "Draft served provider=%s endpoint=%s input_tokens=%d output_tokens=%d",
                    provider.label,
                    endpoint,
                    result.input_tokens,
                    result.output_tokens,
                )
                return result
            raise ProvidersExhausted("All drafting providers failed: " + ", ".join(failures))
        except BudgetExceeded:
            raise
        except Exception:
            await self.budget.release(rid)
            raise
        finally:
            if own:
                await http.aclose()

    async def _call_gemini(
        self,
        http: httpx.AsyncClient,
        provider: Provider,
        *,
        system: str,
        user: str,
        max_output_tokens: int,
        temperature: float,
        response_schema: dict | None,
    ) -> GeminiResult:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{provider.model}:generateContent"
        )
        gen: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": max_output_tokens}
        if response_schema is not None:
            gen["responseMimeType"] = "application/json"
            gen["responseSchema"] = response_schema
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": gen,
        }
        resp = await self._post(http, url, {"x-goog-api-key": provider.key}, payload, provider)
        body = resp.json()
        text = _first_text(body)
        usage = body.get("usageMetadata") or {}
        inp = int(usage.get("promptTokenCount") or 0)
        out = int(usage.get("candidatesTokenCount") or usage.get("totalTokenCount") or 0)
        return GeminiResult(
            text=text,
            input_tokens=inp,
            output_tokens=out,
            cost_inr=self.settings.token_cost_inr(inp, out),
            raw=body,
            provider=provider.label,
        )

    async def _call_tristack(
        self,
        http: httpx.AsyncClient,
        provider: Provider,
        *,
        system: str,
        user: str,
        max_output_tokens: int,
        temperature: float,
    ) -> GeminiResult:
        payload = tristack_payload(
            model=provider.model,
            system=system,
            user=user,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        resp = await self._post(
            http,
            TRISTACK_URL,
            {"Authorization": f"Bearer {provider.key}", "Content-Type": "application/json"},
            payload,
            provider,
        )
        body = resp.json()
        usage = body.get("usage") or {}
        inp = int(usage.get("input_tokens") or 0)
        out = int(usage.get("output_tokens") or 0)
        paise = (body.get("cost") or {}).get("paise")
        cost = round(float(paise) / 100.0, 6) if paise is not None else self.settings.token_cost_inr(inp, out)
        return GeminiResult(
            text=tristack_text(body),
            input_tokens=inp,
            output_tokens=out,
            cost_inr=cost,
            raw=body,
            provider=provider.label,
        )

    async def _post(
        self,
        http: httpx.AsyncClient,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        provider: Provider,
    ) -> httpx.Response:
        try:
            resp = await http.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.warning(
                "Drafting provider network error provider=%s %s: %s",
                provider.label,
                type(exc).__name__,
                safe_error_detail(exc, provider.key),
            )
            raise _ProviderFailure("network", cooldown=False) from exc
        if resp.status_code < 400:
            return resp
        text = resp.text or ""
        quota = resp.status_code == 429 or _quota_text(text)
        logger.warning(
            "Drafting provider HTTP %d provider=%s",
            resp.status_code,
            provider.label,
        )
        # Any upstream error moves on to the next provider; quota errors also cool down.
        raise _ProviderFailure(f"http_{resp.status_code}", cooldown=quota)


class _ProviderFailure(Exception):
    def __init__(self, reason: str, *, cooldown: bool) -> None:
        super().__init__(reason)
        self.reason = reason
        self.cooldown = cooldown
