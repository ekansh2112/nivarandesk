"""Deterministic text-level out-of-scope detector (zero LLM).

Runs BEFORE track-specific RBI/EPFO gates so non-RBI/EPFO grievances (insurance,
police/cyber-crime liens, SEBI, income tax/GST, non-banking consumer disputes)
are never misrouted into an RBI Ombudsman or EPFiGMS complaint draft.
"""

from __future__ import annotations

import re

from backend.gates.types import GateRequest, GateResult

# Law-enforcement / court freeze or lien: require BOTH an LEA/court signal AND a freeze/lien signal
# so legitimate bank-fraud cases where the victim ALSO filed a cyber crime complaint are NOT blocked.
_LEA_RE = re.compile(
    r"\b(cyber\s*crime|cyber\s*cell|police|law\s*enforcement|ncrp|"
    r"section\s*(?:91|102)\s*(?:crpc|cr\.?p\.?c\.?)|bnss|magistrate|court\s*order|lea\s*hold)\b",
    re.IGNORECASE,
)
_FREEZE_RE = re.compile(
    r"\b(lien|freez\w*|frozen|unfreez\w*|debit\s*freeze|account\s*(?:blocked|freeze|frozen|hold)|"
    r"hold\s*marked|attachment\s*order)\b",
    re.IGNORECASE,
)

# Insurance / IRDAI / Bima Bharosa
_INSURANCE_RE = re.compile(
    r"\b(star\s*health|hdfc\s*ergo|icici\s*lombard|niva\s*bupa|care\s*health|max\s*bupa|"
    r"bajaj\s*allianz|tata\s*aig|new\s*india\s*assurance|united\s*india\s*insurance|"
    r"oriental\s*insurance|national\s*insurance|\blic\b|irdai|bima\s*bharosa|"
    r"health\s*insurance|term\s*insurance|life\s*insurance|motor\s*insurance|car\s*insurance|"
    r"mediclaim|cashless\s*(?:claim|rejection|hospital)|\btpa\b|"
    r"insurance\s*(?:claim|policy|company|ombudsman)|pre-?existing\s*disease)\b",
    re.IGNORECASE,
)

# SEBI / Demat / Stock Broker / Mutual Fund
_SEBI_RE = re.compile(
    r"\b(sebi|scores\s*portal|demat\s*account|cdsl|nsdl|stock\s*broker|zerodha|groww|"
    r"upstox|angel\s*one|mutual\s*fund\s*(?:redemption|sip|amc)|share\s*transfer|"
    r"trading\s*account)\b",
    re.IGNORECASE,
)

# Income Tax / GST
_TAX_RE = re.compile(
    r"\b(income\s*tax\s*(?:refund|return|notice|demand|portal)|itr\s*(?:refund|processing)|"
    r"e-?nivaran|\bgst\s*(?:refund|notice|portal|registration)|cpc\s*bengaluru|tds\s*mismatch)\b",
    re.IGNORECASE,
)

# General non-banking / non-EPFO consumer & e-commerce
_CONSUMER_RE = re.compile(
    r"\b(amazon|flipkart|zomato|swiggy|meesho|myntra|airline\s*refund|flight\s*cancellation|"
    r"defective\s*product|warranty\s*claim|e-?daakhil)\b",
    re.IGNORECASE,
)
_BANK_OR_EPFO_RE = re.compile(
    r"\b(upi|imps|neft|rtgs|bank|credit\s*card|debit\s*card|chargeback|nbfc|cibil|"
    r"epfo|epf|uan|pf\s*(?:claim|transfer|withdrawal)|form\s*(?:19|13|31|10c)|ombudsman)\b",
    re.IGNORECASE,
)


