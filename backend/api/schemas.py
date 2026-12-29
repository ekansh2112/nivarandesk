"""Pydantic request/response models for the public API."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from backend.gates.types import ClaimStatus, EpfoClaimType, GateStatus, RbiEntity, Track
from backend.privacy.redactor import redact

DISCLAIMER = (
    "NivaranDesk is an independent informational drafting tool. It is not legal advice "
    "and is not affiliated with EPFO, the Government of India, or the Reserve Bank of India."
)


class GateIn(BaseModel):
    track: Track
    summary: str = Field(default="", max_length=2000)
    case_date: date | None = None
    today: date | None = None

    claim_type: EpfoClaimType | None = None
    claim_filed_date: date | None = None
    claim_status: ClaimStatus | None = None
    epfigms_filed: bool = False
    epfigms_closed_unsatisfactory: bool = False
    kyc_seeded: bool | None = None
    doe_present: bool | None = None
    father_name_mismatch: bool | None = None
    rejection_code: str | None = Field(default=None, max_length=80)

    bank_complaint_date: date | None = None
    bank_reply_received: bool = False
    bank_reply_date: date | None = None
    cause_of_action_date: date | None = None
    entity_type: RbiEntity | None = None
    already_at_ombudsman: bool = False

    @field_validator("summary")
    @classmethod
    def cap_and_note(cls, value: str) -> str:
        return value.strip()[:2000]


class CitationOut(BaseModel):
    chunk_id: str
    circular_no: str
    clause_ref: str
    quote: str
    source_url: str
    effective_from: str
    title: str
    verified: bool = True


class GateOut(BaseModel):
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
    days_elapsed: int | None
    days_remaining: int | None
    next_action: str
    eligible_now: bool
    warnings: list[str]
    citations: list[CitationOut] = []
    disclaimer: str = DISCLAIMER
    degraded: bool = False


class CreditsOut(BaseModel):
    period: str
    packs_remaining: int
    device_remaining: int
    ip_remaining: int
    device_limit: int
    ip_limit: int
    followups_per_pack: int
    budget_exhausted: bool = False
    budget_warning: bool = False
    free_packs_available: bool = True


class DraftIn(GateIn):
    pass


class DraftOut(BaseModel):
    pack_id: str
    gate: GateOut
    diagnosis: str
    draft_body: str
    evidence_checklist: list[str]
    escalation_ladder: list[str]
    rti_draft: str | None
    citations: list[CitationOut]
    credits: CreditsOut
    degraded: bool
    warning: str | None = None
    llm_used: bool = False
    provider: str | None = None
    disclaimer: str = DISCLAIMER


class FollowupIn(BaseModel):
    pack_id: str = Field(min_length=8, max_length=80)
    question: str = Field(min_length=4, max_length=800)


class FeedbackIn(BaseModel):
    track: Track
    helpful: bool
    comment: str | None = Field(default=None, max_length=500)
    pack_id: str | None = None


class FeedbackOut(BaseModel):
    ok: bool = True
    disclaimer: str = DISCLAIMER


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    rss_mb: float | None = None
    llm_configured: bool
    db_configured: bool
    disclaimer: str = DISCLAIMER


class MetricsOut(BaseModel):
    events: dict[str, Any]
    feedback: dict[str, Any]
    budget: dict[str, Any]
    disclaimer: str = DISCLAIMER


def redacted_summary(text: str) -> str:
    return redact(text, for_llm=True).text
