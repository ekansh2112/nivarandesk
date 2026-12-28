"""Table-driven procedural gate. Zero LLM. 100% branch-coverable."""

from __future__ import annotations

from datetime import date

from backend.gates.epfo import evaluate_epfo
from backend.gates.rbi import evaluate_rbi
from backend.gates.scope import detect_out_of_scope
from backend.gates.types import GateRequest, GateResult

DISCLAIMER = (
    "NivaranDesk is an independent informational drafting tool. It is not legal advice "
    "and is not affiliated with EPFO, the Government of India, or the Reserve Bank of India."
)


def evaluate_gate(req: GateRequest, *, today: date | None = None) -> GateResult:
    as_of = today or req.today or date.today()
    oos = detect_out_of_scope(req)
    if oos is not None:
        oos.disclaimer = DISCLAIMER
        return oos
    if req.track == "EPFO":
        result = evaluate_epfo(req, as_of)
    elif req.track == "RBI":
        result = evaluate_rbi(req, as_of)
    else:
        result = GateResult(
            status="out_of_scope",
            track="EPFO",
            reason_code="UNKNOWN_TRACK",
            reason="Unknown regulator track.",
            rule_ref="n/a",
            source_clause="n/a",
            source_url="https://www.epfindia.gov.in/",
            portal_url="https://www.epfindia.gov.in/",
            portal_name="n/a",
            applicable_scheme="n/a",
            recommended_channel="n/a",
            next_action="Choose EPFO or RBI.",
        )
    result.disclaimer = DISCLAIMER
    return result