# Freeze wording that is about someone else's account, not the complainant's own.
_OTHER_PARTY = (
    r"\b(?:fraudster|scammer|recipient|beneficiary|receiver|payee|accused|culprit|mule)"
    r"(?:'s|s'|’s|s’)?"
)
_OTHER_FREEZE_RES = (
    # "freeze the fraudster's account"
    re.compile(
        r"\b(?:freez\w*|froze|frozen|lien)\b(?:(?!\bmy\b)[^.!?,;]){0,30}?" + _OTHER_PARTY,
        re.IGNORECASE,
    ),
    # "the beneficiary account has not been frozen"
    re.compile(
        _OTHER_PARTY + r"(?:(?!\b(?:my|i)\b)[^.!?,;]){0,40}?\b(?:freez\w*|frozen|lien)\b",
        re.IGNORECASE,
    ),
)
# The complainant asking for a freeze ("asked the bank to freeze the account").
_FREEZE_REQUEST_RE = re.compile(
    r"\b(?:ask(?:ed|ing)?|request(?:ed|ing)?|told|urged)\b(?:(?!\bmy\b)[^.!?]){0,60}?"
    r"\bto\s+(?:immediately\s+)?(?:freeze|block|hold|mark\s+(?:a\s+)?lien)\b(?![^.!?,;]{0,30}\bmy\b)",
    re.IGNORECASE,
)


def _own_freeze_text(text: str) -> str:
    """``text`` without freeze wording that targets another party's account."""

    def drop_request(m: re.Match[str]) -> str:
        # "Police asked the bank to freeze the account" is a law-enforcement freeze.
        before = re.split(r"[.!?]|\band\b", text[: m.start()])[-1]
        return m.group(0) if _LEA_RE.search(before) else " "

    text = _FREEZE_REQUEST_RE.sub(drop_request, text)
    for pattern in _OTHER_FREEZE_RES:
        text = pattern.sub(" ", text)
    return text


