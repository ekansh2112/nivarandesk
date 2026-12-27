from __future__ import annotations

import pytest
from backend.budget.ledger import BudgetExceeded, InMemoryBudgetStore
from backend.config import Settings
from backend.credits.meter import InMemoryCreditStore, hash_subject
from backend.credits.rate_limit import InMemoryRateLimiter, RateLimitExceeded


@pytest.mark.asyncio
async def test_device_and_ip_pack_limits() -> None:
    store = InMemoryCreditStore(device_limit=3, ip_limit=9)
    device = hash_subject("dev-1", "salt")
    ip = hash_subject("1.1.1.1", "salt")
    for _ in range(3):
        d = await store.consume_pack(device, ip)
        assert d.allowed
    fourth = await store.consume_pack(device, ip)
    assert not fourth.allowed
    assert fourth.snapshot.remaining == 0


@pytest.mark.asyncio
async def test_ip_limit_independent_of_device() -> None:
    store = InMemoryCreditStore(device_limit=3, ip_limit=2)
    ip = hash_subject("9.9.9.9", "salt")
    d1 = await store.consume_pack(hash_subject("a", "salt"), ip)
    d2 = await store.consume_pack(hash_subject("b", "salt"), ip)
    d3 = await store.consume_pack(hash_subject("c", "salt"), ip)
    assert d1.allowed and d2.allowed
    assert not d3.allowed


@pytest.mark.asyncio
async def test_one_followup_per_pack() -> None:
    store = InMemoryCreditStore()
    device = hash_subject("dev", "s")
    ip = hash_subject("ip", "s")
    before = await store.consume_followup(device, ip)
    assert not before.allowed
    await store.consume_pack(device, ip)
    ok = await store.consume_followup(device, ip)
    assert ok.allowed
    again = await store.consume_followup(device, ip)
    assert not again.allowed


@pytest.mark.asyncio
async def test_budget_reserve_settle_release() -> None:
    budget = InMemoryBudgetStore(cap_inr=1.0)
    rid = await budget.reserve(endpoint="draft", model="gemini-3.5-flash-lite", cost_inr=0.6)
    snap = await budget.snapshot()
    assert snap.reserved_inr == pytest.approx(0.6)
    await budget.settle(rid, input_tokens=100, output_tokens=50, cost_inr=0.2)
    snap = await budget.snapshot()
    assert snap.settled_inr == pytest.approx(0.2)
    assert snap.reserved_inr == 0
    rid2 = await budget.reserve(endpoint="draft", model="x", cost_inr=0.7)
    await budget.release(rid2)
    snap = await budget.snapshot()
    assert not snap.exhausted


@pytest.mark.asyncio
async def test_budget_hard_cap() -> None:
    budget = InMemoryBudgetStore(cap_inr=1.0)
    await budget.reserve(endpoint="draft", model="x", cost_inr=0.9)
    with pytest.raises(BudgetExceeded):
        await budget.reserve(endpoint="draft", model="x", cost_inr=0.2)


@pytest.mark.asyncio
async def test_rate_limit_sliding_window() -> None:
    rl = InMemoryRateLimiter()
    for _ in range(5):
        await rl.hit("gate:1.2.3.4", limit=5, window_seconds=3600)
    with pytest.raises(RateLimitExceeded):
        await rl.hit("gate:1.2.3.4", limit=5, window_seconds=3600)


def test_token_cost_matches_plan_order_of_magnitude() -> None:
    s = Settings()
    # ~6000 in / 2200 out ≈ ₹0.68 at the plan's published rates.
    cost = s.token_cost_inr(6_000, 2_200)
    assert 0.4 < cost < 1.2


def test_hash_is_sha256_hex() -> None:
    h = hash_subject("abc", "salt")
    assert len(h) == 64
    assert h != hash_subject("abc", "other")
