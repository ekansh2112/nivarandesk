"""Offline tests: drafting provider chain, cooldown, TriStack adapter, visitor quotas, busy 429."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from backend.budget.ledger import InMemoryBudgetStore
from backend.budget.providers import (
    JSON_OUTPUT_INSTRUCTION,
    DraftingChain,
    ProvidersExhausted,
    build_providers,
    tristack_payload,
    tristack_text,
)
from backend.config import Settings
from backend.credits.rate_limit import InMemoryRateLimiter
from fastapi.testclient import TestClient

GEMINI_HOST = "generativelanguage.googleapis.com"


def _settings(**kw) -> Settings:
    base = {
        "gemini_api_key": "embed-key",
        "gemini_draft_key_1": "draft-key-1",
        "gemini_draft_key_2": "draft-key-2",
        "tristack_api_key": "ts-key",
    }
    base.update(kw)
    return Settings(**base)


def _gemini_ok(text: str = '{"draft_body": "ok"}') -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": text}]}}],
            "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
        },
    )


def _tristack_ok(text: str = '{"draft_body": "ok"}') -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": 11, "output_tokens": 6},
            "cost": {"paise": 7},
        },
    )


class Recorder:
    def __init__(self, responder) -> None:
        self.responder = responder
        self.calls: list[tuple[str, dict, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        self.calls.append((request.url.host, dict(request.headers), body))
        return self.responder(request, len(self.calls))

    def labels(self) -> list[str]:
        out = []
        for host, headers, _ in self.calls:
            if host != GEMINI_HOST:
                out.append("tristack")
            elif headers.get("x-goog-api-key") == "draft-key-1":
                out.append("gemini_draft_1")
            elif headers.get("x-goog-api-key") == "draft-key-2":
                out.append("gemini_draft_2")
            else:
                out.append("other:" + str(headers.get("x-goog-api-key")))
        return out


def _generate(chain: DraftingChain, rec: Recorder):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(rec)) as http:
            chain._http = http
            return await chain.generate(
                endpoint="draft",
                system="SYS",
                user="USER",
                max_output_tokens=2200,
                reserve_in=100,
                reserve_out=100,
                response_schema={"type": "OBJECT"},
            )

    return asyncio.run(run())


def _chain(settings: Settings, clock=None) -> DraftingChain:
    kw = {"clock": clock} if clock else {}
    return DraftingChain(settings, InMemoryBudgetStore(cap_inr=750), **kw)


# --- configuration / order -------------------------------------------------


def test_provider_order_and_embedding_key_not_used_for_drafting() -> None:
    labels = [p.label for p in build_providers(_settings())]
    assert labels == ["gemini_draft_1", "gemini_draft_2", "tristack_nova_lite"]
    keys = [p.key for p in build_providers(_settings())]
    assert "embed-key" not in keys


def test_backwards_compatible_fallback_to_gemini_api_key() -> None:
    s = _settings(gemini_draft_key_1=None, gemini_draft_key_2=None, tristack_api_key=None)
    providers = build_providers(s)
    assert [(p.label, p.key) for p in providers] == [("gemini_draft_1", "embed-key")]
    assert s.has_llm


def test_first_draft_key_serves_when_healthy() -> None:
    rec = Recorder(lambda req, n: _gemini_ok())
    res = _generate(_chain(_settings()), rec)
    assert res.provider == "gemini_draft_1"
    assert rec.labels() == ["gemini_draft_1"]
    assert rec.calls[0][2]["generationConfig"]["responseSchema"] == {"type": "OBJECT"}


# --- failover ----------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_429_on_key1_moves_to_key2_and_cools_down_key1() -> None:
    clock = Clock()
    chain = _chain(_settings(), clock)

    def responder(req, n):
        if req.headers.get("x-goog-api-key") == "draft-key-1":
            return httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}})
        return _gemini_ok()

    rec = Recorder(responder)
    res = _generate(chain, rec)
    assert res.provider == "gemini_draft_2"
    assert rec.labels() == ["gemini_draft_1", "gemini_draft_2"]
    assert chain.cooling_down("gemini_draft_1")

    # Next draft within the cooldown skips key 1 entirely.
    rec2 = Recorder(responder)
    res2 = _generate(chain, rec2)
    assert res2.provider == "gemini_draft_2"
    assert rec2.labels() == ["gemini_draft_2"]

    # After the cooldown, key 1 is tried again first.
    clock.t += 61
    rec3 = Recorder(lambda req, n: _gemini_ok())
    res3 = _generate(chain, rec3)
    assert res3.provider == "gemini_draft_1"


# Quota reported with a non-429 status still cools down.
def test_quota_body_triggers_cooldown() -> None:
    chain = _chain(_settings())

    def responder(req, n):
        if req.headers.get("x-goog-api-key") == "draft-key-1":
            return httpx.Response(403, text="Quota exceeded for this project")
        return _gemini_ok()

    _generate(chain, Recorder(responder))
    assert chain.cooling_down("gemini_draft_1")


def test_503_and_network_failure_fail_over_without_cooldown(monkeypatch) -> None:
    from backend.budget import providers

    monkeypatch.setattr(providers, "TRANSIENT_RETRY_DELAY_SECONDS", 0.0)
    chain = _chain(_settings())

    def responder(req, n):
        key = req.headers.get("x-goog-api-key")
        if key == "draft-key-1":
            return httpx.Response(503, text="high demand")
        if key == "draft-key-2":
            raise httpx.ConnectError("boom", request=req)
        return _tristack_ok()

    rec = Recorder(responder)
    res = _generate(chain, rec)
    assert res.provider == "tristack_nova_lite"
    # 503 is retried once on the same provider before moving on; network errors move on at once.
    assert rec.labels() == ["gemini_draft_1", "gemini_draft_1", "gemini_draft_2", "tristack"]
    assert not chain.cooling_down("gemini_draft_1")


def test_transient_503_retry_succeeds_on_same_key(monkeypatch) -> None:
    from backend.budget import providers

    monkeypatch.setattr(providers, "TRANSIENT_RETRY_DELAY_SECONDS", 0.0)

    def responder(req, n):
        if n == 1:
            return httpx.Response(503, text="This model is currently experiencing high demand.")
        return _gemini_ok()

    rec = Recorder(responder)
    res = _generate(_chain(_settings()), rec)
    assert res.provider == "gemini_draft_1"
    assert rec.labels() == ["gemini_draft_1", "gemini_draft_1"]


def test_invalid_keys_fail_over_to_tristack() -> None:
    rec = Recorder(
        lambda req, n: _tristack_ok() if req.url.host != GEMINI_HOST else httpx.Response(400, text="API key not valid")
    )
    res = _generate(_chain(_settings()), rec)
    assert res.provider == "tristack_nova_lite"


def test_all_providers_exhausted_raises() -> None:
    rec = Recorder(lambda req, n: httpx.Response(429, text="quota"))
    with pytest.raises(ProvidersExhausted):
        _generate(_chain(_settings()), rec)
    assert rec.labels() == ["gemini_draft_1", "gemini_draft_2", "tristack"]


# --- TriStack adapter --------------------------------------------------------


def test_tristack_request_shape_and_response_adapter() -> None:
    rec = Recorder(
        lambda req, n: _tristack_ok('{"draft_body": "letter"}')
        if req.url.host != GEMINI_HOST
        else httpx.Response(429, text="quota")
    )
    res = _generate(_chain(_settings()), rec)
    host, headers, body = rec.calls[-1]
    assert host == "api.tristack.tech"
    assert headers.get("authorization") == "Bearer ts-key"
    assert body["model"] == "nova-lite"
    assert body["max_tokens"] >= 4000
    assert body["system"].startswith("SYS") and JSON_OUTPUT_INSTRUCTION in body["system"]
    assert "temperature" in body
    assert body["messages"] == [{"role": "user", "content": "USER"}]
    assert all(m["role"] != "system" for m in body["messages"])
    assert res.text == '{"draft_body": "letter"}'
    assert (res.input_tokens, res.output_tokens) == (11, 6)
    assert res.cost_inr == 0.07


def test_tristack_text_joins_blocks_and_ignores_non_text() -> None:
    body = {"content": [{"type": "thinking", "thinking": "x"}, {"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}
    assert tristack_text(body) == "ab"
    assert tristack_payload(model="nova-lite", system="s", user="u", max_output_tokens=9000, temperature=0.2)["max_tokens"] == 9000


# --- API: per-visitor daily limits and all-exhausted 429 ---------------------

DRAFT = {
    "track": "EPFO",
    "claim_type": "form19",
    "claim_status": "pending",
    "claim_filed_date": "2026-01-01",
    "today": "2026-02-01",
    "summary": "Form 19 pending more than 20 days.",
}


def _fresh(client: TestClient) -> TestClient:
    from backend.budget.ledger import InMemoryBudgetStore as B
    from backend.credits.meter import InMemoryCreditStore

    client.app.state.credits = InMemoryCreditStore(device_limit=50, ip_limit=50)
    client.app.state.budget = B(cap_inr=750)
    client.app.state.rate_limiter = InMemoryRateLimiter()
    return client


def test_daily_draft_limit_returns_friendly_429(client: TestClient) -> None:
    c = _fresh(client)
    headers = {"X-Device-Id": "quota-device", "X-Forwarded-For": "203.0.113.10"}
    codes = [c.post("/api/v1/draft", json=DRAFT, headers=headers).status_code for _ in range(4)]
    assert codes[:3] == [200, 200, 200]
    assert codes[3] == 429
    res = c.post("/api/v1/draft", json=DRAFT, headers=headers)
    assert "Daily limit reached" in res.json()["detail"]
    assert "Retry-After" in res.headers
    # A different visitor is unaffected.
    other = c.post("/api/v1/draft", json=DRAFT, headers={"X-Forwarded-For": "203.0.113.11"})
    assert other.status_code == 200


def test_daily_followup_limit_returns_friendly_429(client: TestClient) -> None:
    c = _fresh(client)
    headers = {"X-Device-Id": "quota-device-f", "X-Forwarded-For": "203.0.113.20"}
    pack_id = c.post("/api/v1/draft", json=DRAFT, headers=headers).json()["pack_id"]
    codes = [
        c.post("/api/v1/followup", json={"pack_id": pack_id, "question": "Any update on this?"}, headers=headers).status_code
        for _ in range(4)
    ]
    assert codes[3] == 429
    res = c.post("/api/v1/followup", json={"pack_id": pack_id, "question": "Any update?"}, headers=headers)
    assert res.status_code == 429
    assert "Daily limit reached" in res.json()["detail"]


def test_all_providers_exhausted_returns_busy_429(client: TestClient, monkeypatch) -> None:
    c = _fresh(client)

    class DeadChain:
        enabled = True

        async def generate(self, **kwargs):
            raise ProvidersExhausted("all down")

    c.app.state.gemini = DeadChain()
    try:
        res = c.post("/api/v1/draft", json=DRAFT, headers={"X-Forwarded-For": "203.0.113.30"})
        assert res.status_code == 429
        assert "Busy right now" in res.json()["detail"]
    finally:
        from backend.budget.providers import DraftingChain as DC

        c.app.state.gemini = DC(c.app.state.settings, c.app.state.budget)


def test_provider_label_exposed_in_response(client: TestClient) -> None:
    from backend.budget.gemini import GeminiResult

    c = _fresh(client)

    class OkChain:
        enabled = True

        async def generate(self, **kwargs):
            payload = {
                "diagnosis": "Diagnosis.",
                "citations": [],
                "draft_body": "To\nThe Regional Provident Fund Commissioner\n\nRespected Sir/Madam,\nI request settlement of my claim.",
                "evidence_checklist": ["Receipt"],
                "escalation_ladder": ["Step"],
                "rti_draft": "",
            }
            return GeminiResult(text=json.dumps(payload), input_tokens=1, output_tokens=1, cost_inr=0, raw={}, provider="gemini_draft_1")

    c.app.state.gemini = OkChain()
    try:
        res = c.post("/api/v1/draft", json=DRAFT, headers={"X-Forwarded-For": "203.0.113.40"})
        assert res.status_code == 200
        assert res.json()["provider"] == "gemini_draft_1"
    finally:
        c.app.state.gemini = DraftingChain(c.app.state.settings, c.app.state.budget)
