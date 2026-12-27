from __future__ import annotations

from fastapi.testclient import TestClient


def test_healthz_zero_llm(client: TestClient) -> None:
    res = client.get("/healthz")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["service"] == "NivaranDesk"
    assert body["llm_configured"] is False
    assert "not affiliated" in body["disclaimer"].lower()


def test_gate_epfo_zero_llm(client: TestClient) -> None:
    res = client.post(
        "/api/v1/gate",
        json={
            "track": "EPFO",
            "claim_type": "form19",
            "claim_status": "pending",
            "claim_filed_date": "2026-01-01",
            "today": "2026-02-01",
            "summary": "Form 19 pending more than 20 days. UAN 100012345678 should be scrubbed.",
        },
        headers={"X-Device-Id": "test-device-1"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "eligible"
    assert body["recommended_channel"] == "EPFIGMS"
    assert "100012345678" not in res.text
    assert body["portal_url"].startswith("https://")


def test_gate_rbi_wait(client: TestClient) -> None:
    res = client.post(
        "/api/v1/gate",
        json={
            "track": "RBI",
            "entity_type": "bank",
            "bank_complaint_date": "2026-08-01",
            "bank_reply_received": False,
            "today": "2026-08-10",
            "summary": "UPI debit, bank has not replied.",
        },
        headers={"X-Device-Id": "test-device-2"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "wait"
    assert body["applicable_scheme"] == "RB-IOS-2026"
    assert "cms.rbi.org.in" in body["portal_url"]


def test_draft_degrades_without_llm_and_returns_pack(isolated_credits: TestClient) -> None:
    client = isolated_credits
    res = client.post(
        "/api/v1/draft",
        json={
            "track": "EPFO",
            "claim_type": "form19",
            "claim_status": "rejected",
            "today": "2026-08-01",
            "summary": "Rejected for father's name mismatch after Joint Declaration pending.",
            "father_name_mismatch": True,
        },
        headers={"X-Device-Id": "test-device-3"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["pack_id"]
    assert body["degraded"] is True
    assert body["llm_used"] is False
    assert "[INSERT YOUR" in body["draft_body"]
    assert body["evidence_checklist"]
    assert body["escalation_ladder"]


def test_followup_unknown_pack(isolated_credits: TestClient) -> None:
    client = isolated_credits
    res = client.post(
        "/api/v1/followup",
        json={"pack_id": "00000000-0000-0000-0000-000000000000", "question": "Shorten it."},
        headers={"X-Device-Id": "follow-device"},
    )
    assert res.status_code == 404


def test_credits_endpoint(isolated_credits: TestClient) -> None:
    client = isolated_credits
    res = client.get("/api/v1/credits", headers={"X-Device-Id": "fresh-device"})
    assert res.status_code == 200
    body = res.json()
    assert body["packs_remaining"] == 3
    assert body["device_limit"] == 3
    assert body["ip_limit"] == 9


def test_feedback_and_metrics(client: TestClient) -> None:
    res = client.post(
        "/api/v1/feedback",
        json={"track": "EPFO", "helpful": True, "comment": "UAN 100012345678 leaked?"},
    )
    assert res.status_code == 200
    metrics = client.get("/api/v1/metrics")
    assert metrics.status_code == 200
    body = metrics.json()
    assert body["feedback"]["total"] >= 1
    stored = client.app.state.feedback_mem
    if stored:
        assert "100012345678" not in (stored[-1]["comment"] or "")


def test_input_cap_rejected(client: TestClient) -> None:
    res = client.post(
        "/api/v1/gate",
        json={"track": "EPFO", "summary": "x" * 2001},
        headers={"X-Device-Id": "cap"},
    )
    assert res.status_code == 422


def test_cors_preflight(client: TestClient) -> None:
    res = client.options(
        "/api/v1/gate",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert res.status_code in {200, 204}
    assert "access-control-allow-origin" in {k.lower() for k in res.headers}


def test_budget_exhaustion_falls_back(isolated_credits: TestClient) -> None:
    client = isolated_credits
    # Fill the cap with a reservation.
    import asyncio

    async def _fill() -> None:
        await client.app.state.budget.reserve(
            endpoint="draft", model="gemini-3.5-flash-lite", cost_inr=750
        )

    asyncio.get_event_loop().run_until_complete(_fill()) if False else None
    # Use the running loop via TestClient's app state synchronously:
    store = client.app.state.budget
    store.rows["cap"] = {
        "id": "cap",
        "period": __import__("backend.credits.meter", fromlist=["current_period"]).current_period(),
        "endpoint": "draft",
        "model": "x",
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_inr": 750.0,
        "status": "settled",
        "created_at": __import__("datetime").datetime.now(__import__("datetime").UTC),
    }
    res = client.post(
        "/api/v1/draft",
        json={
            "track": "RBI",
            "entity_type": "bank",
            "bank_complaint_date": "2026-07-01",
            "bank_reply_received": True,
            "today": "2026-08-01",
            "summary": "Bank refused to reverse unauthorised UPI debit.",
        },
        headers={"X-Device-Id": "budget-device"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["degraded"] is True
    assert "used up" in (body.get("warning") or "").lower() or body["credits"]["budget_exhausted"]
