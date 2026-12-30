"""RBI RB-IOS procedural gate — 30-day RE wait, 90-day Ombudsman window, 1 July 2026 cutoff.

RB-IOS, 2026 applies to complaints received on/after 1 July 2026. Complaints received
before that date (and appeals/awards under the 2021 scheme) remain on RB-IOS, 2021.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from backend.gates.types import GateRequest, GateResult

RBIOS_2026_EFFECTIVE = date(2026, 7, 1)
RE_WAIT_DAYS = 30
OMBUDSMAN_WINDOW_DAYS = 90
LIMITATION_WARN_DAYS = 365

CMS_URL = "https://cms.rbi.org.in"
SCHEME_2026_URL = "https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf"
FAQ_2026_URL = "https://m.rbi.org.in/commonperson/English/Scripts/FAQs.aspx?Id=3407"
CRPC_EMAIL = "crpc@rbi.org.in"
NHB_URL = "https://grids.nhbonline.org.in/"
CONSUMER_HELPLINE_URL = "https://consumerhelpline.gov.in/"
RE_NODAL_PORTAL = "Regulated Entity's Principal Nodal Officer / Internal Ombudsman"

NOT_COVERED = frozenset({"hfc", "other"})
_APPEAL_INTENT_RE = re.compile(
    r"\b(appeal|appellate\s*authority|clause\s*17|clause\s*16|clause\s*15|"
    r"14\(8\)|ombudsman\s*(?:closed|rejected|award|order|decision)|"
    r"disagree\s+with\s+the\s+(?:decision|closure|award)|challenge\s+the\s+(?:award|closure|order))\b",
    re.IGNORECASE,
)
_CLAUSE_14_8_RE = re.compile(r"\b14\s*\(\s*8\s*\)", re.IGNORECASE)


def applicable_scheme(filing_date: date) -> str:
    """Scheme is chosen by the date the Ombudsman complaint would be received."""
    if filing_date >= RBIOS_2026_EFFECTIVE:
        return "RB-IOS-2026"
    return "RB-IOS-2021"


def _base(scheme: str, **kwargs: object) -> GateResult:
    source = SCHEME_2026_URL if scheme == "RB-IOS-2026" else FAQ_2026_URL
    defaults: dict[str, object] = {
        "track": "RBI",
        "applicable_scheme": scheme,
        "source_url": source,
        "portal_url": CMS_URL,
        "portal_name": "RBI CMS",
        "days_elapsed": None,
        "days_remaining": None,
        "eligible_now": False,
        "warnings": [],
    }
    defaults.update(kwargs)
    return GateResult(**defaults)  # type: ignore[arg-type]


def evaluate_rbi(req: GateRequest, today: date) -> GateResult:
    scheme = applicable_scheme(today)

    if req.entity_type in NOT_COVERED:
        return _base(
            scheme,
            status="out_of_scope",
            reason_code="ENTITY_NOT_COVERED",
            reason=(
                "RB-IOS, 2026 covers banks, specified NBFCs, non-bank PPI issuers and Credit "
                "Information Companies. Housing Finance Companies and entities outside those "
                "categories are not maintainable under Clause 10(2) / FAQ Q.13–14."
            ),
            rule_ref="RB-IOS 2026 Clause 1(3), Clause 10(2)(i); FAQ Q.13–14",
            source_clause=(
                "A grievance pertaining to customers of a Regulated Entity not included under "
                "the Scheme is excluded from the purview of the Scheme."
            ),
            recommended_channel="NOT_RB_IOS",
            portal_name=(
                "NHB Grievance Portal (GRIDS)"
                if req.entity_type == "hfc"
                else "National Consumer Helpline (NCH)"
            ),
            portal_url=NHB_URL if req.entity_type == "hfc" else CONSUMER_HELPLINE_URL,
            next_action=(
                "For HFCs, approach the NHB grievance channel. For other entities, use the "
                "regulator that actually supervises them."
            ),
        )

    wants_appeal = bool(_APPEAL_INTENT_RE.search(req.summary or ""))
    if req.already_at_ombudsman or (wants_appeal and re.search(r"\bombudsman\b", req.summary or "", re.IGNORECASE)):
        if wants_appeal:
            is_14_8 = bool(_CLAUSE_14_8_RE.search(req.summary or ""))
            if is_14_8:
                return _base(
                    scheme,
                    status="eligible",
                    eligible_now=True,
                    reason_code="OMBUDSMAN_APPEAL_CLAUSE_14_8",
                    reason=(
                        "Under RB-IOS, 2026 Clause 17(3), a formal appeal to the Appellate Authority "
                        "lies within 30 days (extendable up to 30 days on sufficient cause) against "
                        "an Award under Clause 15(1) or an appealable rejection order under Clause 16. "
                        "A closure under Clause 14(8) (including Clause 14(8)(d)) is NOT appealable "
                        "as of right under Clause 17(3); however, you can submit a representation to "
                        "the Appellate Authority Secretariat / CRPC if the closure misclassified an "
                        "appealable rejection, or pursue alternate legal remedies (Consumer Commission "
                        "or High Court writ), which RB-IOS does not bar."
                    ),
                    rule_ref="RB-IOS 2026 Clauses 14(8), 15, 16, 17(3)",
                    source_clause=(
                        "Clause 17(3): The Complainant may, aggrieved by an Award under clause 15(1), "
                        "within 30 days of the date of receipt of the Award, prefer an appeal before "
                        "the Appellate Authority (extendable by up to 30 days on sufficient cause)."
                    ),
                    portal_name="RBI CMS (Appellate Authority) / Alternate Legal Forum",
                    recommended_channel="RBI_APPELLATE_AUTHORITY",
                    next_action=(
                        "Verify whether your order is a Clause 15 Award / Clause 16 rejection "
                        "(appealable within 30 days on https://cms.rbi.org.in under Clause 17(3)) "
                        "or a non-appealable Clause 14(8)(d) closure; if Clause 14(8)(d), file a "
                        "representation to the Appellate Authority Secretariat / CRPC within 30 days "
                        "pointing out any misclassification, or approach the Consumer Commission."
                    ),
                )
            return _base(
                scheme,
                status="eligible",
                eligible_now=True,
                reason_code="ELIGIBLE_FOR_APPELLATE_AUTHORITY",
                reason=(
                    "Under RB-IOS, 2026 Clause 17(3), a Complainant aggrieved by an RBI Ombudsman "
                    "Award under Clause 15(1) (or an appealable rejection under Clause 16) may file "
                    "an appeal before the Appellate Authority within 30 days of receipt of the order "
                    "(extendable by up to 30 additional days on sufficient cause). Do NOT file a "
                    "duplicate fresh complaint."
                ),
                rule_ref="RB-IOS 2026 Clause 17(3)",
                source_clause=(
                    "The Complainant may, aggrieved by an Award under clause 15(1), within 30 days "
                    "of the date of receipt of the Award, prefer an appeal before the Appellate "
                    "Authority (extendable by up to 30 days on sufficient cause)."
                ),
                portal_name="RBI CMS (Appellate Authority)",
                recommended_channel="RBI_APPELLATE_AUTHORITY",
                next_action=(
                    "File an appeal before the Appellate Authority (Executive Director, CEPD, RBI) "
                    "via https://cms.rbi.org.in within 30 days of receiving the Award/order, "
                    "attaching the original CMS complaint number and order copy."
                ),
            )
        return _base(
            scheme,
            status="out_of_scope",
            reason_code="ALREADY_BEFORE_OMBUDSMAN",
            reason=(
                "The same grievance is already pending or was dealt with by the Office of the "
                "RBI Ombudsman. Clause 10(1)(h)–(i) makes a second complaint non-maintainable."
            ),
            rule_ref="RB-IOS 2026 Clause 10(1)(h)–(i)",
            source_clause=(
                "The complaint is not relating to the same grievance, which is already pending "
                "before, or settled or dealt with on merits by, the Office of the RBI Ombudsman."
            ),
            recommended_channel="TRACK_EXISTING",
            next_action="Track the existing CMS complaint number; do not file a duplicate.",
        )

    if req.bank_complaint_date is None:
        return _base(
            scheme,
            status="prerequisite_missing",
            reason_code="RE_COMPLAINT_MISSING",
            reason=(
                "You must first complain in writing to the Regulated Entity (bank / NBFC / PPI / "
                "CIC) and keep proof. Clause 10(1)(e) makes a direct Ombudsman complaint "
                "non-maintainable."
            ),
            rule_ref="RB-IOS 2026 Clause 10(1)(e); FAQ Q.16–17",
            source_clause=(
                "The Complainant had first made a complaint in writing or through any other mode "
                "to the Regulated Entity concerned, where proof of having made a complaint can be "
                "produced, before making a complaint under the Scheme."
            ),
            recommended_channel="COMPLAIN_TO_RE",
            portal_url=CMS_URL,
            next_action=(
                "Lodge a written/email/app complaint with the RE's official grievance channel, "
                "save the acknowledgement number, then return after 30 days (or sooner if a "
                "unsatisfactory reply arrives)."
            ),
        )

    days = (today - req.bank_complaint_date).days
    reply = req.bank_reply_received
    reply_date = req.bank_reply_date if reply else None

    if req.cause_of_action_date is not None:
        age = (req.bank_complaint_date - req.cause_of_action_date).days
        if age > LIMITATION_WARN_DAYS:
            # Official 2026 test is Limitation Act, 1963 — we surface a 1-year risk flag.
            warn = (
                f"The complaint to the RE was made {age} days after the cause of action. "
                "Clause 10(1)(l) requires the RE complaint to be within the Limitation Act, 1963. "
                "A delay beyond one year is a serious maintainability risk."
            )
            if age > 3 * 365 + 1:
                return _base(
                    scheme,
                    status="out_of_scope",
                    reason_code="BEYOND_LIMITATION",
                    reason=warn,
                    rule_ref="RB-IOS 2026 Clause 10(1)(l); Limitation Act, 1963",
                    source_clause=(
                        "The complaint to the Regulated Entity was made before the expiry of the "
                        "period of limitation prescribed under the Limitation Act, 1963, for such claims."
                    ),
                    recommended_channel="LIMITATION_RISK",
                    portal_name=RE_NODAL_PORTAL,
                    portal_url="",
                    days_elapsed=days,
                    next_action=(
                        "Take legal advice. The Ombudsman is likely to reject on limitation; a "
                        "civil remedy may still exist depending on the claim."
                    ),
                    warnings=[warn],
                )

    if not reply and days < RE_WAIT_DAYS:
        remaining = RE_WAIT_DAYS - days
        return _base(
            scheme,
            status="wait",
            reason_code="PREMATURE_UNDER_30_DAYS",
            reason=(
                f"Only {days} day(s) have passed since the RE received your complaint and no "
                f"reply is recorded. Clause 10(1)(f) requires 30 days (or a longer RBI/NPCI/"
                f"card-network timeline) before the Ombudsman will register the complaint."
            ),
            rule_ref="RB-IOS 2026 Clause 10(1)(f); FAQ Q.17",
            source_clause=(
                "The Complainant has not received any reply within 30 days or within the time "
                "specified by the Reserve Bank, NPCI, or under Card Network guidelines, if any, "
                "whichever is higher after the Regulated Entity received the complaint; or the "
                "Complainant is not satisfied with the reply / resolution provided."
            ),
            recommended_channel="WAIT_FOR_RE",
            days_elapsed=days,
            days_remaining=remaining,
            next_action=(
                f"Wait {remaining} more day(s) (until {req.bank_complaint_date + timedelta(days=RE_WAIT_DAYS):%d %b %Y}). "
                "If a reply arrives earlier and is unsatisfactory, you may file on CMS immediately."
            ),
        )

    # 90-day window: from RE-timeline expiry or last RE communication, whichever is later.
    timeline_expiry = req.bank_complaint_date + timedelta(days=RE_WAIT_DAYS)
    last_comm = reply_date or timeline_expiry
    window_anchor = max(timeline_expiry, last_comm)
    window_end = window_anchor + timedelta(days=OMBUDSMAN_WINDOW_DAYS)
    if today > window_end:
        return _base(
            scheme,
            status="out_of_scope",
            reason_code="BEYOND_90_DAY_WINDOW",
            reason=(
                f"Clause 10(1)(g) requires the Ombudsman complaint within 90 days of the RE "
                f"timeline expiry or last RE communication (window ended {window_end:%d %b %Y})."
            ),
            rule_ref="RB-IOS 2026 Clause 10(1)(g); FAQ Q.17",
            source_clause=(
                "The complaint is made to the RBI Ombudsman within 90 days from the date on which "
                "the timeline specified in sub-clause (1)(f) expires or the date of the last "
                "communication from the concerned Regulated Entity, whichever is later."
            ),
            recommended_channel="WINDOW_CLOSED",
            portal_name=RE_NODAL_PORTAL,
            portal_url="",
            days_elapsed=days,
            days_remaining=0,
            next_action=(
                "The CMS portal will likely auto-reject. Consider a representation to the RE's "
                "Internal Ombudsman / principal nodal officer, or a civil remedy."
            ),
        )

    warnings: list[str] = []
    if today < RBIOS_2026_EFFECTIVE:
        warnings.append(
            "Filing today is still under RB-IOS, 2021. From 1 July 2026 new complaints follow "
            "RB-IOS, 2026; pending 2021 complaints, appeals and awards stay on the 2021 scheme "
            "(FAQ Q.1)."
        )
    else:
        warnings.append(
            "RB-IOS, 2026 applies (effective 1 July 2026). Do not cite RB-IOS, 2021 clauses "
            "for a complaint received on or after that date."
        )

    if req.cause_of_action_date is not None:
        age = (req.bank_complaint_date - req.cause_of_action_date).days
        if age > LIMITATION_WARN_DAYS:
            warnings.append(
                "RE complaint was more than 1 year after the cause of action — Clause 10(1)(l) "
                "limitation risk. Proceed, but expect a maintainability challenge."
            )

    return _base(
        scheme,
        status="eligible",
        eligible_now=True,
        reason_code="ELIGIBLE_FOR_OMBUDSMAN",
        reason=(
            f"{days} day(s) since the RE complaint"
            + (" and a reply has been received" if reply else " with no reply")
            + f". You may file on the CMS portal under {scheme}. Proceedings are summary "
            "(Clause 14); keep proofs of the RE complaint and reply."
        ),
        rule_ref="RB-IOS 2026 Clause 10(1)(e)–(g), Clause 11, Clause 14; FAQ Q.9, Q.17",
        source_clause=(
            "The complaint may be lodged online through the portal https://cms.rbi.org.in. "
            "A complaint is maintainable if the Complainant first approached the RE and either "
            "received no reply within 30 days (or the applicable longer timeline) or is not "
            "satisfied with the reply."
        ),
        recommended_channel="RBI_CMS",
        days_elapsed=days,
        days_remaining=max(0, (window_end - today).days),
        next_action=(
            f"File on {CMS_URL} (or email {CRPC_EMAIL} / post to CRPC, Chandigarh). "
            "Attach RE acknowledgement, reply if any, and transaction proofs. No fee."
        ),
        warnings=warnings,
    )
