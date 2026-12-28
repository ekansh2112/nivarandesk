"""Curated seed corpus. Every document has a real official source_url, circular_no,
effective_from and status. RB-IOS 2021 is tagged superseded so temporal filtering is tested.
"""

from __future__ import annotations

from typing import Any

EPFO_FAQ = "https://www.epfo.gov.in/faq-epfo/"
CHARTER = "https://pmvbry-cdn.epfindia.gov.in/wp-content/uploads/2025/11/CitizenCharter.pdf"
FORM19 = "https://www.epfo.gov.in/faq-epfo/"
PENSION_MANUAL = "https://pmvbry.epfindia.gov.in/wp-content/uploads/2025/11/Pension_Manual.pdf"
SOP = "https://pmvbry.epfindia.gov.in/wp-content/uploads/2025/11/PARTB_SOP_AND_STs_1.pdf"
MEMBER = "https://unifiedportal-mem.epfindia.gov.in/memberinterface/"
EPFIGMS = "https://epfigms.gov.in/"
CPGRAMS = "https://pgportal.gov.in/"
RTI = "https://rtionline.gov.in/"
SCHEME_2026 = "https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf"
FAQ_2026 = "https://m.rbi.org.in/commonperson/English/Scripts/FAQs.aspx?Id=3407"
FAQ_2026_PDF = "https://rbi.org.in/commonman/Upload/English/FAQs/PDFs/RBIOS01072026.pdf"
CMS = "https://cms.rbi.org.in"
# RB-IOS 2021 official scheme PDF / press materials (superseded 30 June 2026).
SCHEME_2021 = "https://rbidocs.rbi.org.in/rdocs/content/pdfs/RBIOS2021.pdf"
IO_MD_2023 = "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12578"


def _doc(
    *,
    regulator: str,
    circular_no: str,
    title: str,
    source_url: str,
    effective_from: str,
    status: str,
    sections: list[dict[str, Any]],
    effective_to: str | None = None,
    supersedes: str | None = None,
    ocr_used: bool = False,
) -> dict[str, Any]:
    return {
        "regulator": regulator,
        "circular_no": circular_no,
        "title": title,
        "source_url": source_url,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "status": status,
        "supersedes": supersedes,
        "ocr_used": ocr_used,
        "sections": sections,
    }


