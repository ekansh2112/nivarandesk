"""Gemini generateContent via httpx. Token usage is settled against the spend ledger."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx

from backend.budget.ledger import BudgetExceeded, BudgetStore
from backend.config import Settings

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
            resp = await http.post(
                url, params={"key": self.settings.gemini_api_key}, json=payload
            )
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
        except Exception:
            await self.budget.release(rid)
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


def parse_json_object(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(text[start : end + 1])
                return data if isinstance(data, dict) else {}
            except json.JSONDecodeError:
                return {}
        return {}
