"""Real-world EPFO / RBI grievance scenarios mined from public user reports.

Scenarios live in ``backend/tests/scenarios/real_world_scenarios.json``. Each row is
one verified user story from the demand-validation catalog (E1-E15, R1-R13) or one
of the manual demo cases (MT-1 .. MT-10), with the exact ``GateIn`` request body and
the gold gate result computed by the deterministic gate engine for ``today``.

Offline tests (no marker) never call Gemini. They run as part of plain ``pytest``
and in GitHub Actions CI.

Opt-in live tests are marked ``@pytest.mark.live_scenarios`` and are SKIPPED unless
BOTH of these are set::

    RUN_LIVE_GEMINI_SCENARIOS=1
    GEMINI_API_KEY=<your key>

They call the deployed API (``NIVARANDESK_LIVE_URL``, default the Render API), which
spends Gemini quota, and at most ``LIVE_SCENARIO_LIMIT`` scenarios run (default 3).
Plain ``pytest`` and CI never set those variables, so the live tests never run
automatically.

Manual commands (run only when you choose to spend Gemini quota)::

    # Offline only (zero Gemini calls):
    pytest -q backend/tests/test_real_world_scenarios.py

    # Live, opt-in, at most 3 scenarios (the default cap):
    RUN_LIVE_GEMINI_SCENARIOS=1 GEMINI_API_KEY=... pytest -q -m live_scenarios backend/tests/test_real_world_scenarios.py

    # Live, opt-in, up to 6 scenarios:
    RUN_LIVE_GEMINI_SCENARIOS=1 GEMINI_API_KEY=... LIVE_SCENARIO_LIMIT=6 pytest -q -m live_scenarios backend/tests/test_real_world_scenarios.py
"""

from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from backend.api.schemas import GateIn
from backend.gates.engine import evaluate_gate
from backend.gates.types import GateRequest
from backend.privacy.redactor import redact
from backend.rag.query import sanitize_retrieval_text
from backend.rag.retrieve import InMemoryCorpus
from fastapi.testclient import TestClient
from pydantic import ValidationError

SCENARIO_FILE = Path(__file__).parent / "scenarios" / "real_world_scenarios.json"
SCENARIOS: list[dict[str, Any]] = json.loads(SCENARIO_FILE.read_text(encoding="utf-8"))
SCENARIO_IDS = [s["id"] for s in SCENARIOS]
BY_ID = {s["id"]: s for s in SCENARIOS}

PII_NARRATIVE = BY_ID["E-mt10a-pii-redaction"]["input"]["summary"]
RAW_IDS: list[str] = BY_ID["E-mt10a-pii-redaction"]["pii_samples"]

PII_PATTERNS = [
    re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"),  # PAN
    re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)"),  # mobile
    re.compile(r"(?<!\d)\d{12}(?!\d)"),  # UAN / Aadhaar
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),  # email
    re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"),  # IFSC
]

SUPERSEDED_2021 = ("RB-IOS-2021", "RB-IOS 2021", "RB-IOS, 2021")


def _citation_text(citation: dict[str, Any]) -> str:
    return " ".join(str(citation.get(k) or "") for k in ("circular_no", "title", "clause_ref"))


def _is_superseded_2021(citation: dict[str, Any]) -> bool:
    text = _citation_text(citation).lower()
    return any(bad.lower() in text for bad in SUPERSEDED_2021)


# ---------------------------------------------------------------------------
# Offline: scenario data + schema (zero Gemini)
# ---------------------------------------------------------------------------


def test_scenario_file_covers_catalog_and_manual_cases() -> None:
    assert len(SCENARIO_IDS) == len(set(SCENARIO_IDS)), "scenario ids must be unique"
    tracks = {s["input"]["track"] for s in SCENARIOS}
    assert tracks == {"EPFO", "RBI"}
    statuses = {s["gold_status"] for s in SCENARIOS}
    assert statuses == {"eligible", "wait", "prerequisite_missing", "out_of_scope"}
    for s in SCENARIOS:
        assert s["source_url"], s["id"]
        date.fromisoformat(s["today"])


@pytest.mark.parametrize("s", SCENARIOS, ids=SCENARIO_IDS)
def test_scenario_schema_valid(s: dict[str, Any]) -> None:
    parsed = GateIn.model_validate(s["input"])
    assert parsed.track == s["input"]["track"]
    assert len(parsed.summary) <= 2000


