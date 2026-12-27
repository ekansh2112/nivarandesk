from __future__ import annotations

from datetime import date

import pytest
from backend.gates.engine import evaluate_gate
from backend.gates.types import GateRequest
from evals.cases import CASES, parse_dates


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_eval_cases_gate_accuracy(case: dict) -> None:
    if "gate" not in case.get("tags", ["gate"]):
        pytest.skip("not a gate case")
    req = GateRequest.model_validate(parse_dates(case["input"]))
    result = evaluate_gate(req)
    assert result.status == case["gold_status"], (case["id"], result.reason_code, result.reason)
    assert result.reason_code == case["gold_reason_code"]
    if case.get("gold_scheme"):
        assert result.applicable_scheme == case["gold_scheme"]
    if case.get("gold_channel"):
        assert result.recommended_channel == case["gold_channel"]
    assert result.disclaimer
    assert "not affiliated" in result.disclaimer.lower()


@pytest.mark.parametrize(
    ("filed", "today", "status"),
    [
        (date(2026, 1, 1), date(2026, 1, 20), "wait"),  # 19 days
        (date(2026, 1, 1), date(2026, 1, 21), "eligible"),  # 20 days
        (date(2026, 1, 1), date(2026, 1, 22), "eligible"),  # 21 days
    ],
)
def test_epfo_sla_boundaries(filed: date, today: date, status: str) -> None:
    result = evaluate_gate(
        GateRequest(
            track="EPFO",
            claim_type="form19",
            claim_status="pending",
            claim_filed_date=filed,
            today=today,
        )
    )
    assert result.status == status


@pytest.mark.parametrize(
    ("filed", "today", "status"),
    [
        (date(2026, 8, 1), date(2026, 8, 30), "wait"),  # 29
        (date(2026, 8, 1), date(2026, 8, 31), "eligible"),  # 30
        (date(2026, 8, 1), date(2026, 9, 1), "eligible"),  # 31
    ],
)
def test_rbi_30_day_boundaries(filed: date, today: date, status: str) -> None:
    result = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=filed,
            bank_reply_received=False,
            today=today,
        )
    )
    assert result.status == status


def test_rbi_scheme_cutoff() -> None:
    june = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2026, 5, 1),
            bank_reply_received=True,
            today=date(2026, 6, 30),
        )
    )
    july = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2026, 5, 1),
            bank_reply_received=True,
            today=date(2026, 7, 1),
        )
    )
    assert june.applicable_scheme == "RB-IOS-2021"
    assert july.applicable_scheme == "RB-IOS-2026"


def test_leap_year_feb29() -> None:
    wait = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2024, 2, 29),
            bank_reply_received=False,
            today=date(2024, 3, 29),
        )
    )
    elig = evaluate_gate(
        GateRequest(
            track="RBI",
            entity_type="bank",
            bank_complaint_date=date(2024, 2, 29),
            bank_reply_received=False,
            today=date(2024, 3, 30),
        )
    )
    assert wait.status == "wait"
    assert wait.days_elapsed == 29
    assert elig.status == "eligible"
    assert elig.days_elapsed == 30