def detect_out_of_scope(req: GateRequest) -> GateResult | None:
    text = (req.summary or "").strip()
    if not text:
        return None

    # 1. Police / Cyber Crime / Court account freeze or lien
    if _LEA_RE.search(text) and _FREEZE_RE.search(_own_freeze_text(text)):
        return GateResult(
            status="out_of_scope",
            track=req.track,
            reason_code="OUT_OF_SCOPE_POLICE_LIEN",
            reason=(
                "A bank account freeze or lien marked on instructions of Cyber Crime Police, "
                "a law-enforcement agency (NCRP / Section 91/102 CrPC / BNSS), or a court "
                "cannot be lifted by the RBI Ombudsman. Under RB-IOS 2026 Clause 10 / Clause 16, "
                "the bank is legally bound to honour a law-enforcement freeze until the "
                "investigating police station or competent court issues a release/defreeze order."
            ),
            rule_ref="Outside RB-IOS 2026 jurisdiction (Law-Enforcement / Court Lien)",
            source_clause=(
                "The RBI Ombudsman can only examine deficiency in service by a Regulated Entity; "
                "it has no power to quash or override a police/cyber-cell lien or court freeze."
            ),
            source_url="https://cybercrime.gov.in/",
            portal_url="https://cybercrime.gov.in/",
            portal_name="National Cyber Crime Reporting Portal / Investigating Police Station",
            applicable_scheme="OUT_OF_SCOPE_LEA_LIEN",
            recommended_channel="POLICE_OR_COURT_LIEN_RELEASE",
            next_action=(
                "1) Ask your bank in writing for the exact NCRP/complaint acknowledgement number, "
                "lien amount, investigating police station, and Investigating Officer (IO) details "
                "(your bank must share this). 2) Submit transaction proofs to the investigating "
                "Cyber Crime Police Station / IO to request a No Objection Certificate (NOC) / "
                "defreeze letter, or move an application before the competent Magistrate court."
            ),
            eligible_now=False,
        )

    # 2. Insurance (IRDAI / Bima Bharosa / Insurance Ombudsman)
    if _INSURANCE_RE.search(text):
        return GateResult(
            status="out_of_scope",
            track=req.track,
            reason_code="OUT_OF_SCOPE_INSURANCE",
            reason=(
                "Health, life, term, or motor insurance claim rejections (including Star Health, "
                "TPA, or pre-existing disease disputes) are regulated by IRDAI — NOT the Reserve "
                "Bank of India or EPFO. Filing before the RBI Ombudsman will be rejected as "
                "non-maintainable."
            ),
            rule_ref="Outside RB-IOS 2026 / EPFO jurisdiction (IRDAI Regulated)",
            source_clause=(
                "Insurance companies are regulated by IRDAI and grievances are handled via the "
                "insurer's Grievance Redressal Officer, IRDAI Bima Bharosa, and the Insurance Ombudsman."
            ),
            source_url="https://bimabharosa.irdai.gov.in/",
            portal_url="https://bimabharosa.irdai.gov.in/",
            portal_name="IRDAI Bima Bharosa / Insurance Ombudsman",
            applicable_scheme="IRDAI_INSURANCE_OMBUDSMAN",
            recommended_channel="IRDAI_BIMA_BHAROSA",
            next_action=(
                "Escalate your rejected insurance claim on IRDAI's Bima Bharosa portal "
                "(https://bimabharosa.irdai.gov.in/) or file a formal complaint with the "
                "jurisdictional Insurance Ombudsman (https://www.cioins.co.in/) with your "
                "policy copy, hospital bills, and the insurer's rejection letter."
            ),
            eligible_now=False,
        )

    # 3. SEBI / Demat / Stock Broker / Mutual Fund
    if _SEBI_RE.search(text):
        return GateResult(
            status="out_of_scope",
            track=req.track,
            reason_code="OUT_OF_SCOPE_SEBI",
            reason=(
                "Stock broker, demat (CDSL/NSDL), mutual fund, and securities-market disputes "
                "are regulated by SEBI — not the RBI Ombudsman or EPFO."
            ),
            rule_ref="Outside RB-IOS 2026 / EPFO jurisdiction (SEBI Regulated)",
            source_clause="Securities-market grievances are handled via SEBI SCORES / SMART ODR.",
            source_url="https://scores.sebi.gov.in/",
            portal_url="https://scores.sebi.gov.in/",
            portal_name="SEBI SCORES",
            applicable_scheme="SEBI_SCORES",
            recommended_channel="SEBI_SCORES",
            next_action=(
                "Lodge your complaint on SEBI SCORES (https://scores.sebi.gov.in/) or SMART ODR "
                "(https://smartodr.in/) after raising a ticket with your broker/AMC."
            ),
            eligible_now=False,
        )

    # 4. Income Tax / GST
    if _TAX_RE.search(text):
        return GateResult(
            status="out_of_scope",
            track=req.track,
            reason_code="OUT_OF_SCOPE_TAX",
            reason=(
                "Income Tax (ITR/CPC/TDS) and GST disputes are outside RBI Ombudsman and EPFO "
                "jurisdiction."
            ),
            rule_ref="Outside RB-IOS 2026 / EPFO jurisdiction (Income Tax / GST)",
            source_clause="Tax grievances are handled on Income Tax e-Nivaran / GST portal / CPGRAMS.",
            source_url="https://www.incometax.gov.in/",
            portal_url="https://www.incometax.gov.in/",
            portal_name="Income Tax e-Nivaran / CPGRAMS",
            applicable_scheme="INCOME_TAX_ENIVARAN",
            recommended_channel="INCOME_TAX_ENIVARAN",
            next_action=(
                "File a grievance under e-Nivaran on https://www.incometax.gov.in/ (or the GST "
                "grievance portal / CPGRAMS at https://pgportal.gov.in/)."
            ),
            eligible_now=False,
        )

    # 5. General non-banking / non-EPFO consumer & e-commerce disputes
    if _CONSUMER_RE.search(text) and not _BANK_OR_EPFO_RE.search(text):
        return GateResult(
            status="out_of_scope",
            track=req.track,
            reason_code="OUT_OF_SCOPE_CONSUMER",
            reason=(
                "General e-commerce, airline, or defective-product disputes without a bank/UPI/"
                "card deficiency are outside RBI Ombudsman and EPFO jurisdiction."
            ),
            rule_ref="Outside RB-IOS 2026 / EPFO jurisdiction (Consumer Protection Act, 2019)",
            source_clause="Non-banking consumer disputes go to National Consumer Helpline / e-Daakhil.",
            source_url="https://consumerhelpline.gov.in/",
            portal_url="https://consumerhelpline.gov.in/",
            portal_name="National Consumer Helpline / e-Daakhil",
            applicable_scheme="CONSUMER_PROTECTION_2019",
            recommended_channel="NATIONAL_CONSUMER_HELPLINE",
            next_action=(
                "File a complaint on the National Consumer Helpline (https://consumerhelpline.gov.in/ "
                "or call 1915) or the Consumer Commission via e-Daakhil."
            ),
            eligible_now=False,
        )

    return None
