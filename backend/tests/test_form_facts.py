"""Known dates entered only in the form's fields reach the draft and its follow-ups."""

from __future__ import annotations

import asyncio
import json

import pytest
from backend.budget.gemini import GeminiResult
from fastapi.testclient import TestClient

CASES = {
    "RBI": (
        {
            "track": "RBI",
            "summary": "My bank has not reversed a failed UPI debit despite my complaint.",
            "today": "2026-12-01",
            "entity_type": "bank",
            "bank_complaint_date": "2026-10-01",
            "cause_of_action_date": "2026-09-20",
        },
        ["Date I complained to the bank / NBFC: 1 October 2026",
         "Date of the original transaction / cause: 20 September 2026"],
    ),
    "EPFO": (
        {
            "track": "EPFO",
            "summary": "My PF final settlement claim is still pending with EPFO.",
            "today": "2026-12-01",
            "claim_type": "form19",
            "claim_status": "pending",
            "claim_filed_date": "2026-09-15",
            "rejection_code": "Ramesh Kumar 9876543210",
        },
        ["Date I filed the EPFO claim: 15 September 2026", "EPFO claim type: form19"],
    ),
}


class RecordingGemini:
    enabled = True

    def __init__(self, letter: str) -> None:
        self.letter = letter
        self.prompts: list[tuple[str, str]] = []

    async def generate(self, **kwargs) -> GeminiResult:
        self.prompts.append((kwargs["endpoint"], kwargs["user"]))
        text = json.dumps({"draft_body": self.letter, "diagnosis": self.letter, "citations": []})
        return GeminiResult(text=text, input_tokens=1, output_tokens=1, cost_inr=0.0, raw={})


class RecordingCache:
    def __init__(self, inner) -> None:
        self.inner = inner
        self.ttls: dict[str, int] = {}

    async def get(self, key: str):
        return await self.inner.get(key)

    async def set(self, key: str, payload: dict, *, ttl_seconds: int = 86400) -> None:
        self.ttls[key] = ttl_seconds
        await self.inner.set(key, payload, ttl_seconds=ttl_seconds)


@pytest.fixture()
def api(isolated_credits: TestClient):
    c = isolated_credits
    original = (c.app.state.gemini, c.app.state.cache)
    c.app.state.cache = RecordingCache(original[1])
    yield c
    c.app.state.gemini, c.app.state.cache = original


def _letter(dates: list[str]) -> str:
    return "To,\nThe Officer\n\nDear Sir/Madam,\n\n" + " ".join(
        f"The relevant date is {d}." for d in dates
    ) + "\n\nYours faithfully,\n[INSERT YOUR NAME]"


@pytest.mark.parametrize("track", ["RBI", "EPFO"])
def test_form_dates_reach_draft_and_followup(api: TestClient, track: str) -> None:
    payload, fact_lines = CASES[track]
    dates = [line.split(": ")[1] for line in fact_lines if "Date" in line]
    fake = RecordingGemini(_letter(dates))
    api.app.state.gemini = fake
    headers = {"X-Device-Id": f"form-facts-{track}"}

    draft = api.post("/api/v1/draft", json=payload, headers=headers)
    assert draft.status_code == 200, draft.text
    pack_id = draft.json()["pack_id"]
    follow = api.post(
        "/api/v1/followup",
        json={"pack_id": pack_id, "question": "Please make the letter more formal."},
        headers=headers,
    )
    assert follow.status_code == 200, follow.text

    stages = {endpoint for endpoint, _ in fake.prompts}
    assert {"draft", "followup"} <= stages
    for _, prompt in fake.prompts:  # first calls and any corrective retries
        case_input = prompt.split("<user_case_input>")[1].split("</user_case_input>")[0]
        for line in fact_lines:
            assert line in case_input
    for body in (draft.json(), follow.json()):
        # Grounding sees the form dates as user-stated, so their years are not stripped.
        for d in dates:
            assert d in body["draft_body"]
            assert d in body["diagnosis"]
        assert "[INSERT YEAR]" not in body["draft_body"]

    cached = asyncio.run(api.app.state.cache.get(f"pack:{pack_id}"))
    assert api.app.state.cache.ttls[f"pack:{pack_id}"] == 86400
    stored = cached["form_facts"]
    assert all(isinstance(v, (str, bool)) for v in stored.values())
    assert "rejection_code" not in stored and "today" not in stored
    assert "9876543210" not in json.dumps(stored) and "Ramesh" not in json.dumps(stored)
    assert payload["summary"] not in json.dumps(stored)
    assert set(cached) == {
        "track", "gate", "summary", "facts", "form_facts", "chunk_ids",
        "device_hash", "diagnosis", "draft_body",
    }


def test_old_cached_pack_without_form_facts_still_follows_up(api: TestClient) -> None:
    payload, fact_lines = CASES["RBI"]
    fake = RecordingGemini(_letter(["1 October 2026"]))
    api.app.state.gemini = fake
    headers = {"X-Device-Id": "form-facts-old-pack"}
    pack_id = api.post("/api/v1/draft", json=payload, headers=headers).json()["pack_id"]

    # Simulate a pack cached by the previous release: no form_facts key.
    key = f"pack:{pack_id}"
    old = asyncio.run(api.app.state.cache.get(key))
    old.pop("form_facts")
    asyncio.run(api.app.state.cache.set(key, old))
    fake.prompts.clear()

    follow = api.post(
        "/api/v1/followup",
        json={"pack_id": pack_id, "question": "Please make the letter more formal."},
        headers=headers,
    )
    assert follow.status_code == 200, follow.text
    assert fake.prompts and all(fact_lines[0] not in p for _, p in fake.prompts)
    # Without the form fact the year is not user-stated, so grounding still guards it.
    assert "1 October 2026" not in follow.json()["draft_body"]
