"""Shared types for the deterministic procedural gate engine (zero LLM)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Track = Literal["EPFO", "RBI"]
GateStatus = Literal["eligible", "wait", "prerequisite_missing", "out_of_scope"]
ClaimStatus = Literal["pending", "rejected", "settled", "not_filed"]
EpfoClaimType = Literal[
    "form19",
    "form10c",
    "form31",
    "transfer",
    "kyc",
    "joint_declaration",
    "eps",
    "other",
]
RbiEntity = Literal["bank", "nbhc", "nbfc", "ppi", "cic", "hfc", "other"]


class GateRequest(BaseModel):
    track: Track
    case_date: date | None = None
    today: date | None = None
    summary: str = Field(default="", max_length=2000)

    # EPFO
    claim_type: EpfoClaimType | None = None
    claim_filed_date: date | None = None
    claim_status: ClaimStatus | None = None
    epfigms_filed: bool = False
    epfigms_closed_unsatisfactory: bool = False
    kyc_seeded: bool | None = None
    doe_present: bool | None = None
    father_name_mismatch: bool | None = None
    rejection_code: str | None = None

    # RBI
    bank_complaint_date: date | None = None
    bank_reply_received: bool = False
    bank_reply_date: date | None = None
    cause_of_action_date: date | None = None
    entity_type: RbiEntity | None = None
    already_at_ombudsman: bool = False


class GateResult(BaseModel):
    status: GateStatus
    track: Track
    reason_code: str
    reason: str
    rule_ref: str
    source_clause: str
    source_url: str
    portal_url: str
    portal_name: str
    applicable_scheme: str
    recommended_channel: str
    days_elapsed: int | None = None
    days_remaining: int | None = None
    next_action: str
    eligible_now: bool = False
    warnings: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "NivaranDesk is an independent informational drafting tool. It is not legal advice "
        "and is not affiliated with EPFO, the Government of India, or the Reserve Bank of India."
    )