def test_schema_rejects_unknown_enums_and_overlong_summary(client: TestClient) -> None:
    bad_bodies = [
        {"track": "SEBI", "summary": "unknown track"},
        {"track": "RBI", "entity_type": "spaceship", "summary": "unknown entity"},
        {"track": "EPFO", "claim_type": "form99", "summary": "unknown claim type"},
        {"track": "EPFO", "claim_status": "lost", "summary": "unknown status"},
        {"track": "EPFO", "summary": "x" * 2001},
    ]
    for body in bad_bodies:
        with pytest.raises(ValidationError):
            GateIn.model_validate(body)
        res = client.post("/api/v1/gate", json=body, headers={"X-Device-Id": "scenario-schema"})
        assert res.status_code == 422, body


def test_schema_strips_summary_whitespace() -> None:
    assert GateIn(track="EPFO", summary="  claim rejected  ").summary == "claim rejected"


# ---------------------------------------------------------------------------
# Offline: deterministic procedural gate (zero Gemini)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("s", SCENARIOS, ids=SCENARIO_IDS)
def test_scenario_gate_matches_gold(s: dict[str, Any]) -> None:
    req = GateRequest.model_validate(s["input"])
    result = evaluate_gate(req, today=date.fromisoformat(s["today"]))
    assert result.status == s["gold_status"], s["source_url"]
    assert result.reason_code == s["gold_reason_code"], s["source_url"]
    assert result.recommended_channel == s["gold_channel"], s["source_url"]
    assert result.applicable_scheme == s["gold_scheme"], s["source_url"]
    if "gold_days_elapsed" in s:
        assert result.days_elapsed == s["gold_days_elapsed"], s["source_url"]
    assert result.eligible_now is (s["gold_status"] == "eligible")


@pytest.mark.parametrize("s", SCENARIOS, ids=SCENARIO_IDS)
def test_scenario_gate_endpoint_matches_gold(
    isolated_credits: TestClient, s: dict[str, Any]
) -> None:
    """The HTTP gate uses the real clock, so send the scenario's frozen ``today``."""
    client = isolated_credits  # fresh rate limiter: the gate allows 5 checks per IP per hour
    body = {**s["input"], "today": s["today"]}
    res = client.post("/api/v1/gate", json=body, headers={"X-Device-Id": f"scenario-{s['id']}"})
    assert res.status_code == 200, res.text
    gate = res.json()
    assert gate["status"] == s["gold_status"], s["source_url"]
    assert gate["reason_code"] == s["gold_reason_code"], s["source_url"]
    for raw in RAW_IDS:
        assert raw not in res.text


# ---------------------------------------------------------------------------
# Offline: PII redaction and retrieval-query hygiene (zero Gemini)
# ---------------------------------------------------------------------------


def test_pii_redacted_before_llm_and_for_user() -> None:
    llm_view = redact(PII_NARRATIVE, for_llm=True).text
    user_view = redact(PII_NARRATIVE, for_llm=False).text
    for raw in RAW_IDS:
        assert raw not in llm_view
        assert raw not in user_view
    assert "[REDACTED_" in llm_view
    assert "[INSERT YOUR UAN]" in user_view


def test_retrieval_query_drops_pii_and_redaction_tokens() -> None:
    cleaned = sanitize_retrieval_text(PII_NARRATIVE)
    for raw in RAW_IDS:
        assert raw not in cleaned
    assert "[REDACTED" not in cleaned
    assert "[INSERT YOUR" not in cleaned
    assert "Form 19" in cleaned


@pytest.mark.xfail(
    reason="Known gap: a spaced 16-digit card number is partly masked and labelled as UAN; "
    "the last 4 digits stay visible.",
    strict=True,
)
def test_spaced_card_number_fully_masked() -> None:
    out = redact("Card 4321 8765 2109 6543 was charged.", for_llm=True).text
    assert "6543" not in out
    assert "4321" not in out


# ---------------------------------------------------------------------------
# Offline: checklist/fallback draft path through the API (zero Gemini)
# ---------------------------------------------------------------------------


def _draft(client: TestClient, body: dict[str, Any], device: str) -> dict[str, Any]:
    res = client.post("/api/v1/draft", json=body, headers={"X-Device-Id": device})
    assert res.status_code == 200, res.text
    return res.json()


def _reset_rate_limits(client: TestClient) -> None:
    """Draft + follow-up share a 3-per-hour IP limit; reset it between calls."""
    from backend.credits.rate_limit import InMemoryRateLimiter

    client.app.state.rate_limiter = InMemoryRateLimiter()


