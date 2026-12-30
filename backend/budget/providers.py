"""Zero-cost drafting provider chain.

Order: the pooled Gemini keys (see ``Settings.gemini_key_pool``), starting one key further
along on each request, then TriStack as the last resort.

A key that hits a per-minute quota is benched briefly; a daily quota or a rejected key is
benched for longer. Logs record only the provider label, never a key.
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
from backend.keypool import CooldownPool, failure_cooldown

logger = logging.getLogger(__name__)

TRISTACK_URL = "https://api.tristack.tech/v1/manifold/messages"
TRISTACK_MIN_MAX_TOKENS = 4000
TRANSIENT_RETRY_DELAY_SECONDS = 1.5
# Once this much time has passed, no further Gemini key is tried (TriStack still is).
GEMINI_TIME_BUDGET_SECONDS = 75.0
REQUEST_TIMEOUT_SECONDS = 60.0
PROVIDER_TRISTACK = "tristack_nova_lite"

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
    # Labels follow the pool position; the first two keep their historical names.
    providers = [
        Provider(
            f"gemini_draft_{n}" if n <= 2 else f"gemini_key_{n}",
            "gemini",
            key,
            settings.gemini_model,
        )
        for n, key in enumerate(settings.gemini_key_pool, start=1)
    ]
    if settings.tristack_api_key:
        label = (
            PROVIDER_TRISTACK
            if settings.tristack_model == "nova-lite"
            else f"tristack_{settings.tristack_model.replace('-', '_')}"
        )
        providers.append(Provider(label, "tristack", settings.tristack_api_key.strip(), settings.tristack_model))
    return providers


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
        self._pool = CooldownPool(clock)

    @property
    def providers(self) -> list[Provider]:
        return build_providers(self.settings)

    @property
    def enabled(self) -> bool:
        return bool(self.providers)

    def cooling_down(self, label: str) -> bool:
        return self._pool.cooling_down(label)

    def _rotated(self, providers: list[Provider]) -> list[Provider]:
        gemini = [p for p in providers if p.kind == "gemini"]
        return self._pool.rotated(gemini) + providers[len(gemini) :]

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
        has_free = any(p.kind == "gemini" for p in providers)
        rid: str | None = None
        own = self._http is None
        http = self._http or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
        failures: list[str] = []
        deadline = self._clock() + GEMINI_TIME_BUDGET_SECONDS
        retried_503 = False
        try:
            for provider in self._rotated(providers):
                if self.cooling_down(provider.label):
                    failures.append(f"{provider.label}:cooldown")
                    logger.info(
                        "Drafting provider skipped (cooldown) provider=%s endpoint=%s",
                        provider.label,
                        endpoint,
                    )
                    continue
                if provider.kind == "gemini" and self._clock() >= deadline:
                    failures.append(f"{provider.label}:time_budget")
                    continue
                if provider.kind == "tristack":
                    # Only the paid provider holds budget; free Gemini keys never count.
                    try:
                        rid = await self.budget.reserve(
                            endpoint=endpoint,
                            model=provider.model,
                            cost_inr=self.settings.token_cost_inr(reserve_in, reserve_out),
                        )
                    except BudgetExceeded:
                        if not has_free:
                            raise
                        failures.append(f"{provider.label}:budget")
                        continue
                result: GeminiResult | None = None
                fail: _ProviderFailure | None = None
                # A 503 is transient overload ("high demand"), not quota: retry the same
                # provider once after a short pause before moving down the chain. Only one such
                # retry per request, so many overloaded keys cannot stack up pauses.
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
                                timeout=max(
                                    1.0, min(REQUEST_TIMEOUT_SECONDS, deadline - self._clock())
                                ),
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
                        if exc.reason == "http_503" and attempt == 1 and not retried_503:
                            retried_503 = True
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
                        self._pool.start(provider.label, fail.cooldown)
                    if rid is not None:
                        await self.budget.release(rid)
                        rid = None
                    logger.warning(
                        "Drafting provider failed provider=%s reason=%s cooldown=%s endpoint=%s; trying next",
                        provider.label,
                        reason,
                        bool(fail and fail.cooldown),
                        endpoint,
                    )
                    continue
                if rid is None:  # free call: a zero-cost row keeps token counts visible
                    rid = await self.budget.reserve(
                        endpoint=endpoint, model=provider.model, cost_inr=0.0
                    )
                await self.budget.settle(
                    rid,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    cost_inr=result.cost_inr,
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
        except Exception:
            if rid is not None:
                await self.budget.release(rid)  # no-op once settled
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
        timeout: float,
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
        resp = await self._post(
            http, url, {"x-goog-api-key": provider.key}, payload, provider, timeout=timeout
        )
        body = _json_body(resp)
        text = _first_text(body)
        usage = body.get("usageMetadata") or {}
        inp = int(usage.get("promptTokenCount") or 0)
        out = int(usage.get("candidatesTokenCount") or usage.get("totalTokenCount") or 0)
        return GeminiResult(
            text=text,
            input_tokens=inp,
            output_tokens=out,
            cost_inr=0.0,  # free-tier key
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
        body = _json_body(resp)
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
        *,
        timeout: float = REQUEST_TIMEOUT_SECONDS,
    ) -> httpx.Response:
        try:
            resp = await http.post(url, headers=headers, json=payload, timeout=timeout)
        except httpx.HTTPError as exc:
            logger.warning(
                "Drafting provider network error provider=%s %s: %s",
                provider.label,
                type(exc).__name__,
                safe_error_detail(exc, provider.key),
            )
            raise _ProviderFailure("network") from exc
        if resp.status_code < 400:
            return resp
        logger.warning(
            "Drafting provider HTTP %d provider=%s",
            resp.status_code,
            provider.label,
        )
        # Any upstream error moves on to the next provider; quota and key errors also cool down.
        cooldown = failure_cooldown(
            resp.status_code, resp.text or "", self.settings.provider_cooldown_seconds
        )
        raise _ProviderFailure(f"http_{resp.status_code}", cooldown=cooldown)


def _json_body(resp: httpx.Response) -> dict[str, Any]:
    try:
        body = resp.json()
    except ValueError as exc:  # includes json.JSONDecodeError
        raise _ProviderFailure("bad_json") from exc
    if not isinstance(body, dict):
        raise _ProviderFailure("bad_json")
    return body


class _ProviderFailure(Exception):
    def __init__(self, reason: str, *, cooldown: float = 0.0) -> None:
        super().__init__(reason)
        self.reason = reason
        self.cooldown = cooldown
