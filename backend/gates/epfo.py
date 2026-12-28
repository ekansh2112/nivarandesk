"""EPFO procedural gate — Citizen's Charter 20-day SLA, EPFiGMS → CPGRAMS → RTI.

All dates are exclusive of LLM reasoning. Boundary days (19/20/21) are unit-tested.
"""

from __future__ import annotations

import re
from datetime import date

from backend.gates.types import GateRequest, GateResult

EPFO_SLA_DAYS = 20
CITIZEN_CHARTER_URL = (
    "https://pmvbry-cdn.epfindia.gov.in/wp-content/uploads/2025/11/CitizenCharter.pdf"
)
EPFIGMS_URL = "https://epfigms.gov.in/"
CPGRAMS_URL = "https://pgportal.gov.in/"
RTI_URL = "https://rtionline.gov.in/"
MEMBER_PORTAL = "https://unifiedportal-mem.epfindia.gov.in/memberinterface/"
FAQ_URL = "https://www.epfo.gov.in/faq-epfo/"
FORM19_URL = "https://www.epfo.gov.in/faq-epfo/"

SCHEME = "EPFO-CHARTER"

_CLOSED_EST_RE = re.compile(
    r"\b(closed\s*(?:company|startup|establishment|employer|firm)|"
    r"company\s*(?:is\s*)?(?:closed|shut\s*down|defunct|wound\s*up|liquidated)|"
    r"startup\s*(?:that\s*)?(?:closed|shut\s*down|shut)|"
    r"employer\s*(?:is\s*)?(?:closed|shut\s*down|uncooperative|untraceable|absconding)|"
    r"nobody\s*left\s*to\s*approve|shut\s*down|defunct\s*(?:company|employer|establishment))\b",
    re.IGNORECASE,
)


def _is_closed_establishment(req: GateRequest) -> bool:
    return bool(_CLOSED_EST_RE.search(req.summary or ""))


def _base(**kwargs: object) -> GateResult:
    defaults: dict[str, object] = {
        "track": "EPFO",
        "applicable_scheme": SCHEME,
        "source_url": FAQ_URL,
        "portal_url": EPFIGMS_URL,
        "portal_name": "EPFiGMS",
        "days_elapsed": None,
        "days_remaining": None,
        "eligible_now": False,
        "warnings": [],
    }
    defaults.update(kwargs)
    return GateResult(**defaults)  # type: ignore[arg-type]


