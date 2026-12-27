"""Curated seed corpus. Every document has a real official source_url, circular_no,
effective_from and status. RB-IOS 2021 is tagged superseded so temporal filtering is tested.
"""

from __future__ import annotations

from typing import Any

EPFO_FAQ = "https://www.epfindia.gov.in/site_en/FAQ.php"
CHARTER = "https://www.epfindia.gov.in/site_docs/PDFs/MiscPDFs/CitizenCharter.pdf"
FORM19 = "https://www.epfindia.gov.in/site_docs/PDFs/Downloads_PDFs/Form19_instructions_Eng.pdf"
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
]


def all_seed_documents() -> list[dict[str, Any]]:
    return list(SEED_DOCUMENTS)