def _grant_one_pack_credit(client: TestClient, device: str) -> None:
    """Simulate one consumed pack credit, as a live Gemini pack would create."""
    from backend.config import get_settings
    from backend.credits.meter import current_period, hash_subject

    store = client.app.state.credits
    device_hash = hash_subject(device, get_settings().credit_salt)
    store._packs[(device_hash, "device", current_period())] = 1


def test_offline_draft_and_followup_have_no_raw_pii(isolated_credits: TestClient) -> None:
    client = isolated_credits
    device = "scenario-device-pii"
    s = BY_ID["E-mt10a-pii-redaction"]
    pack = _draft(client, {**s["input"], "today": s["today"]}, device)
    assert pack["llm_used"] is False
    assert pack["gate"]["status"] == s["gold_status"]
    assert pack["gate"]["reason_code"] == s["gold_reason_code"]
    assert pack["draft_body"]
    assert pack["evidence_checklist"]
    blob = json.dumps(pack)
    for raw in RAW_IDS:
        assert raw not in blob

    question = {
        "pack_id": pack["pack_id"],
        "question": "EPFO replied 'disposed as per rules' with no details. Draft a rebuttal.",
    }
    # Checklist-mode drafts do not consume a pack credit, so no follow-up credit
    # exists yet and the follow-up is refused with 402 (not a cache error).
    refused = client.post("/api/v1/followup", json=question, headers={"X-Device-Id": device})
    assert refused.status_code == 402, refused.text

    # Another browser can never read this pack.
    _reset_rate_limits(client)
    other = client.post("/api/v1/followup", json=question, headers={"X-Device-Id": "someone-else"})
    assert other.status_code == 403, other.text

    # With a pack credit present, the cached pack is read back (still zero Gemini calls).
    _reset_rate_limits(client)
    _grant_one_pack_credit(client, device)
    follow = client.post("/api/v1/followup", json=question, headers={"X-Device-Id": device})
    assert follow.status_code == 200, follow.text
    follow_pack = follow.json()
    assert follow_pack["llm_used"] is False
    assert follow_pack["pack_id"] == pack["pack_id"]
    for raw in RAW_IDS:
        assert raw not in follow.text


DRAFT_SCENARIOS = [s for s in SCENARIOS if s["id"] != "R-mt10d-complaint-before-july"]


@pytest.mark.parametrize("s", DRAFT_SCENARIOS, ids=[s["id"] for s in DRAFT_SCENARIOS])
def test_offline_draft_matches_gold_and_cites_current_law(
    isolated_credits: TestClient, s: dict[str, Any]
) -> None:
    pack = _draft(
        isolated_credits, {**s["input"], "today": s["today"]}, f"scenario-draft-{s['id']}"
    )
    assert pack["llm_used"] is False
    assert pack["gate"]["status"] == s["gold_status"], s["source_url"]
    assert pack["gate"]["reason_code"] == s["gold_reason_code"], s["source_url"]
    assert pack["draft_body"]
    track = s["input"]["track"]
    for c in pack["citations"]:
        circular = str(c["circular_no"])
        if track == "EPFO":
            assert circular.startswith("EPFO"), (s["id"], circular)
        else:
            assert not circular.startswith("EPFO"), (s["id"], circular)
        for bad in s.get("must_not_cite", []):
            assert bad.lower() not in _citation_text(c).lower(), (s["id"], circular)


# ---------------------------------------------------------------------------
# Offline: superseded-law guard (zero Gemini)
# ---------------------------------------------------------------------------


def test_temporal_filter_excludes_rbios_2021_after_july_2026() -> None:
    from ingest.loader import load_seed_chunks

    corpus = InMemoryCorpus(chunks=load_seed_chunks())
    rbi = [c for c in corpus.chunks if c.regulator == "RBI"]
    assert any(c.circular_no.startswith("RB-IOS-2021") for c in rbi), "seed must contain 2021 docs"
    after = [c for c in rbi if corpus._applicable(c, "RBI", date(2026, 7, 1))]
    assert after
    assert not any(c.circular_no.startswith("RB-IOS-2021") for c in after)
    before = [c for c in rbi if corpus._applicable(c, "RBI", date(2026, 6, 30))]
    assert any(c.circular_no.startswith("RB-IOS-2021") for c in before)