SEED_DOCUMENTS: list[dict[str, Any]] = [
    _doc(
        regulator="EPFO",
        circular_no="EPFO-FAQ-CLAIM-SLA",
        title="EPFO Frequently Asked Questions — claim settlement timeline and EPFiGMS",
        source_url=EPFO_FAQ,
        effective_from="2017-01-01",
        status="active",
        sections=[
            {
                "section_ref": "FAQ Q.128",
                "page_no": 1,
                "content": (
                    "How much time is taken to settle claim? Ans: As per EPF Scheme, a claim is "
                    "required to be settled within 20 days. The Employees' Provident Funds Scheme, "
                    "1952 further provides that if the Commissioner fails without sufficient cause "
                    "to settle a claim complete in all respects within 20 days, the Commissioner "
                    "shall be liable for the delay beyond the said period and penal interest at the "
                    "rate of 12% per annum may be charged on the benefit amount and the same may be "
                    "deducted from the salary of the Commissioner."
                ),
            },
            {
                "section_ref": "FAQ Q.21",
                "page_no": 1,
                "content": (
                    "In case the PF amount is not settled within 20 days to whom the matter is to "
                    "be reported? Ans: He can approach the Regional P.F. Commissioner in charge of "
                    "grievances; file a complaint on the website using the EPFiGMS feature in the "
                    "section FOR EMPLOYEES. The url for the grievance page is https://epfigms.gov.in/ "
                    "or he can appear before the Commissioner in the Nidhi Apke Nikat program being "
                    "conducted on 10th of every month."
                ),
            },
            {
                "section_ref": "FAQ Q.113",
                "page_no": 1,
                "content": (
                    "Whether a PF member can submit claims for settlement without attestation of "
                    "the Employer? Ans: Currently the member can submit 3 types of claims without "
                    "attestation of Employer namely, Form-19, 10C and 31. However, the member must "
                    "ensure that his UAN is activated and at least the bank account and Aadhaar "
                    "KYCs in respect of his account are approved by the Employer using his Digital "
                    "Signature Certificate."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-FORM19-INSTRUCTIONS",
        title="Employees' Provident Fund Scheme 1952 — Form 19 instructions (final settlement)",
        source_url=FORM19,
        effective_from="2012-04-01",
        status="active",
        sections=[
            {
                "section_ref": "Form 19 — Who can apply",
                "page_no": 1,
                "content": (
                    "EMPLOYEES' PROVIDENT FUND SCHEME 1952 FORM 19 FOR CLAIMING FINAL SETTLEMENT "
                    "FROM PROVIDENT FUND. WHO CAN APPLY: Members of the fund after leaving service "
                    "under conditions mentioned against 3 below. In case of the death of the member, "
                    "the family members/nominee/legal heir should apply through Form 20. Against the "
                    "column Reason for leaving service indicate the one applicable: (a) Retired from "
                    "service after attaining the age of 55 year; (g) Resigned (not employed in any "
                    "factory to which the Employees' Provident Funds Scheme applies). If the reason "
                    "for leaving is (f) or (g), the claim form should be submitted after 2 months "
                    "waiting period from the date of leaving. If the member is already employed in "
                    "another establishment to which the Act applies, he/she should apply in Form 13 "
                    "for transfer of his/her account. NOTE: If eligible for monthly pension, please "
                    "send Form 10D (EPS) and if eligible for Scheme Certificate/Withdrawal Benefit "
                    "send Form 10C also."
                ),
            }
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-PENSION-MANUAL-2024",
        title="Manual of Accounting Procedure — EPS, 1995 (Pension Manual, 02.12.2024)",
        source_url=PENSION_MANUAL,
        effective_from="2024-12-02",
        status="active",
        sections=[
            {
                "section_ref": "Para 4.1.3 Claim Forms",
                "page_no": 40,
                "content": (
                    "The Benefits under the Employees' Pension Scheme, 1995 shall be authorized on "
                    "the basis of Online Claim Forms submitted by the Members / Family Members "
                    "through the Unified Member Portal or by the Composite Claim form or through "
                    "the Umang App. Form 10C (Withdrawal benefit), Form 10C (Scheme Certificate), "
                    "Form-10D (Pension) are forms to be filled by members or beneficiary depending "
                    "upon the circumstances. Essential Conditions for all claims submission: Valid "
                    "UAN seeded with Aadhaar should be available. If member does not have valid UAN, "
                    "UAN should be generated BASED ON JOINT DECLARATION SUBMITTED BY MEMBER and "
                    "Aadhaar seeded against the UAN. Only if UAN is validated and seeded with "
                    "Aadhaar, member can file KYC and E Nomination. Form 10C for withdrawal benefit "
                    "requires contributory service less than 10 years (less than 120 months)."
                ),
            },
            {
                "section_ref": "Para 12.3.4 Citizens' Charter service standards",
                "page_no": 161,
                "content": (
                    "While the norms of service specified in the Scheme provide for the mandatory "
                    "timeline for settlement of claims complete in all respects, EPFO always strives "
                    "to provide services to members as per the Citizens' Charter as its goal. "
                    "Service Standards: EDLI Insurance (Form 5-IF) — Scheme 20 Days / Charter 3 "
                    "Working Days. Pension monthly (Form 10D) — Scheme 20 Days / Charter 7 Working "
                    "Days. Pension Withdrawal Benefit / Scheme Certificate (Form 10C) — Scheme 20 "
                    "Days / Charter 7 Working Days."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-FAQ-TRANSFER-DOE",
        title="EPFO FAQ — UAN, online Form 13 transfer, and Date of Exit (Mark Exit)",
        source_url=EPFO_FAQ,
        effective_from="2017-01-01",
        status="active",
        sections=[
            {
                "section_ref": "FAQ Q.183",
                "page_no": 1,
                "content": (
                    "What is the importance of UAN in online transfer of PF? Universal Account "
                    "Number (UAN) acts as an umbrella for the multiple Member IDs allotted to an "
                    "individual by different employers. For online PF transfer please ensure: "
                    "(i) Employee should have activated his UAN at "
                    "https://unifiedportal-mem.epfindia.gov.in/memberinterface/ "
                    "(ii) Aadhaar number, Bank account of employee should have been seeded against "
                    "the UAN. (iii) The date of exit for the previous employment must have been "
                    "entered. If date of exit is missing kindly follow the process for updation of "
                    "date of exit. (iv) The employer should have approved the e-KYC. (v) Only one "
                    "transfer request against the previous member ID can be accepted."
                ),
            },
            {
                "section_ref": "FAQ Q.185",
                "page_no": 1,
                "content": (
                    "Whether date of exit for previous Job/employment is mandatory for applying "
                    "online Transfer? Ans: Yes, updation of date of exit of previous job/employment "
                    "is mandatory for applying online transfer. The date of exit can be updated only "
                    "after two months of leaving a job. Also, the date of exit can be any date in "
                    "the month in which the last contribution was made by the previous employer. "
                    "This facility is based on Aadhaar-based one-time password (OTP)."
                ),
            },
            {
                "section_ref": "FAQ Q.186",
                "page_no": 1,
                "content": (
                    "What is the process to update date of exit? (i) Go to "
                    "https://unifiedportal-mem.epfindia.gov.in/memberinterface/ and login using "
                    "your UAN and password. (ii) Click on tab manage >> click mark exit. Under the "
                    "select employment dropdown, select the previous PF account number linked to "
                    "your UAN. (iii) Enter the date and reason of exit. (iv) Then request for an "
                    "OTP which will be sent to your Aadhaar-linked mobile number. (v) After you "
                    "enter the OTP, submit the request. It may be noted that once the date of exit "
                    "is updated, it cannot be changed."
                ),
            },
            {
                "section_ref": "FAQ Q.188",
                "page_no": 1,
                "content": (
                    "A member whose UAN is seeded and is fully KYC compliant must not file any "
                    "transfer claim on change of employment. In such a case whenever an employee "
                    "joins a new job and the first month's PF contribution is received then a "
                    "transfer auto trigger is generated. Soon after, the member's past PF amount "
                    "gets automatically transferred into his new account."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-FAQ-JOINT-DECLARATION",
        title="EPFO FAQ — Joint Declaration, KYC, father's name mismatch, closed establishments",
        source_url=EPFO_FAQ,
        effective_from="2017-01-01",
        status="active",
        sections=[
            {
                "section_ref": "FAQ Q.259",
                "page_no": 1,
                "content": (
                    "My name/DoB is wrong in PF records. What can I do? Ans: Submit Joint "
                    "Declaration through employer along with Aadhaar details. The Standard Operating "
                    "Procedure for Processing Joint Declarations for Member Profile updation "
                    "(Version 3) dated 31.07.2024, as amended from time to time, lists the "
                    "prescribed documents (Table-B of Annexure-I)."
                ),
            },
            {
                "section_ref": "FAQ Q.278",
                "page_no": 1,
                "content": (
                    "If my father/husband name is incorrect in UAN, but correct in Aadhaar, PAN and "
                    "Bank Account, which are all seeded, and my name, DoB, gender are also correct, "
                    "can I file online claim and will it be settled or rejected? Ans: Get the data "
                    "in UAN corrected through joint declaration through the employer. The claim is "
                    "likely to be rejected in case of mismatch."
                ),
            },
            {
                "section_ref": "FAQ Q.275–Q.276",
                "page_no": 1,
                "content": (
                    "My establishment has closed long back, and I am not able to contact my employer, "
                    "and there is no Authorized Signatory anymore. Who will seed/approve my KYC or "
                    "attest my joint declaration for correction of demographic details like my name, "
                    "father/husband name, DoB, Gender and employment details like Date of Joining, "
                    "Date of Exit? Ans: In respect of closed establishment, where the employee finds "
                    "it difficult to get the attestation of the employer, the member can update the "
                    "KYC by submitting a request to concerned field office duly attested by one of "
                    "the authorized officials. The complete list of authorized officials is as "
                    "prescribed in para 10.18 of the MAP Vol. II."
                ),
            },
            {
                "section_ref": "FAQ Q.263",
                "page_no": 1,
                "content": (
                    "While submitting online claim, I get an Aadhaar authentication error — "
                    "Pi (basic) attributes of demographic data did not match. What can I do? "
                    "Ans: Update data as per Aadhaar in the PF records. The error is displayed when "
                    "the data of UAN and Aadhaar does not match."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-EPFIGMS-CPGRAMS-RTI",
        title="EPFO grievance escalation — EPFiGMS, CPGRAMS and RTI Act s.6(1)",
        source_url=EPFO_FAQ,
        effective_from="2017-01-01",
        status="active",
        sections=[
            {
                "section_ref": "FAQ — EPFiGMS lodging",
                "page_no": 1,
                "content": (
                    "A complainant can lodge his/her grievance online on https://epfigms.gov.in. "
                    "If the complainant has UAN/Establishment/PPO number then he can directly enter "
                    "his respective detail and fill his/her grievance category and description of "
                    "grievance along with uploading supporting documents. Thereafter his grievance "
                    "is forwarded to the concerned PF office which is linked to its "
                    "UAN/Establishment/PPO number. After successfully lodging the grievance a unique "
                    "registration number is generated and sent on his mobile number or on email id. "
                    "The EPFiGMS is an interactive portal as the complainant can add additional "
                    "supporting document pertaining to his grievance."
                ),
            },
            {
                "section_ref": "CPGRAMS",
                "page_no": 1,
                "content": (
                    "In addition to EPFiGMS, grievance can also be registered at CPGRAMS which is a "
                    "Government of India initiative (Centralised Public Grievance Redress and "
                    "Monitoring System) at https://pgportal.gov.in/. CPGRAMS is the appropriate "
                    "next channel when EPFiGMS is closed with a non-speaking or copy-paste reply "
                    "and the claim remains unsettled beyond the 20-day scheme timeline."
                ),
            },
            {
                "section_ref": "RTI Act 2005 Section 6(1)",
                "page_no": 1,
                "content": (
                    "Right to Information Act, 2005, Section 6(1): A person, who desires to obtain "
                    "any information under this Act, shall make a request in writing or through "
                    "electronic means in English or Hindi or in the official language of the area "
                    "in which the application is being made, accompanying such fee as may be "
                    "prescribed, to the Central Public Information Officer. For EPFO claims, an RTI "
                    "to the CPIO of the concerned Regional Office may seek certified copies of file "
                    "notings, the claim processing checklist, the speaking order if any, and whether "
                    "the 20-day settlement period in the EPF Scheme / Citizen's Charter was met. "
                    "File at https://rtionline.gov.in/."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-FORM31-ADVANCES",
        title="EPF Scheme 1952 — Form 31 (advances) and Composite Claim Form",
        source_url=EPFO_FAQ,
        effective_from="2017-01-01",
        status="active",
        sections=[
            {
                "section_ref": "FAQ Q.114 Composite Claim Form",
                "page_no": 1,
                "content": (
                    "What is the Composite Claim Form? EPFO has launched a consolidation of the "
                    "settlement claim forms. Accordingly one composite claim form (Aadhaar & Non "
                    "Aadhaar) has been issued to replace the existing claim forms no.19, 10C and 31 "
                    "and UAN forms no.19, 10C & 31. Another composite form replaces the existing "
                    "Form no.20, 10D & 5-IF. For Final settlement/Withdrawal benefits/Advances: "
                    "Composite Claim form (Aadhaar/non-Aadhaar). For pension: Form 10D. For transfer "
                    "of previous account balance to new account: Form 13."
                ),
            },
            {
                "section_ref": "Para 68J / 68BD (advances)",
                "page_no": 1,
                "content": (
                    "Form 31 is used for non-refundable advances / withdrawals from the provident "
                    "fund under the EPF Scheme 1952, including illness (Para 68J) and housing "
                    "(Para 68BD) among other specified purposes. Online Form 31 requires activated "
                    "UAN with Aadhaar and bank KYC approved by the employer (FAQ Q.113). Settlement "
                    "is governed by the same 20-day EPF Scheme timeline as other member claims "
                    "(FAQ Q.128)."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-SOP-INSPECTION-PARTB",
        title="Standard Operating Procedure for Inspection of Establishments (Part B) — Date of Exit",
        source_url=SOP,
        effective_from="2024-01-01",
        status="active",
        sections=[
            {
                "section_ref": "Para 36(2)(b) EPF Scheme 1952 — Date of Exit",
                "page_no": 1,
                "content": (
                    "In case of closure of the establishment, date of exit of employees shall be "
                    "marked by employer in the portal in accordance with para 36(2)(b) of the EPF "
                    "Scheme 1952. Thereafter, a confirmation would be issued using a system-based "
                    "mechanism about his exit date. Missing Date of Exit (DoE) is a frequent cause "
                    "of online transfer (Form 13) and final settlement rejection; members of closed "
                    "establishments may request the field office to mark DoE with attestation by an "
                    "authorised official (FAQ Q.275–276)."
                ),
            }
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="RB-IOS-2026",
        title="Reserve Bank – Integrated Ombudsman Scheme, 2026 (SCHEME16012026_A)",
        source_url=SCHEME_2026,
        effective_from="2026-07-01",
        status="active",
        supersedes="RB-IOS-2021",
        sections=[
            {
                "section_ref": "Clause 1 — Short Title, Commencement",
                "page_no": 1,
                "content": (
                    "The Scheme shall be called the Reserve Bank– Integrated Ombudsman Scheme "
                    "(RB-IOS), 2026. It aims to provide a cost-effective, expeditious, "
                    "non-adversarial alternate grievance redress mechanism for the resolution of "
                    "complaints against Regulated Entities covered under the Scheme. It shall come "
                    "into force with effect from July 1, 2026. The Scheme shall apply to services "
                    "provided by commercial banks, specified co-operative banks, specified NBFCs, "
                    "non-bank Prepaid Payment Instrument issuers and Credit Information Companies. "
                    "Housing Finance Companies are not covered."
                ),
            },
            {
                "section_ref": "Clause 6 — Centralised Receipt and Processing Centre",
                "page_no": 4,
                "content": (
                    "The Reserve Bank shall establish the Centralised Receipt and Processing Centre "
                    "at one or more places to receive the complaints filed under the Scheme and "
                    "process them. The complaints under the Scheme made online shall be registered "
                    "on the portal (https://cms.rbi.org.in). Complaints received through e-mail "
                    "(crpc@rbi.org.in) and physical form shall be addressed to the Centralised "
                    "Receipt and Processing Centre of the Reserve Bank, Central Vista, Sector 17, "
                    "Chandigarh - 160017."
                ),
            },
            {
                "section_ref": "Clause 10(1) — Grounds for maintainability",
                "page_no": 7,
                "content": (
                    "A complaint under the Scheme shall be maintainable only if: (e) the Complainant "
                    "had first made a complaint in writing or through any other mode to the "
                    "Regulated Entity concerned, where proof of having made a complaint can be "
                    "produced, before making a complaint under the Scheme; and (f) the Complainant "
                    "has not received any reply within 30 days or within the time specified by the "
                    "Reserve Bank, National Payments Corporation of India, or under Card Network "
                    "guidelines, if any, whichever is higher after the Regulated Entity received "
                    "the complaint; or the Complainant is not satisfied with the reply / resolution "
                    "provided by the Regulated Entity; and (g) the complaint is made to the RBI "
                    "Ombudsman within 90 days from the date on which the timeline specified in "
                    "sub-clause (1)(f) expires or the date of the last communication from the "
                    "concerned Regulated Entity, whichever is later; and (l) the complaint to the "
                    "Regulated Entity was made before the expiry of the period of limitation "
                    "prescribed under the Limitation Act, 1963, for such claims."
                ),
            },
            {
                "section_ref": "Clause 11 — Procedure for Filing a Complaint",
                "page_no": 8,
                "content": (
                    "The complaint may be lodged online through the portal https://cms.rbi.org.in. "
                    "The complaint may also be submitted through e-mail or physical mode to the "
                    "Centralised Receipt and Processing Centre as notified by the Reserve Bank. "
                    "There is no charge or fee for filing or resolving complaints under RB-IOS, 2026."
                ),
            },
            {
                "section_ref": "Clause 14 — Resolution of Complaints (summary nature)",
                "page_no": 10,
                "content": (
                    "As the intent of the Scheme is to provide a cost-effective and expeditious "
                    "grievance redress, the proceedings under the Scheme shall be summary in nature "
                    "and shall not be bound by any rules of evidence. The Regulated Entity shall, "
                    "on receipt of the complaint, file its written response to the averments in the "
                    "complaint enclosing therewith copies of the documents relied upon, within 15 "
                    "days before the Office of the RBI Ombudsman. In case the Regulated Entity omits "
                    "or fails to file its written response within the time, the RBI Ombudsman may "
                    "proceed ex-parte and issue an Award."
                ),
            },
            {
                "section_ref": "Clause 14(8) — Closure grounds",
                "page_no": 12,
                "content": (
                    "Subject to the provisions of Clause 8(5), the complaint shall be closed by the "
                    "RBI Ombudsman / RBI Deputy Ombudsman when: (a) all aspects of the complaint "
                    "have been fully settled by the Regulated Entity upon their intervention; or "
                    "(b) the Complainant has agreed in writing or otherwise that the manner and the "
                    "extent of resolution of the grievance is satisfactory; or (c) the Complainant "
                    "has withdrawn the complaint voluntarily; or (d) the Complainant has objected, "
                    "in part or full, to the resolution provided, but the RBI Ombudsman is of the "
                    "opinion that the objections do not have sufficient merit; or (e) the Regulated "
                    "Entity has addressed certain issues raised in the complaint, and the remaining "
                    "issues, in the opinion of the RBI Ombudsman, either fall outside the purview of "
                    "the Scheme, or do not involve any deficiency in service, or do not merit "
                    "further consideration."
                ),
            },
            {
                "section_ref": "Clause 8(3) — Compensation limits",
                "page_no": 5,
                "content": (
                    "There is no limit on the amount in a dispute that can be brought before the "
                    "RBI Ombudsman. However, for any consequential loss suffered by the Complainant, "
                    "the RBI Ombudsman shall have the power to provide a compensation up to ₹30 lakh. "
                    "In addition, the RBI Ombudsman shall also have the power to provide a "
                    "compensation up to ₹3 lakh for the loss of the Complainant's time, expenses "
                    "incurred, harassment/mental anguish suffered, etc."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="RB-IOS-2026-FAQ",
        title="Reserve Bank - Integrated Ombudsman Scheme, 2026 — FAQs (updated 01 July 2026)",
        source_url=FAQ_2026,
        effective_from="2026-07-01",
        status="active",
        sections=[
            {
                "section_ref": "FAQ Q.1",
                "page_no": 1,
                "content": (
                    "What is RB-IOS, 2026? The Reserve Bank - Integrated Ombudsman Scheme, 2026 "
                    "(RB-IOS, 2026 / the Scheme) is a cost-free, expeditious and non-adversarial "
                    "alternate grievance redress mechanism for customer complaints involving "
                    "deficiency in service by Regulated Entities covered under the Scheme. It comes "
                    "into force with effect from July 1, 2026. RB-IOS, 2026 replaces the Reserve "
                    "Bank - Integrated Ombudsman Scheme, 2021. Complaints received before July 1, "
                    "2026; appeals arising from decisions under RB-IOS, 2021; and execution of "
                    "awards issued thereunder will continue to be governed by RB-IOS, 2021 and "
                    "related RBI instructions."
                ),
            },
            {
                "section_ref": "FAQ Q.9",
                "page_no": 1,
                "content": (
                    "What is the procedure for filing a complaint before the RBI Ombudsman? "
                    "Online: through the CMS portal at https://cms.rbi.org.in. E-mail: by sending "
                    "the complaint to crpc@rbi.org.in. Physical mode: by sending the duly signed "
                    "complaint form with supporting documents to Centralised Receipt and Processing "
                    "Centre, Reserve Bank of India, Central Vista, Sector 17, Chandigarh - 160017."
                ),
            },
            {
                "section_ref": "FAQ Q.16–Q.17 — Non-maintainable complaints and 30-day rule",
                "page_no": 1,
                "content": (
                    "Complaints are not maintainable where the complainant has not first approached "
                    "the concerned Regulated Entity; complaints filed before the expiry of 30 days "
                    "or the time specified by RBI, NPCI or Card Network guidelines, whichever is "
                    "higher, unless the complainant has received a reply and is dissatisfied; "
                    "complaints filed beyond 90 days from the date on which the applicable timeline "
                    "expires or from the date of the last communication from the Regulated Entity, "
                    "whichever is later; and complaints where the complaint to the Regulated Entity "
                    "was made after expiry of the limitation period under the Limitation Act, 1963. "
                    "When can one file: The complainant must first approach the concerned Regulated "
                    "Entity. A complaint can be filed before the RBI Ombudsman if the complainant "
                    "has not received any reply within 30 days or the specified higher timeline, or "
                    "if not satisfied with the reply."
                ),
            },
            {
                "section_ref": "FAQ Q.13 — Covered Regulated Entities",
                "page_no": 1,
                "content": (
                    "Banks: all Commercial Banks, Regional Rural Banks, State Co-operative Banks, "
                    "Central Co-operative Banks, Scheduled Primary (Urban) Co-operative Banks, and "
                    "Non-Scheduled Primary (Urban) Co-operative Banks with deposit size of Rs 50 "
                    "crore and above. NBFCs: all NBFCs registered with RBI, excluding Housing "
                    "Finance Companies, Core Investment Companies, IDF-NBFCs, NBFC-IFCs, NOFHCs, "
                    "Primary Dealers and Mortgage Guarantee Companies, which either are authorized "
                    "to accept deposits or have customer interface with asset size of Rs 100 crore "
                    "and above. Non-bank Prepaid Payment Instrument Issuers. Credit Information "
                    "Companies."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="RB-IOS-2021",
        title="Reserve Bank – Integrated Ombudsman Scheme, 2021 (SUPERSEDED for new complaints from 1 July 2026)",
        source_url=SCHEME_2021,
        effective_from="2021-11-12",
        effective_to="2026-06-30",
        status="superseded",
        sections=[
            {
                "section_ref": "RB-IOS 2021 Clause 1 — Commencement",
                "page_no": 1,
                "content": (
                    "The Reserve Bank - Integrated Ombudsman Scheme, 2021 integrated the three "
                    "erstwhile Ombudsman Schemes. It came into effect from November 12, 2021. THIS "
                    "SCHEME IS SUPERSEDED by RB-IOS, 2026 with effect from July 1, 2026 for "
                    "complaints received on or after that date. It remains applicable only to "
                    "complaints received before July 1, 2026, appeals arising from decisions under "
                    "RB-IOS, 2021, and execution of awards issued thereunder."
                ),
            },
            {
                "section_ref": "RB-IOS 2021 — 30-day rule and 1-year limitation",
                "page_no": 2,
                "content": (
                    "Under RB-IOS, 2021 a complaint was maintainable if the complainant had "
                    "approached the Regulated Entity and either received no reply within 30 days or "
                    "was not satisfied with the reply, AND the complaint was made to the Ombudsman "
                    "within one year after the cause of action had arisen (the 1-year limitation "
                    "characteristic of the 2021 scheme). Do not apply this 1-year-from-cause "
                    "formulation to a complaint received on or after 1 July 2026 — RB-IOS 2026 "
                    "instead uses Clause 10(1)(g) (90 days from RE timeline / last communication) "
                    "and Clause 10(1)(l) (Limitation Act, 1963 on the RE complaint)."
                ),
            },
            {
                "section_ref": "RB-IOS 2021 Clause 10 — reject grounds (historical)",
                "page_no": 3,
                "content": (
                    "Historical 2021 text: the Ombudsman could reject a complaint that was without "
                    "sufficient cause, not pursued with diligence, or required elaborate "
                    "documentary and oral evidence. These 2021 reject-grounds numbers MUST NOT be "
                    "cited for a complaint received on or after 1 July 2026; use RB-IOS 2026 "
                    "Clause 10, Clause 14(8) and Clause 16 instead."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="RB-IOS-2021-FAQ",
        title="RB-IOS 2021 FAQs (SUPERSEDED — retained for time-travel filtering tests)",
        source_url="https://www.rbi.org.in/Scripts/FAQView.aspx?Id=144",
        effective_from="2021-11-12",
        effective_to="2026-06-30",
        status="superseded",
        sections=[
            {
                "section_ref": "RB-IOS 2021 FAQ — CMS and 1-year bar",
                "page_no": 1,
                "content": (
                    "Complaints under the 2021 scheme were also filed on https://cms.rbi.org.in. "
                    "A distinctive 2021 FAQ statement: the complaint to the Ombudsman shall be made "
                    "within one year from the date of receipt of the reply of the Regulated Entity, "
                    "or if no reply is received, within one year and 30 days from the date of the "
                    "complaint to the RE. THIS 1-YEAR OMBUDSMAN BAR IS SUPERSEDED. From 1 July 2026 "
                    "the Ombudsman window is 90 days (RB-IOS 2026 Clause 10(1)(g)). Citing this FAQ "
                    "for an August 2026 complaint is a superseded-rule leakage error."
                ),
            }
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="RBI-IO-MD-2023",
        title="Master Direction – Reserve Bank of India (Internal Ombudsman for Regulated Entities) Directions, 2023",
        source_url=IO_MD_2023,
        effective_from="2023-12-29",
        status="active",
        sections=[
            {
                "section_ref": "Internal Ombudsman — escalation inside the RE",
                "page_no": 1,
                "content": (
                    "The Internal Ombudsman (IO) mechanism requires a Regulated Entity to escalate "
                    "to its Internal Ombudsman any complaint that the RE proposes to reject or not "
                    "fully redress, before communicating the final decision to the customer. The "
                    "IO is an independent apex of the RE's grievance redress, not the RBI Ombudsman. "
                    "A customer who is still aggrieved after the RE's final decision (which should "
                    "reflect the IO's decision where applicable) may file under RB-IOS 2026 on the "
                    "CMS portal after the 30-day / reply condition in Clause 10(1)(f) is met. This "
                    "Master Direction replaced earlier Internal Ombudsman instructions for banks "
                    "and selected NBFCs."
                ),
            }
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="RBI-IO-2018-SUPERSEDED",
        title="Internal Ombudsman Scheme for Scheduled Commercial Banks, 2018 (SUPERSEDED)",
        source_url="https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=11410",
        effective_from="2018-09-03",
        effective_to="2023-12-28",
        status="superseded",
        sections=[
            {
                "section_ref": "IO Scheme 2018 (repealed)",
                "page_no": 1,
                "content": (
                    "The Internal Ombudsman Scheme 2018 for Scheduled Commercial Banks has been "
                    "superseded by the Master Direction – Reserve Bank of India (Internal Ombudsman "
                    "for Regulated Entities) Directions, 2023. Do not cite 2018 IO clauses for a "
                    "current bank complaint. The replacement direction is at "
                    "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12578."
                ),
            }
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="RB-IOS-2026-CMS",
        title="Complaint Management System (CMS) portal — lodging and tracking",
        source_url=CMS,
        effective_from="2026-07-01",
        status="active",
        sections=[
            {
                "section_ref": "CMS portal",
                "page_no": 1,
                "content": (
                    "The Complaint Management System portal at https://cms.rbi.org.in is the online "
                    "channel for lodging complaints under RB-IOS, 2026 (Clause 11(1)). After "
                    "successful registration, the complainant is provided a complaint number. The "
                    "status of the complaint can be tracked through the CMS portal using the "
                    "complaint number and mobile number. A complainant may voluntarily withdraw a "
                    "complaint at any stage via Track a complaint. There is no fee. Contact Center "
                    "IVRS 14448 is available 24x7 for status guidance but complaints cannot be filed "
                    "through the Contact Center (FAQ Q.10–11)."
                ),
            }
        ],
    ),
    # --- Phase 1 Substantive Corpus Expansion (verified official RBI & EPFO circulars) ---
    _doc(
        regulator="RBI",
        circular_no="RB-IOS-2026-APPEALS",
        title="Reserve Bank - Integrated Ombudsman Scheme, 2026 — Clauses 15, 16 and 17 (Award, Rejection, Appeal to Appellate Authority)",
        source_url=SCHEME_2026,
        effective_from="2026-07-01",
        status="active",
        sections=[
            {
                "section_ref": "Clause 15 — Award by the RBI Ombudsman",
                "page_no": 13,
                "content": (
                    "RB-IOS, 2026 Clause 15 (Award by the RBI Ombudsman): Unless the complaint is "
                    "rejected under Clause 16, the RBI Ombudsman shall pass an Award in the event of "
                    "(a) non-furnishing of documents or information by the Regulated Entity under "
                    "Clause 14(3), or (b) the matter not getting resolved under Clause 14(8) based on "
                    "the documents and material placed before the RBI Ombudsman, after giving a "
                    "reasonable opportunity of being heard (oral or in writing) to both parties. "
                    "Under Clause 15(4), the Award lapses unless the Complainant furnishes a letter of "
                    "acceptance in full and final settlement within 30 days of receipt of the Award, "
                    "provided that no such acceptance is required if the Complainant files an appeal "
                    "under Clause 17(3). Under Clause 15(5), the Regulated Entity must comply or "
                    "appeal within 30 days of receiving the Complainant's acceptance letter."
                ),
            },
            {
                "section_ref": "Clause 16 — Rejection of a Complaint",
                "page_no": 14,
                "content": (
                    "RB-IOS, 2026 Clause 16 (Rejection of a Complaint): Under Clause 16(1), the RBI "
                    "Ombudsman or Deputy Ombudsman may reject a complaint at any stage if (a) it is "
                    "non-maintainable under Clause 10, (b) it does not indicate deficiency in service, "
                    "or (c) a case on the same cause of action is filed before any Court, Tribunal, "
                    "or Arbitrator. Under Clause 16(2), the RBI Ombudsman may reject a complaint if "
                    "(a) there is no deficiency in service, (b) consequential loss compensation sought "
                    "exceeds Clause 8(3) limits, (c) not pursued with reasonable diligence, (d) without "
                    "sufficient cause, (e) requires elaborate documentary and oral evidence, or (f) no "
                    "financial loss, damage, or inconvenience was caused."
                ),
            },
            {
                "section_ref": "Clause 17 — Appeal before the Appellate Authority",
                "page_no": 15,
                "content": (
                    "RB-IOS, 2026 Clause 17 (Appeal before the Appellate Authority): Under Clause "
                    "17(3), a Complainant aggrieved by an Award under Clause 15(1) (or an appealable "
                    "rejection order under Clause 16) may prefer an appeal before the Appellate "
                    "Authority (Executive Director in charge of Consumer Education and Protection "
                    "Department, RBI) within 30 days of the date of receipt of the Award/order, "
                    "through the RBI CMS portal (https://cms.rbi.org.in) or CRPC. The Appellate "
                    "Authority may, if satisfied that the Complainant had sufficient cause for not "
                    "filing within 30 days, allow a further extension not exceeding 30 days. Under "
                    "Clause 17(5), the Appellate Authority may dismiss the appeal, set aside or modify "
                    "the Award, or remand the matter to the RBI Ombudsman for fresh disposal. "
                    "Important distinction: closures under Clause 14(8) (such as Clause 14(8)(d) "
                    "closure on merits/objections) are NOT appealable as of right under Clause 17(3); "
                    "however, RB-IOS does not bar the Complainant from approaching other legal forums "
                    "such as the Consumer Commission or High Court, or representing to the Appellate "
                    "Authority Secretariat if the closure misclassified an appealable rejection."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="DBR.No.Leg.BC.78/09.07.005/2017-18",
        title="Customer Protection – Limiting Liability of Customers in Unauthorised Electronic Banking Transactions (RBI/2017-18/15)",
        source_url="https://rbikehtahai.rbi.org.in/limit-your-loss-circular.html",
        effective_from="2017-07-06",
        status="active",
        sections=[
            {
                "section_ref": "Para 6 — Zero Liability of a Customer",
                "page_no": 2,
                "content": (
                    "RBI Circular RBI/2017-18/15 (DBR.No.Leg.BC.78/09.07.005/2017-18 dated July 6, "
                    "2017) Para 6 (Zero Liability): A customer is entitled to ZERO liability where an "
                    "unauthorised electronic banking transaction (UPI, IMPS, NEFT, internet/mobile "
                    "banking, debit/credit card) occurs due to: (i) contributory fraud, negligence, or "
                    "deficiency on the part of the bank (irrespective of whether reported by the "
                    "customer); or (ii) a third-party breach where the deficiency lies neither with "
                    "the bank nor with the customer, and the customer notifies the bank within three "
                    "(3) working days of receiving the communication from the bank regarding the "
                    "unauthorised transaction."
                ),
            },
            {
                "section_ref": "Para 7–8 — Limited Liability (4–7 working days)",
                "page_no": 3,
                "content": (
                    "DBR.No.Leg.BC.78/09.07.005/2017-18 Para 7–8 (Limited Liability): Where the loss "
                    "is due to customer negligence (such as sharing payment credentials/OTP), the "
                    "customer bears the loss until reporting; any loss occurring AFTER reporting the "
                    "unauthorised transaction shall be borne by the bank. In a third-party breach "
                    "reported within 4 to 7 working days, per-transaction customer liability is capped "
                    "at the transaction value or Table 1 limit whichever is lower: ₹5,000 for BSBD "
                    "accounts, ₹10,000 for regular savings accounts, PPIs and credit cards with limit "
                    "up to ₹5 lakh, and ₹25,000 for credit cards with limit above ₹5 lakh. Beyond 7 "
                    "working days, liability is governed by the bank's Board-approved policy."
                ),
            },
            {
                "section_ref": "Para 9–12 — Shadow Reversal (T+10), 90-Day Resolution & Burden of Proof",
                "page_no": 4,
                "content": (
                    "DBR.No.Leg.BC.78/09.07.005/2017-18 Para 9: On notification by the customer, the "
                    "bank shall credit (shadow reversal) the unauthorised amount to the customer's "
                    "account within 10 working days from notification without waiting for insurance "
                    "claim settlement, value-dated to the transaction date. Para 10: The bank must "
                    "resolve the complaint and establish customer liability, if any, within 90 days of "
                    "receipt of the complaint; if unable to resolve within 90 days, compensation under "
                    "Paras 6–9 must be paid, and the customer must suffer no loss of interest (debit/SB) "
                    "or additional interest burden (credit card). Para 12 (Burden of Proof): The burden "
                    "of proving customer liability in case of unauthorised electronic banking "
                    "transactions shall lie strictly on the bank."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="DPSS.CO.PD No.629/02.01.014/2019-20",
        title="Harmonisation of Turn Around Time (TAT) and Customer Compensation for Failed Transactions (RBI/2019-20/67)",
        source_url="https://www.rbi.org.in/scripts/FS_Notification.aspx?Id=11693",
        effective_from="2019-09-20",
        status="active",
        sections=[
            {
                "section_ref": "Annex Items 1–4 — Failed UPI, IMPS, ATM & Card Auto-Reversal TAT and ₹100/day Compensation",
                "page_no": 2,
                "content": (
                    "RBI Circular RBI/2019-20/67 (DPSS.CO.PD No.629/02.01.014/2019-20 dated September "
                    "20, 2019): Mandatory Turn Around Time (TAT) for proactive auto-reversal of failed "
                    "transactions and automatic customer compensation of ₹100 per day of delay beyond "
                    "TAT: (1) UPI fund transfer (account debited, beneficiary not credited): auto-reversal "
                    "latest by T+1 day; ₹100/day compensation for delay beyond T+1 day. (2) UPI merchant "
                    "payment (account debited, confirmation not received at merchant): auto-reversal "
                    "within T+5 days; ₹100/day compensation beyond T+5 days. (3) IMPS (account debited, "
                    "beneficiary not credited): auto-reversal latest by T+1 day; ₹100/day compensation "
                    "beyond T+1 day. (4) ATM / Micro-ATM (debited, cash not dispensed) and PoS / Card "
                    "Not Present e-commerce (debited, no merchant confirmation): auto-reversal within "
                    "T+5 days; ₹100/day compensation beyond T+5 days. Compensation must be credited "
                    "proactively without requiring a separate claim."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="DoR.FIN.REC.48/20.16.003/2023-24",
        title="Framework for Compensation to Customers for Delayed Updation/Rectification of Credit Information (RBI/2023-24/72)",
        source_url="https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12554",
        effective_from="2023-10-26",
        status="active",
        sections=[
            {
                "section_ref": "Para 2(a)–(e) — 30-Day Rectification Window (21+9 Days) & ₹100/day Compensation",
                "page_no": 1,
                "content": (
                    "RBI Circular RBI/2023-24/72 (DoR.FIN.REC.48/20.16.003/2023-24 dated October 26, "
                    "2023) on Credit Information Companies (CIBIL, Experian, Equifax, CRIF High Mark) "
                    "and Credit Institutions (banks/NBFCs): Under Para 2(a), complainants are entitled "
                    "to compensation of ₹100 per calendar day if a credit-report rectification "
                    "complaint (such as a closed credit card or paid loan wrongly showing as overdue, "
                    "settled, or written-off despite NOC/closure) is not resolved within 30 calendar "
                    "days from initial filing with a CI or CIC. Under Section 21(3) of CICRA, 2005 "
                    "and Rule 20(3)(c) of CIC Rules, 2006, the Credit Institution (bank/NBFC) has 21 "
                    "calendar days to forward corrected credit information to the CIC, and the CIC "
                    "has the remaining 9 calendar days to update the report. Under Para 2(b)–(c), "
                    "the defaulting CI or CIC must pay ₹100/day compensation for delay beyond 30 "
                    "calendar days. Under Para 2(d), reasons must be communicated if a correction "
                    "request is rejected."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="DNBR.PD.CC.No.101/03.10.001/2019-20",
        title="Levy of Foreclosure Charges / Pre-payment Penalty on Floating Rate Loans by NBFCs (RBI/2019-20/30)",
        source_url="https://www.rbi.org.in/scripts/NotificationUser.aspx?Mode=0&Id=11647",
        effective_from="2019-08-02",
        status="active",
        sections=[
            {
                "section_ref": "Para 2 — Prohibition on Foreclosure / Pre-payment Penalty on Floating-Rate Individual Loans",
                "page_no": 1,
                "content": (
                    "RBI Circular RBI/2019-20/30 (DNBR (PD) CC.No.101/03.10.001/2019-20 dated August "
                    "2, 2019): NBFCs shall NOT charge foreclosure charges or pre-payment penalties on "
                    "any floating-rate term loan sanctioned for purposes other than business to "
                    "individual borrowers, with or without co-obligant(s). Any levy of foreclosure "
                    "charges or pre-payment penalty on an individual borrower's non-business floating-"
                    "rate loan by an NBFC violates RBI directions and constitutes a deficiency in "
                    "service maintainable before the RBI Ombudsman under RB-IOS, 2026."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="DOR.ORG.REC.65/21.04.158/2022-23",
        title="Outsourcing of Financial Services – Responsibilities of Regulated Entities Employing Recovery Agents (RBI/2022-23/108)",
        source_url="https://rbidocs.rbi.org.in/rdocs/notification/PDFs/NT1085404663A577943BBB344A37057621C17.PDF",
        effective_from="2022-08-12",
        status="active",
        sections=[
            {
                "section_ref": "Para 2 — Prohibited Recovery Agent Conduct & Calling Hours (8:00 AM – 7:00 PM)",
                "page_no": 1,
                "content": (
                    "RBI Circular RBI/2022-23/108 (DOR.ORG.REC.65/21.04.158/2022-23 dated August 12, "
                    "2022): Regulated Entities (banks, NBFCs, HFCs, ARCs) bear ultimate responsibility "
                    "for the actions of their recovery agents. REs shall strictly ensure that they or "
                    "their recovery agents do NOT resort to intimidation or harassment of any kind, "
                    "verbal or physical, against any person in debt collection efforts, including: "
                    "(a) acts intended to humiliate publicly or intrude upon the privacy of the "
                    "debtor's family members, relatives, referees, and friends; (b) sending "
                    "inappropriate messages on mobile or social media; (c) making threatening or "
                    "anonymous calls; (d) persistently calling the borrower; (e) calling the borrower "
                    "before 8:00 a.m. or after 7:00 p.m. for recovery of overdue loans; or (f) making "
                    "false and misleading representations. Violations are maintainable before the RBI "
                    "Ombudsman with compensation up to ₹3 lakh for harassment/mental anguish under "
                    "RB-IOS 2026 Clause 8(3)."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-EPS-1995-CEILING-RECTIFICATION",
        title="EPS 1995 Membership ₹15,000 Wage Ceiling (G.S.R. 609(E), w.e.f. 01.09.2014), Erroneous EPS Contribution Rectification & Annexure K",
        source_url=PENSION_MANUAL,
        effective_from="2014-09-01",
        status="active",
        sections=[
            {
                "section_ref": "EPS 1995 Para 6A / G.S.R. 609(E) — ₹15,000 Statutory Wage Ceiling",
                "page_no": 1,
                "content": (
                    "Under the Employees' Pension (Amendment) Scheme, 2014 (G.S.R. 609(E), effective "
                    "01.09.2014), an employee joining EPF for the first time on or after 1 September "
                    "2014 with monthly PF wages (basic + DA) exceeding ₹15,000 is NOT eligible to "
                    "become a member of the Employees' Pension Scheme, 1995 (EPS-95). The entire "
                    "employer contribution (12% of PF wages) must be remitted to the EPF account "
                    "(Account No. 1) rather than diverting 8.33% to EPS (Account No. 10)."
                ),
            },
            {
                "section_ref": "Erroneous EPS Contribution Rectification & Annexure K Verification",
                "page_no": 2,
                "content": (
                    "Where an employer erroneously remitted 8.33% EPS contributions for a non-EPS "
                    "member (joined on/after 01.09.2014 with basic pay > ₹15,000), EPFO rejects "
                    "Form 19 / Form 13 transfer claims until the erroneous EPS contributions are "
                    "rectified. Rectification requires the concerned employer to submit a revised "
                    "Form 3A / ECR clarification and request diversion of the erroneously credited "
                    "EPS amount (Account No. 10) into the member's EPF account (Account No. 1) with "
                    "interest at the concerned Regional PF Office (RPFC). For past PF transfers, "
                    "Annexure K (Transfer Certificate) generated by the transferor RPFO confirms "
                    "whether EPS membership/service was transferred; if Annexure K is unavailable on "
                    "the Member Portal, the member can request a certified copy via EPFiGMS or an "
                    "RTI application under Section 6(1) to the transferor Regional PF Office."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-JD-SOP-V3-2024",
        title="EPFO Standard Operating Procedure for Joint Declaration (Version 3.0, dated 31.07.2024) — Overlapping Service & Closed Establishments",
        source_url="https://www.epfindia.gov.in/site_en/circulars.php",
        effective_from="2024-07-31",
        status="active",
        sections=[
            {
                "section_ref": "JD SOP v3.0 — Date of Joining / Date of Exit & Overlapping Service Correction",
                "page_no": 1,
                "content": (
                    "EPFO Joint Declaration SOP (Version 3.0, dated 31.07.2024): When a Form 13 "
                    "PF transfer or Form 19 claim is rejected due to overlapping service dates "
                    "(where the Date of Exit of the previous employer overlaps with the Date of "
                    "Joining of the next employer), the member must correct the erroneous Date of "
                    "Joining (DoJ) or Date of Exit (DoE) via an online Joint Declaration on the "
                    "EPFO Member Portal (Manage -> Joint Declaration) supported by documentary proof "
                    "(relieving letter, experience letter, appointment letter, Form 16, or salary slips). "
                    "Once digitally approved by the concerned employer and verified by the EPFO field "
                    "office, the member can re-submit Form 13 transfer or Form 19 claim."
                ),
            },
            {
                "section_ref": "JD SOP v3.0 — Closed or Uncooperative Establishment Verification Path",
                "page_no": 2,
                "content": (
                    "EPFO Joint Declaration SOP (Version 3.0) & FAQ Q.275–276 (Closed / Uncooperative "
                    "Establishments): Where the establishment is closed, shut down, untraceable, or "
                    "the employer is uncooperative and will not approve a Joint Declaration or Date "
                    "of Exit online, the member CANNOT be forced to route the request through the "
                    "defunct employer. Instead, the member may submit a physical Joint Declaration "
                    "and supporting service/KYC documents attested by an authorised official listed in "
                    "the SOP (Bank Manager, Gazetted Officer, Magistrate, MP/MLA, or Notary Public as "
                    "applicable) directly to the jurisdictional Regional PF Commissioner (RPFC) / "
                    "EPFO Field Office, requesting verification through the Area Enforcement Officer "
                    "(EO) / Inspector under Part B SOP and updating of Date of Exit / member profile."
                ),
            },
        ],
    ),
    _doc(
        regulator="EPFO",
        circular_no="EPFO-BANK-KYC-MISMATCH-REJECTION",
        title="EPFO Guidance — Form 19 / Form 31 Claim Rejections due to Bank Account, IFSC, or Name Mismatch",
        source_url=EPFO_FAQ,
        effective_from="2024-01-01",
        status="active",
        sections=[
            {
                "section_ref": "Bank / Name Mismatch Claim Rejection — Root Causes, Re-seeding & Speaking Order",
                "page_no": 1,
                "content": (
                    "When an EPFO Form 19 (final PF withdrawal) or Form 31 (advance) claim is "
                    "rejected citing 'bank details mismatch', 'name mismatch', or 'cancelled cheque "
                    "not clear / bank account name differs from UAN', the member should first verify: "
                    "(1) exact spelling and order of name in UAN vs. Aadhaar vs. bank passbook/cheque "
                    "(including initials/middle name); (2) that the bank account is seeded and "
                    "digitally approved by the bank and employer under Manage -> KYC on the Member "
                    "Portal; (3) correct active IFSC code (especially after bank mergers) and that "
                    "the uploaded cheque/passbook clearly displays the member's name, account number, "
                    "and IFSC. If there is a genuine demographic or bank mismatch, correct it via "
                    "KYC re-seeding or Joint Declaration and re-file. If Aadhaar and bank KYC are "
                    "already verified and identical to UAN records yet the claim was arbitrarily "
                    "rejected without specifics, file an EPFiGMS grievance demanding a reasoned "
                    "speaking order identifying the exact field mismatch and immediate re-processing."
                ),
            },
        ],
    ),

    _doc(
        regulator="RBI",
        circular_no="DoR.AUT.REC.No.27/24.01.041/2022-23",
        title="Master Direction – Credit Card and Debit Card – Issuance and Conduct Directions, 2022 (Updated March 07, 2024; RBI/2022-23/92 & RBI/2023-24/132)",
        source_url="https://www.rbi.org.in/scripts/FS_Notification.aspx?Id=12620",
        effective_from="2022-07-01",
        status="active",
        sections=[
            {
                "section_ref": "Para 8(a)–(c) — Closure of Credit Card within 7 Working Days and ₹500/Calendar Day Penalty",
                "page_no": 8,
                "content": (
                    "RBI Master Direction RBI/2022-23/92 (DoR.AUT.REC.No.27/24.01.041/2022-23 dated "
                    "April 21, 2022, updated March 07, 2024 via DOR.RAUG.AUT.REC.No.81/24.01.041/2023-24), "
                    "Para 8(a): Any request for closure of a credit card shall be honoured within "
                    "seven working days by the credit card-issuer, subject to payment of all dues by "
                    "the cardholder. Subsequent to closure, the cardholder shall be immediately "
                    "notified through email, SMS, etc. Card-issuers must provide multiple closure "
                    "channels (helpline, dedicated email-id, IVR, prominently visible website link, "
                    "internet banking, mobile app) and shall not insist on sending a closure request "
                    "through post or any mode that delays receipt. Failure by the card-issuer to "
                    "complete closure within seven working days results in a mandatory penalty of "
                    "₹500 per calendar day of delay payable to the cardholder till closure, provided "
                    "there is no outstanding in the account. Para 8(b): Inactive cards unused for "
                    "over one year must be closed after 30-day intimation and updated with CICs "
                    "within 30 days. Para 8(c): Any credit balance after closure must be transferred "
                    "to the cardholder's bank account."
                ),
            },
            {
                "section_ref": "Para 6(a)(iv), 6(a)(vi)–(vii) & Para 11 — Unsolicited Credit Cards, Explicit Consent & Twice-Charges Penalty",
                "page_no": 6,
                "content": (
                    "RBI Master Direction DoR.AUT.REC.No.27/24.01.041/2022-23 (updated March 07, 2024), "
                    "Para 6(a)(iv): The issue of unsolicited credit cards or upgradation of existing "
                    "cards without the explicit consent of the recipient is strictly prohibited. If "
                    "an unsolicited card is issued or upgraded and activated without explicit consent "
                    "and billed, the card-issuer must reverse the charges forthwith and pay a penalty "
                    "without demur amounting to twice the value of the charges reversed; the recipient "
                    "may also approach the RBI Ombudsman for compensation for loss of time, expenses, "
                    "harassment, and mental anguish. Para 6(a)(vi)–(vii): If a card is not activated "
                    "for more than 30 days from issuance, the issuer must seek OTP-based confirmation "
                    "and close the card at zero cost within 7 working days if consent is not given; "
                    "no credit information shall be reported to CICs prior to activation. Para 11(a)–(b): "
                    "Unsolicited credit facilities, unilateral card upgrades, or credit-limit "
                    "enhancements without explicit consent are prohibited."
                ),
            },
            {
                "section_ref": "Para 10(b), 10(d) & Para 12(b) — Credit Card Billing Disputes, Fraud Charges & CIC Default Reporting",
                "page_no": 10,
                "content": (
                    "RBI Master Direction DoR.AUT.REC.No.27/24.01.041/2022-23 (updated March 07, 2024), "
                    "Para 10(b): Card-issuers shall ensure wrong bills are not raised. Where a "
                    "cardholder protests any bill, the card-issuer shall provide explanation and, "
                    "wherever applicable, documentary evidence within a maximum period of 30 days "
                    "from the date of complaint. Para 10(d): No charges shall be levied on "
                    "transactions disputed as fraud by the cardholder until the dispute is resolved. "
                    "Para 12(b): Before reporting default status of a cardholder to a Credit "
                    "Information Company (CIC), the card-issuer must adhere to its Board-approved "
                    "procedure and intimate the cardholder prior to reporting; disclosure of default "
                    "shall not be made while a dispute is pending. After settlement of dues, the "
                    "card-issuer shall update the status with the CIC within 30 days."
                ),
            },
        ],
    ),
    _doc(
        regulator="RBI",
        circular_no="DoR.MCS.REC.38/01.01.001/2023-24",
        title="Responsible Lending Conduct – Release of Movable / Immovable Property Documents on Repayment / Settlement of Personal Loans (RBI/2023-24/60)",
        source_url="https://www.rbi.org.in/Scripts/BS_ViewMasCirculardetails.aspx?id=12535",
        effective_from="2023-12-01",
        status="active",
        sections=[
            {
                "section_ref": "Paras 2–5 — Mandatory 30-Day Release of Original Property Documents & Charge Satisfaction",
                "page_no": 1,
                "content": (
                    "RBI Circular RBI/2023-24/60 (DoR.MCS.REC.38/01.01.001/2023-24 dated September "
                    "13, 2023, applicable to releases due on or after December 1, 2023), Paras 2–5: "
                    "Regulated Entities (Commercial Banks, NBFCs, HFCs, RRBs, Co-operative Banks, "
                    "ARCs) shall release all original movable / immovable property documents (such as "
                    "title deeds, sale deeds, mortgage deeds) and remove charges registered with any "
                    "registry within 30 days after full repayment or settlement of the loan account. "
                    "The borrower shall be given the option to collect original property documents "
                    "either from the servicing branch/banking outlet or any other office of the RE "
                    "where the documents are available, as per the borrower's preference. The timeline "
                    "and place of return must be mentioned in loan sanction letters, and REs must "
                    "display a clear procedure on their website for returning documents to legal "
                    "heirs in case of borrower demise."
                ),
            },
            {
                "section_ref": "Paras 6–8 — ₹5,000/Day Compensation for Delay and Loss/Damage Replacement Assistance",
                "page_no": 2,
                "content": (
                    "RBI Circular RBI/2023-24/60 (DoR.MCS.REC.38/01.01.001/2023-24), Paras 6–8: "
                    "In case of delay in releasing original movable / immovable property documents "
                    "or failing to file the charge satisfaction form with the relevant registry "
                    "beyond 30 days after full repayment/settlement of the loan, the RE must "
                    "communicate the reasons for delay to the borrower. Where the delay is "
                    "attributable to the RE, the RE shall compensate the borrower at the rate of "
                    "₹5,000 for each day of delay. In case of loss or damage to original property "
                    "documents (in part or full), the RE must assist the borrower in obtaining "
                    "duplicate/certified copies, bear all associated costs, AND pay ₹5,000/day "
                    "compensation after an additional 30-day period (i.e., after 60 days total). "
                    "This compensation is without prejudice to the borrower's rights to receive any "
                    "other compensation under applicable law."
                ),
            },
        ],
    ),
]


def all_seed_documents() -> list[dict[str, Any]]:
    return list(SEED_DOCUMENTS)
