"""Regression: asyncpg returns JSONB as a raw JSON str unless a codec is set.

`dict(payload)` on that string raises ValueError and the API's unhandled-exception
handler turns it into HTTP 500 on every cache hit — repeat /gate, /draft, and
every /followup.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from backend.credits.cache import PostgresCache, decode_jsonb
from backend.credits.meter import current_period
from fastapi.testclient import TestClient


def test_decode_jsonb_accepts_str_dict_and_bytes() -> None:
    blob = {"chunks": [{"id": "c1"}], "gate": {"status": "eligible"}}
    raw = json.dumps(blob)
    assert decode_jsonb(raw) == blob
    assert decode_jsonb(blob) == blob
    assert decode_jsonb(raw.encode()) == blob
    assert decode_jsonb(None) is None
    with pytest.raises(ValueError, match="dictionary update sequence"):
        dict(raw)


class _FakeAcquire:
    def __init__(self, conn: _FakeConn) -> None:
        self.conn = conn

    async def __aenter__(self) -> _FakeConn:
        return self.conn

    async def __aexit__(self, *exc: object) -> bool:
        return False


class _FakeConn:
    def __init__(self, store: dict[str, tuple[str, datetime]]) -> None:
        self.store = store

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        key = args[0]
        item = self.store.get(key)
        if not item:
            return None
        raw, expires = item
        if expires < datetime.now(UTC):
            return None
        # Mimic asyncpg without a JSONB codec: column arrives as text.
        return {"payload": raw}

    async def execute(self, sql: str, *args: Any) -> str:
        key, payload, expires = args[0], args[1], args[2]
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        self.store[key] = (raw, expires)
        return "INSERT"


class FakeJsonbPool:
    """Minimal pool whose JSONB column is always a JSON string, like stock asyncpg."""

    def __init__(self) -> None:
        self.store: dict[str, tuple[str, datetime]] = {}

    def acquire(self) -> _FakeAcquire:
        return _FakeAcquire(_FakeConn(self.store))


@pytest.mark.asyncio
async def test_postgres_cache_roundtrip_raw_json_string() -> None:
    cache = PostgresCache(FakeJsonbPool())
    payload = {
        "chunks": [
            {
                "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                "document_id": "d1",
                "parent_chunk_id": None,
                "section_ref": "FAQ Q.128",
                "page_no": 1,
                "content": "claim settled within 20 days",
                "circular_no": "EPFO-FAQ-CLAIM-SLA",
                "title": "SLA FAQ",
                "source_url": "https://www.epfindia.gov.in/site_en/FAQ.php",
                "effective_from": "2017-01-01",
                "effective_to": None,
                "status": "active",
                "regulator": "EPFO",
                "score": 0.03,
            }
        ]
    }
    await cache.set("ret:demo", payload, ttl_seconds=60)
    got = await cache.get("ret:demo")
    assert got == payload
    assert isinstance(got, dict)
    pack = {
        "track": "EPFO",
        "gate": {"status": "eligible", "reason_code": "SLA_BREACH_EPFIGMS"},
        "summary": "Form 19 pending",
        "chunk_ids": ["aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"],
        "device_hash": "abc",
        "diagnosis": "ok",
        "draft_body": "body",
    }
    await cache.set("pack:p1", pack, ttl_seconds=60)
    assert await cache.get("pack:p1") == pack


@pytest.mark.asyncio
async def test_repeat_gate_draft_followup_survive_jsonb_strings(
    isolated_credits: TestClient,
) -> None:
    client = isolated_credits
    original = client.app.state.cache
    cache = PostgresCache(FakeJsonbPool())
    client.app.state.cache = cache
    body = {
        "track": "EPFO",
        "claim_type": "form19",
        "claim_status": "pending",
        "claim_filed_date": "2026-01-01",
        "today": "2026-02-01",
        "summary": "Form 19 pending more than 20 days. UAN 100012345678.",
    }
    headers = {"X-Device-Id": "jsonb-device"}
    try:
        first_gate = client.post("/api/v1/gate", json=body, headers=headers)
        assert first_gate.status_code == 200, first_gate.text
        repeat_gate = client.post("/api/v1/gate", json=body, headers=headers)
        assert repeat_gate.status_code == 200, repeat_gate.text
        assert repeat_gate.json()["status"] == "eligible"

        first_draft = client.post("/api/v1/draft", json=body, headers=headers)
        assert first_draft.status_code == 200, first_draft.text
        pack_id = first_draft.json()["pack_id"]
        repeat_draft = client.post("/api/v1/draft", json=body, headers=headers)
        assert repeat_draft.status_code == 200, repeat_draft.text

        cached = await cache.get(f"pack:{pack_id}")
        assert cached is not None
        client.app.state.credits._packs[(cached["device_hash"], "device", current_period())] = 1

        followup = client.post(
            "/api/v1/followup",
            json={"pack_id": pack_id, "question": "Please shorten the draft."},
            headers=headers,
        )
        assert followup.status_code == 200, followup.text
        assert followup.json()["pack_id"] == pack_id
    finally:
        client.app.state.cache = original


@pytest.mark.asyncio
async def test_expired_row_is_ignored() -> None:
    pool = FakeJsonbPool()
    pool.store["gone"] = (json.dumps({"x": 1}), datetime.now(UTC) - timedelta(seconds=5))
    assert await PostgresCache(pool).get("gone") is None