@pytest.mark.xfail(
    reason="MT-10d: retrieval dates an RBI case by bank_complaint_date (2026-06-10), so "
    "RB-IOS 2021 documents are admitted even though the Ombudsman filing happens under "
    "RB-IOS 2026. Fix: use the Ombudsman filing date (today) for RBI retrieval.",
    strict=True,
)
def test_mt10d_pre_july_bank_complaint_does_not_retrieve_rbios_2021(
    isolated_credits: TestClient,
) -> None:
    s = BY_ID["R-mt10d-complaint-before-july"]
    pack = _draft(isolated_credits, {**s["input"], "today": s["today"]}, "scenario-mt10d")
    assert pack["gate"]["applicable_scheme"] == "RB-IOS-2026"
    leaked = [c["circular_no"] for c in pack["citations"] if _is_superseded_2021(c)]
    assert not leaked, f"superseded citations: {leaked}"


# ---------------------------------------------------------------------------
# Opt-in live scenarios (Gemini quota). Skipped unless explicitly enabled.
# ---------------------------------------------------------------------------

# backend/tests/conftest.py removes GEMINI_API_KEY from the environment so offline
# tests can never call Gemini. It records whether a key was supplied in
# NIVARANDESK_GEMINI_KEY_SUPPLIED, which is what this gate reads.
LIVE_ENABLED = os.getenv("RUN_LIVE_GEMINI_SCENARIOS") == "1" and (
    bool(os.getenv("GEMINI_API_KEY")) or os.getenv("NIVARANDESK_GEMINI_KEY_SUPPLIED") == "1"
)


def _live_limit() -> int:
    try:
        return max(0, int(os.getenv("LIVE_SCENARIO_LIMIT", "3")))
    except ValueError:
        return 3


LIVE_SET = sorted((s for s in SCENARIOS if s.get("live")), key=lambda s: s["live_order"])[
    : _live_limit()
]
# parametrize needs at least one value; the placeholder is always skipped.
LIVE_PARAMS = LIVE_SET or [{"id": "no-live-scenarios"}]

live_only = pytest.mark.skipif(
    not LIVE_ENABLED,
    reason="Live Gemini scenarios are opt-in: set RUN_LIVE_GEMINI_SCENARIOS=1 and GEMINI_API_KEY.",
)


@live_only
@pytest.mark.live_scenarios
@pytest.mark.parametrize("s", LIVE_PARAMS, ids=[s["id"] for s in LIVE_PARAMS])
def test_live_scenario_end_to_end(s: dict[str, Any]) -> None:
    import httpx

    if not LIVE_SET:
        pytest.skip("LIVE_SCENARIO_LIMIT is 0")

    base = os.getenv("NIVARANDESK_LIVE_URL", "https://nivarandesk-api.onrender.com").rstrip("/")
    device = f"live-scenario-{s['id']}"
    headers = {"X-Device-Id": device}
    with httpx.Client(timeout=90) as http:
        res = http.post(f"{base}/api/v1/draft", json=s["input"], headers=headers)
        assert res.status_code == 200, res.text
        pack = res.json()
        assert pack["gate"]["status"] == s["gold_status"], s["source_url"]
        assert pack["gate"]["reason_code"] == s["gold_reason_code"], s["source_url"]

        cites = pack["citations"]
        if s["gold_status"] != "out_of_scope":
            assert cites, "expected at least one verified citation"
        track = s["input"]["track"]
        for c in cites:
            circular = str(c["circular_no"])
            if track == "EPFO":
                assert circular.startswith("EPFO"), circular
            else:
                assert not circular.startswith("EPFO"), circular
            for bad in s.get("must_not_cite", []):
                assert bad.lower() not in _citation_text(c).lower(), circular
        if track == "RBI" and s["gold_scheme"] == "RB-IOS-2026":
            assert not any(_is_superseded_2021(c) for c in cites)

        blob = json.dumps(pack)
        for raw in s.get("pii_samples", []):
            assert raw not in blob
        for pattern in PII_PATTERNS:
            assert not pattern.search(blob), f"possible PII leak: {pattern.pattern}"

        follow = http.post(
            f"{base}/api/v1/followup",
            json={
                "pack_id": pack["pack_id"],
                "question": "What documents should I attach, and what if there is no reply?",
            },
            headers=headers,
        )
        if pack["llm_used"]:
            assert follow.status_code == 200, follow.text
            for raw in s.get("pii_samples", []):
                assert raw not in follow.text
        else:
            # Checklist-mode pack (no Gemini on the server): no follow-up credit exists.
            assert follow.status_code in {200, 402}, follow.text