def evaluate_epfo(req: GateRequest, today: date) -> GateResult:
    closed_est = _is_closed_establishment(req)
    if closed_est and (
        req.father_name_mismatch
        or req.kyc_seeded is False
        or req.doe_present is False
    ):
        return _base(
            status="eligible",
            eligible_now=True,
            reason_code="CLOSED_ESTABLISHMENT_FIELD_OFFICE",
            reason=(
                "Your previous establishment is closed/shut down, so you cannot obtain online "
                "employer approval for a Joint Declaration, KYC, or Date of Exit. Under EPFO "
                "Joint Declaration SOP v3.0 (31.07.2024) and EPFO FAQ Q.275–276, submit a "
                "physical Joint Declaration and supporting documents attested by an authorised "
                "official directly to the jurisdictional Regional PF Office (RPFC) for field-"
                "office / Enforcement Officer verification."
            ),
            rule_ref="EPFO Joint Declaration SOP v3.0 (31.07.2024); EPFO FAQ Q.275–276",
            source_clause=(
                "For closed or uncooperative establishments, submit a physical Joint Declaration "
                "and attested KYC/service proof (Bank Manager, Gazetted Officer, Magistrate, or "
                "Notary Public as applicable) directly to the jurisdictional EPFO Field Office "
                "(RPFC) for verification through the Area Enforcement Officer."
            ),
            source_url=FAQ_URL,
            portal_url=EPFIGMS_URL,
            portal_name="Jurisdictional EPFO Field Office (RPFC) / EPFiGMS",
            recommended_channel="EPFO_FIELD_OFFICE_CLOSED_EST",
            next_action=(
                "Submit a physical Joint Declaration (for Date of Exit and/or profile correction) "
                "with attested identity & service proofs (relieving letter, salary slips, Form 16, "
                "Aadhaar/PAN) attested by an authorised official (e.g. Bank Manager / Gazetted "
                "Officer / Magistrate) directly to the jurisdictional RPFC, and track via EPFiGMS."
            ),
        )

    if req.father_name_mismatch:
        return _base(
            status="prerequisite_missing",
            reason_code="FATHER_NAME_MISMATCH",
            reason=(
                "Father/husband name in UAN does not match Aadhaar. EPFO FAQ 278 states the "
                "claim is likely to be rejected until the UAN is corrected through a Joint "
                "Declaration via the employer (or an authorised official for a closed establishment)."
            ),
            rule_ref="EPFO FAQ Q.278",
            source_clause=(
                "Get the data in UAN corrected through joint declaration through the employer. "
                "The claim is likely to be rejected in case of mismatch."
            ),
            source_url=FAQ_URL,
            portal_url=MEMBER_PORTAL,
            portal_name="EPFO Member e-Sewa (Joint Declaration)",
            recommended_channel="JOINT_DECLARATION",
            next_action=(
                "File a Joint Declaration with supporting KYC (Aadhaar/PAN) through your "
                "employer, then re-file the claim. Do not escalate a mismatch rejection on "
                "EPFiGMS until the profile is corrected."
            ),
        )

    if req.kyc_seeded is False:
        return _base(
            status="prerequisite_missing",
            reason_code="KYC_NOT_SEEDED",
            reason=(
                "UAN is not fully KYC-compliant (Aadhaar + bank not seeded/approved). Online "
                "Form 19 / 10C / 31 and Form 13 transfer require activated UAN with approved e-KYC."
            ),
            rule_ref="EPFO FAQ Q.113, Q.183",
            source_clause=(
                "The member must ensure that his UAN is activated and at least the bank account "
                "and Aadhaar KYCs in respect of his account are approved by the Employer."
            ),
            source_url=FAQ_URL,
            portal_url=MEMBER_PORTAL,
            portal_name="EPFO Member e-Sewa (KYC)",
            recommended_channel="SEED_KYC",
            next_action=(
                "Seed Aadhaar and bank account against the UAN on the Member Portal and get "
                "e-KYC approved. For closed establishments, submit attested KYC to the field office "
                "(FAQ Q.275)."
            ),
        )

    if req.claim_type == "transfer" and req.doe_present is False:
        return _base(
            status="prerequisite_missing",
            reason_code="DOE_MISSING",
            reason=(
                "Date of Exit of the previous employment is mandatory for an online Form 13 "
                "transfer. It can be marked on the Member Portal (Manage → Mark Exit) after two "
                "months of leaving, via Aadhaar OTP (FAQ Q.185–186)."
            ),
            rule_ref="EPFO FAQ Q.185, Q.186",
            source_clause=(
                "Updation of date of exit of previous job/employment is mandatory for applying "
                "online transfer. The date of exit can be updated only after two months of leaving "
                "a job."
            ),
            source_url=FAQ_URL,
            portal_url=MEMBER_PORTAL,
            portal_name="EPFO Member e-Sewa (Mark Exit)",
            recommended_channel="MARK_EXIT",
            next_action=(
                "Log in to the Member Portal → Manage → Mark Exit, enter DoE and reason, verify "
                "with Aadhaar OTP. DoE cannot be changed once submitted."
            ),
        )

    if req.epfigms_closed_unsatisfactory:
        return _base(
            status="eligible",
            eligible_now=True,
            reason_code="ESCALATE_CPGRAMS_RTI",
            reason=(
                "EPFiGMS has been closed without a reasoned disposal (copy-paste / non-speaking "
                "order). Next steps are CPGRAMS (pgportal.gov.in) and an RTI under Section 6(1) "
                "seeking file notings and the statutory 20-day settlement record."
            ),
            rule_ref="EPFO FAQ Q.21; RTI Act s.6(1)",
            source_clause=(
                "He can approach the Regional P.F. Commissioner in charge of grievances; file a "
                "complaint on the website using the EPFiGMS feature. If still unresolved, the "
                "Centralised Public Grievance Redress and Monitoring System (CPGRAMS) and the "
                "Right to Information Act, 2005 s.6(1) are the next statutory channels."
            ),
            source_url=FAQ_URL,
            portal_url=CPGRAMS_URL,
            portal_name="CPGRAMS",
            recommended_channel="CPGRAMS_RTI",
            next_action=(
                "File a CPGRAMS grievance naming the EPFiGMS registration number, and a parallel "
                "RTI to the CPIO of the concerned EPFO office asking for the claim file notings, "
                "rejection reason, and Citizen's Charter SLA compliance."
            ),
            warnings=["Keep the EPFiGMS closure copy; CPGRAMS and RTI both ask for it."],
        )

    if req.claim_status == "not_filed" or (
        req.claim_filed_date is None and req.claim_status in (None, "not_filed")
    ):
        if req.claim_type in ("form19", "form10c", "form31", "transfer", "eps", "kyc", "other"):
            return _base(
                status="prerequisite_missing",
                reason_code="CLAIM_NOT_FILED",
                reason=(
                    "No EPFO claim appears to have been filed yet. File the correct form on the "
                    "Member Portal first; escalation portals will not settle an unfiled claim."
                ),
                rule_ref="EPFO FAQ Q.126; Form 19 instructions",
                source_clause=(
                    "Online: If PF account is seeded with Aadhaar, PAN and Bank account is updated. "
                    "Only Composite Claim Form (Aadhaar) for PF final withdrawal, Pension withdrawal "
                    "benefits and PF non-refundable advances can be filed online."
                ),
                source_url=FORM19_URL,
                portal_url=MEMBER_PORTAL,
                portal_name="EPFO Member e-Sewa",
                recommended_channel="FILE_CLAIM",
                next_action="File Form 19 / 10C / 31 / 13 (as applicable) on the Member Portal.",
            )

    filed = req.claim_filed_date
    days: int | None = None
    if filed is not None:
        days = (today - filed).days

    if req.claim_status == "rejected":
        return _base(
            status="eligible",
            eligible_now=True,
            reason_code="REJECTED_FILE_EPFIGMS",
            reason=(
                "The claim has been rejected. File a grievance on EPFiGMS (epfigms.gov.in) quoting "
                "the rejection reason and asking for a speaking order against the Citizen's Charter "
                "and EPF Scheme 20-day settlement rule."
            ),
            rule_ref="EPFO FAQ Q.21, Q.128; EPF Scheme para 72",
            source_clause=(
                "As per EPF Scheme, a claim is required to be settled within 20 days. In case the "
                "PF amount is not settled, he can file a complaint using EPFiGMS."
            ),
            source_url=FAQ_URL,
            portal_url=EPFIGMS_URL,
            portal_name="EPFiGMS",
            recommended_channel="EPFIGMS",
            days_elapsed=days,
            days_remaining=0,
            next_action="Lodge an EPFiGMS grievance with UAN (filled locally), rejection text, and KYC proofs.",
        )

    if filed is not None and days is not None:
        if days < EPFO_SLA_DAYS and req.claim_status != "settled":
            remaining = EPFO_SLA_DAYS - days
            return _base(
                status="wait",
                reason_code="WITHIN_20_DAY_SLA",
                reason=(
                    f"The claim has been pending {days} day(s). The EPF Scheme / Citizen's Charter "
                    f"settlement window is {EPFO_SLA_DAYS} days. File EPFiGMS only after day "
                    f"{EPFO_SLA_DAYS}, unless you already have a written rejection."
                ),
                rule_ref="EPFO FAQ Q.128; Citizen's Charter; EPF Scheme para 72",
                source_clause=(
                    "As per EPF Scheme, a claim is required to be settled within 20 days. In case "
                    "the Commissioner fails without sufficient cause to settle a claim complete in "
                    "all respects within 20 days, penal interest at 12% per annum may be charged."
                ),
                source_url=FAQ_URL,
                portal_url=MEMBER_PORTAL,
                portal_name="Know Your Claim Status",
                recommended_channel="WAIT_CHARTER_SLA",
                days_elapsed=days,
                days_remaining=remaining,
                next_action=(
                    f"Wait {remaining} more day(s) (until {EPFO_SLA_DAYS} days from filing), "
                    "track status on the Member Portal, then file EPFiGMS if still pending."
                ),
            )

        if days >= EPFO_SLA_DAYS and req.claim_status != "settled":
            return _base(
                status="eligible",
                eligible_now=True,
                reason_code="SLA_BREACH_EPFIGMS",
                reason=(
                    f"The claim has been pending {days} day(s), which is at or beyond the 20-day "
                    "statutory / Citizen's Charter settlement window. File EPFiGMS now and cite "
                    "the 20-day rule and 12% penal-interest provision."
                ),
                rule_ref="EPFO FAQ Q.21, Q.128; EPF Scheme para 72",
                source_clause=(
                    "In case the PF amount is not settled within 20 days he can approach the "
                    "Regional P.F. Commissioner in charge of grievances; file a complaint on "
                    "EPFiGMS (https://epfigms.gov.in/)."
                ),
                source_url=FAQ_URL,
                portal_url=EPFIGMS_URL,
                portal_name="EPFiGMS",
                recommended_channel="EPFIGMS",
                days_elapsed=days,
                days_remaining=0,
                next_action="File EPFiGMS today. If closed without reasons, escalate to CPGRAMS + RTI.",
            )

    return _base(
        status="out_of_scope",
        reason_code="EPFO_INSUFFICIENT_FACTS",
        reason=(
            "Not enough procedural facts (claim type, filing date, or status) to apply the "
            "Citizen's Charter gate. NivaranDesk only covers member PF/EPS/EDLI claims and "
            "related KYC corrections — not employer compliance or staff matters."
        ),
        rule_ref="EPFO FAQ (scope)",
        source_clause="Member claim settlement and grievance channels as published by EPFO.",
        source_url=FAQ_URL,
        portal_url=FAQ_URL,
        portal_name="EPFO FAQ",
        recommended_channel="PROVIDE_DATES",
        next_action="Add the claim form type, date filed, and whether it is pending or rejected.",
    )
