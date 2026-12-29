#!/usr/bin/env python3
"""Generate the deterministic synthetic LexGround contract corpus.

Usage (from the repository root)::

    uv run python tools/gen_corpus.py --seed 42 --version corpus_v1

The generator builds 12 synthetic text-based PDFs (2 NDA, 3 MSA, 3 SaaS,
2 employment, 2 lease) plus ``manifest.json`` under
``evals/datasets/<version>/``. Page text, page spans and clause metadata are
declared by the generator from the authored source content, never derived from
parser output. PDF metadata and bytes are deterministic; regeneration yields
byte-identical PDFs, manifest, extracted text and page maps.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.pdf_writer import build_pdf  # noqa: E402

DATASET_ROOT = ROOT / "evals" / "datasets"
VERSION_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
MAX_LINE_LENGTH = 78

CONTRACT_LABELS: dict[str, str] = {
    "nda": "Mutual Non-Disclosure Agreement",
    "msa": "Master Services Agreement",
    "saas": "SaaS Subscription Agreement",
    "employment": "Employment Agreement",
    "lease": "Commercial Lease Agreement",
}

SPEC_ORDER: tuple[tuple[str, str], ...] = (
    ("nda", "01"),
    ("nda", "02"),
    ("msa", "01"),
    ("msa", "02"),
    ("msa", "03"),
    ("saas", "01"),
    ("saas", "02"),
    ("saas", "03"),
    ("employment", "01"),
    ("employment", "02"),
    ("lease", "01"),
    ("lease", "02"),
)

PARTY_PAIRS: tuple[tuple[str, str], ...] = (
    ("Northwind Synthetic Labs Inc.", "Cedar Ridge Analytics LLC"),
    ("Atlas Model Works Inc.", "Beacon Hill Data Corp."),
    ("Harborlight Software Inc.", "Quarry Systems LLC"),
    ("Summit Grid Technologies Inc.", "Willow Creek Operations LLC"),
    ("Redwood Compute Inc.", "Maple Street Holdings LLC"),
    ("Bluewater Platforms Inc.", "Orchard Lane Services LLC"),
    ("Pinecrest Robotics Inc.", "Granite Bay Consulting LLC"),
    ("Clearwater Instruments Inc.", "Silver Birch Logistics LLC"),
    ("Eastgate Cloud Inc.", "Meadowbrook Partners LLC"),
    ("Stonebridge Systems Inc.", "Riverbend Supply LLC"),
    ("Lakeshore Digital Inc.", "Copperfield Ventures LLC"),
    ("Highland Precision Inc.", "Sunfield Processing LLC"),
)

EFFECTIVE_DATES: tuple[str, ...] = (
    "2026-01-15",
    "2026-02-01",
    "2026-03-10",
    "2026-04-22",
    "2026-05-05",
    "2026-06-18",
    "2026-07-07",
    "2026-08-19",
)

GOVERNING_LAWS: tuple[str, ...] = (
    "New York",
    "Delaware",
    "California",
    "Texas",
    "Illinois",
    "Massachusetts",
)

NOTICE_DAYS: tuple[str, ...] = ("15", "30", "45", "60")
PAYMENT_DAYS: tuple[str, ...] = ("15", "30", "45")
CONFIDENTIALITY_YEARS: tuple[str, ...] = ("3", "5")
LIABILITY_CAPS: tuple[str, ...] = (
    "fees paid in the twelve (12) months preceding the claim",
    "fees paid in the six (6) months preceding the claim",
    "the total amount paid under this Agreement during the preceding twelve (12) months",
)
TERM_YEARS: tuple[str, ...] = ("2", "3", "4")
SLA_LEVELS: tuple[str, ...] = ("99.5%", "99.9%")
NON_COMPETE_MONTHS: tuple[str, ...] = ("6", "12")
ESCALATIONS: tuple[str, ...] = ("3%", "4%", "the Consumer Price Index increase capped at 5%")


@dataclass(frozen=True)
class ClauseSpec:
    """One declared clause, rendered as one page (or part of one page)."""

    suffix: str
    category: str
    heading: str
    paragraphs: tuple[str, ...]


@dataclass(frozen=True)
class ClauseRecord:
    clause_id: str
    category: str
    page_no: int
    char_start: int
    char_end: int


@dataclass(frozen=True)
class PageRecord:
    page_no: int
    text: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class DocumentRecord:
    fixture_id: str
    fixture_code: str
    contract_type: str
    title: str
    parties: tuple[str, str]
    effective_date: str
    governing_law: str
    filename: str
    sha256: str
    pages: tuple[PageRecord, ...]
    clauses: tuple[ClauseRecord, ...]

    @property
    def doc_id(self) -> str:
        return f"doc_{self.sha256}"

    @property
    def page_count(self) -> int:
        return len(self.pages)


def _pick(seed: int, key: str, options: tuple[str, ...]) -> str:
    digest = hashlib.sha256(f"{seed}:{key}".encode()).digest()
    return options[int.from_bytes(digest[:8], "big") % len(options)]


def wrap_text(text: str, width: int = MAX_LINE_LENGTH) -> list[str]:
    """Wrap a paragraph to fixed-width ASCII lines deterministically."""
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= width:
            current = f"{current} {word}"
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _nda_clauses(ctx: dict[str, str]) -> list[ClauseSpec]:
    return [
        ClauseSpec(
            suffix="parties",
            category="parties",
            heading="1. PARTIES AND EFFECTIVE DATE",
            paragraphs=(
                (
                    f"This synthetic Mutual Non-Disclosure Agreement is entered into on "
                    f"{ctx['date']} between {ctx['party_a']} and {ctx['party_b']} "
                    f"(each a Party and together the Parties)."
                ),
                (
                    "The Parties wish to evaluate a potential business relationship and "
                    "may disclose confidential information to each other for that purpose."
                ),
            ),
        ),
        ClauseSpec(
            suffix="definitions",
            category="definitions",
            heading="2. DEFINITIONS AND CONFIDENTIAL INFORMATION",
            paragraphs=(
                (
                    "Confidential Information means non-public business, technical, "
                    "financial, or legal information disclosed by one Party to the other, "
                    "whether orally, in writing, or by inspection of tangible objects."
                ),
                (
                    "Confidential Information includes product roadmaps, source code, "
                    "customer lists, pricing, security materials, and the existence and "
                    "terms of the Parties' discussions."
                ),
            ),
        ),
        ClauseSpec(
            suffix="obligations",
            category="confidentiality",
            heading="3. OBLIGATIONS OF RECEIVING PARTY",
            paragraphs=(
                (
                    "The Receiving Party shall use Confidential Information solely to "
                    "evaluate the potential business relationship and shall protect it "
                    "using at least reasonable care."
                ),
                (
                    "The Receiving Party may disclose Confidential Information only to "
                    "its personnel and advisors who have a need to know and are bound by "
                    "confidentiality obligations at least as protective as this Agreement."
                ),
            ),
        ),
        ClauseSpec(
            suffix="exclusions",
            category="exclusions",
            heading="4. EXCLUSIONS AND COMPELLED DISCLOSURE",
            paragraphs=(
                (
                    "Confidential Information does not include information that the "
                    "Receiving Party can demonstrate was already known without a duty of "
                    "confidence, is publicly available without breach, or is independently "
                    "developed without use of the disclosed information."
                ),
                (
                    "The Receiving Party may disclose Confidential Information if required "
                    "by law or court order, provided it gives prompt notice where lawful "
                    "and limits the disclosure to the required scope."
                ),
            ),
        ),
        ClauseSpec(
            suffix="term",
            category="term",
            heading="5. TERM, RETURN, AND REMEDIES",
            paragraphs=(
                (
                    f"This Agreement begins on {ctx['date']} and continues for "
                    f"{ctx['confidentiality_years']} years, after which confidentiality "
                    "obligations survive for information disclosed before expiration."
                ),
                (
                    "Upon written request, the Receiving Party shall return or destroy the "
                    "Disclosing Party's Confidential Information and certify destruction in "
                    "writing, except for retained archival copies required by law."
                ),
                (
                    "The Parties acknowledge that unauthorized disclosure may cause "
                    "irreparable harm and that injunctive relief is an appropriate remedy, "
                    "subject to the limitations in this Agreement."
                ),
            ),
        ),
        ClauseSpec(
            suffix="governing-law",
            category="governing_law",
            heading="6. GOVERNING LAW, NOTICES, AND SIGNATURES",
            paragraphs=(
                (
                    f"This Agreement is governed by the laws of the State of "
                    f"{ctx['governing_law']}, without regard to conflict-of-law rules. "
                    f"Notices must be in writing and delivered with at least "
                    f"{ctx['notice_days']} days' advance notice where practicable."
                ),
                (
                    "IN WITNESS WHEREOF, the Parties have executed this synthetic "
                    "instrument on the effective date."
                ),
                f"{ctx['party_a']} By: ____________________ Name: Synthetic Signatory",
                f"{ctx['party_b']} By: ____________________ Name: Synthetic Signatory",
            ),
        ),
    ]


def _msa_clauses(ctx: dict[str, str]) -> list[ClauseSpec]:
    return [
        ClauseSpec(
            suffix="parties",
            category="parties",
            heading="1. PARTIES AND EFFECTIVE DATE",
            paragraphs=(
                (
                    f"This synthetic Master Services Agreement is entered into on "
                    f"{ctx['date']} between {ctx['party_a']} (Customer) and "
                    f"{ctx['party_b']} (Supplier)."
                ),
                (
                    "The Parties agree that Supplier will provide the professional "
                    "services described in one or more statements of work."
                ),
            ),
        ),
        ClauseSpec(
            suffix="definitions",
            category="definitions",
            heading="2. DEFINITIONS AND INTERPRETATION",
            paragraphs=(
                (
                    "Services means the professional services described in an executed "
                    "statement of work. Deliverables means the work product identified "
                    "as a deliverable in that statement of work."
                ),
                (
                    "Statement of Work means a written document signed by both Parties "
                    "that references this Agreement and describes scope, schedule, fees, "
                    "and acceptance criteria for the Services."
                ),
            ),
        ),
        ClauseSpec(
            suffix="services",
            category="services",
            heading="3. SERVICES AND DELIVERABLES",
            paragraphs=(
                (
                    "Supplier shall perform the Services with reasonable skill and care, "
                    "in accordance with applicable law and the agreed statement of work, "
                    "and shall assign qualified personnel to the engagement."
                ),
                (
                    "Customer shall provide timely access to information, systems, and "
                    "personnel reasonably required for Supplier to perform the Services."
                ),
            ),
        ),
        ClauseSpec(
            suffix="fees",
            category="fees",
            heading="4. FEES, INVOICING, AND PAYMENT",
            paragraphs=(
                (
                    f"Customer shall pay the fees stated in each statement of work. "
                    f"Supplier shall submit invoices monthly, and Customer shall pay "
                    f"undisputed invoices within {ctx['payment_days']} days of receipt."
                ),
                (
                    "Fees are exclusive of taxes. Late undisputed amounts may accrue "
                    "interest at the lesser of 1% per month or the maximum rate permitted "
                    "by applicable law."
                ),
            ),
        ),
        ClauseSpec(
            suffix="confidentiality",
            category="confidentiality",
            heading="5. CONFIDENTIALITY AND DATA PROTECTION",
            paragraphs=(
                (
                    "Each Party shall protect the other Party's Confidential Information "
                    "using reasonable care and use it only to perform or receive the "
                    "Services. This obligation continues for "
                    f"{ctx['confidentiality_years']} years after disclosure."
                ),
                (
                    "Supplier shall process Customer personal data only on documented "
                    "instructions, implement appropriate technical safeguards, and notify "
                    "Customer of any confirmed unauthorized access without undue delay."
                ),
            ),
        ),
        ClauseSpec(
            suffix="intellectual-property",
            category="ip",
            heading="6. INTELLECTUAL PROPERTY",
            paragraphs=(
                (
                    "Customer retains ownership of its pre-existing materials and data. "
                    "Supplier retains ownership of its pre-existing tools, methodologies, "
                    "and background intellectual property."
                ),
                (
                    "Upon full payment, Customer receives a worldwide, non-exclusive "
                    "license to use Deliverables for its internal business purposes. "
                    "Supplier grants no rights to third-party open-source components "
                    "except as stated in the statement of work."
                ),
            ),
        ),
        ClauseSpec(
            suffix="liability",
            category="liability",
            heading="7. LIABILITY AND INDEMNITY",
            paragraphs=(
                (
                    f"Except for excluded claims, each Party's aggregate liability is "
                    f"limited to {ctx['liability_cap']}."
                ),
                (
                    "Supplier shall indemnify Customer against third-party claims that "
                    "Supplier's technology infringes intellectual property rights, "
                    "provided Customer gives prompt notice and reasonable cooperation. "
                    "Neither Party is liable for indirect or consequential damages."
                ),
            ),
        ),
        ClauseSpec(
            suffix="termination",
            category="termination",
            heading="8. TERM AND TERMINATION",
            paragraphs=(
                (
                    f"This Agreement starts on {ctx['date']} and continues for "
                    f"{ctx['term_years']} years, renewing automatically for successive "
                    "twelve-month periods unless either Party gives written notice."
                ),
                (
                    f"Either Party may terminate for material breach if the breach remains "
                    f"uncured for {ctx['notice_days']} days after written notice. "
                    "Customer may terminate a statement of work for convenience with "
                    "written notice and payment for Services performed."
                ),
            ),
        ),
        ClauseSpec(
            suffix="governing-law",
            category="governing_law",
            heading="9. GOVERNING LAW, NOTICES, AND SIGNATURES",
            paragraphs=(
                (
                    f"This Agreement is governed by the laws of the State of "
                    f"{ctx['governing_law']}. Notices must be sent to the addresses "
                    "identified by the Parties and are effective upon confirmed receipt."
                ),
                (
                    "IN WITNESS WHEREOF, the Parties have executed this synthetic "
                    "instrument on the effective date."
                ),
                f"{ctx['party_a']} By: ____________________ Name: Synthetic Signatory",
                f"{ctx['party_b']} By: ____________________ Name: Synthetic Signatory",
            ),
        ),
    ]


def _saas_clauses(ctx: dict[str, str]) -> list[ClauseSpec]:
    return [
        ClauseSpec(
            suffix="parties",
            category="parties",
            heading="1. PARTIES AND EFFECTIVE DATE",
            paragraphs=(
                (
                    f"This synthetic SaaS Subscription Agreement is entered into on "
                    f"{ctx['date']} between {ctx['party_a']} (Provider) and "
                    f"{ctx['party_b']} (Customer)."
                ),
                (
                    "Provider will make the hosted software service available to "
                    "Customer for the subscription term in exchange for the subscription "
                    "fees."
                ),
            ),
        ),
        ClauseSpec(
            suffix="subscription",
            category="subscription",
            heading="2. SUBSCRIPTION AND USER ACCESS",
            paragraphs=(
                (
                    "Subject to this Agreement and timely payment of fees, Provider "
                    "grants Customer a non-exclusive, non-transferable right to access "
                    "and use the hosted service during the subscription term for its "
                    "internal business purposes."
                ),
                (
                    "Customer is responsible for user credentials, activity under its "
                    "accounts, and ensuring its users comply with this Agreement."
                ),
            ),
        ),
        ClauseSpec(
            suffix="service-levels",
            category="sla",
            heading="3. SERVICE LEVELS AND SUPPORT",
            paragraphs=(
                (
                    f"Provider shall make the hosted service available at least "
                    f"{ctx['sla']} of the time in each calendar month, excluding "
                    "permitted maintenance windows and force majeure events."
                ),
                (
                    "If Provider fails to meet the availability commitment, Customer's "
                    "sole remedy is a service credit calculated against monthly "
                    "subscription fees, as described in the service-level schedule."
                ),
            ),
        ),
        ClauseSpec(
            suffix="fees",
            category="fees",
            heading="4. FEES AND PAYMENT",
            paragraphs=(
                (
                    "Customer shall pay the subscription fees and any usage fees stated "
                    f"in the order form within {ctx['payment_days']} days of invoice date."
                ),
                (
                    "Fees are non-refundable except as expressly stated in this "
                    "Agreement. Provider may suspend access for accounts more than "
                    "thirty (30) days overdue after written notice."
                ),
            ),
        ),
        ClauseSpec(
            suffix="security",
            category="data_protection",
            heading="5. SECURITY AND DATA PROTECTION",
            paragraphs=(
                (
                    "Provider shall maintain administrative, technical, and physical "
                    "safeguards designed to protect Customer data against unauthorized "
                    "access, disclosure, alteration, or destruction."
                ),
                (
                    "Customer grants Provider a limited license to process Customer data "
                    "solely to provide and support the hosted service. Provider shall "
                    "notify Customer of a confirmed security incident without undue delay."
                ),
            ),
        ),
        ClauseSpec(
            suffix="intellectual-property",
            category="ip",
            heading="6. INTELLECTUAL PROPERTY AND CONFIDENTIALITY",
            paragraphs=(
                (
                    "Provider retains all rights in the hosted service, software, and "
                    "documentation. Customer retains all rights in Customer data and "
                    "grants Provider only the rights needed to provide the service."
                ),
                (
                    "Each Party shall protect the other Party's Confidential Information "
                    "with reasonable care for "
                    f"{ctx['confidentiality_years']} years after disclosure, excluding "
                    "information that becomes public without breach."
                ),
            ),
        ),
        ClauseSpec(
            suffix="liability",
            category="liability",
            heading="7. LIABILITY AND INDEMNITY",
            paragraphs=(
                (
                    f"Except for excluded claims, Provider's aggregate liability is "
                    f"limited to {ctx['liability_cap']}."
                ),
                (
                    "Provider shall defend and indemnify Customer against third-party "
                    "claims alleging that the hosted service infringes intellectual "
                    "property rights. Neither Party is liable for lost profits or "
                    "indirect damages, even if advised of their possibility."
                ),
            ),
        ),
        ClauseSpec(
            suffix="governing-law",
            category="governing_law",
            heading="8. TERM, TERMINATION, GOVERNING LAW, AND SIGNATURES",
            paragraphs=(
                (
                    f"This Agreement runs from {ctx['date']} for "
                    f"{ctx['term_years']} years and renews annually unless either Party "
                    f"gives {ctx['notice_days']} days' written notice of non-renewal. "
                    "Either Party may terminate for uncured material breach."
                ),
                (
                    f"This Agreement is governed by the laws of the State of "
                    f"{ctx['governing_law']}, without regard to conflict-of-law rules."
                ),
                (
                    "IN WITNESS WHEREOF, the Parties have executed this synthetic "
                    "instrument on the effective date."
                ),
                f"{ctx['party_a']} By: ____________________ Name: Synthetic Signatory",
                f"{ctx['party_b']} By: ____________________ Name: Synthetic Signatory",
            ),
        ),
    ]


def _employment_clauses(ctx: dict[str, str]) -> list[ClauseSpec]:
    return [
        ClauseSpec(
            suffix="parties",
            category="parties",
            heading="1. PARTIES AND POSITION",
            paragraphs=(
                (
                    f"This synthetic Employment Agreement is entered into on "
                    f"{ctx['date']} between {ctx['party_a']} (Employer) and "
                    f"{ctx['party_b']} (Employee)."
                ),
                (
                    "Employer employs Employee in the synthetic role of Senior "
                    "Compliance Analyst, and Employee accepts the position on the terms "
                    "of this Agreement."
                ),
            ),
        ),
        ClauseSpec(
            suffix="compensation",
            category="compensation",
            heading="2. COMPENSATION AND BENEFITS",
            paragraphs=(
                (
                    "Employer shall pay Employee an annual base salary of 100,000 "
                    "synthetic currency units, payable in accordance with Employer's "
                    "standard payroll practices."
                ),
                (
                    "Employee is eligible to participate in Employer's benefit plans, "
                    "subject to plan terms. Employer may review compensation annually, "
                    "and any increase is discretionary unless required by law."
                ),
            ),
        ),
        ClauseSpec(
            suffix="duties",
            category="duties",
            heading="3. DUTIES AND CONFIDENTIALITY",
            paragraphs=(
                (
                    "Employee shall devote full professional time and attention to the "
                    "duties assigned by Employer and shall comply with Employer's lawful "
                    "written policies and code of conduct."
                ),
                (
                    "Employee shall keep Employer's Confidential Information confidential "
                    "during and after employment and shall not use it for any purpose "
                    "other than performing the duties."
                ),
            ),
        ),
        ClauseSpec(
            suffix="intellectual-property",
            category="ip",
            heading="4. INTELLECTUAL PROPERTY",
            paragraphs=(
                (
                    "All inventions, works, and materials created by Employee within the "
                    "scope of employment or using Employer resources are works made for "
                    "hire and belong to Employer."
                ),
                (
                    "Employee shall disclose and assign to Employer all right, title, "
                    "and interest in such work product and shall execute documents "
                    "reasonably required to perfect Employer's ownership."
                ),
            ),
        ),
        ClauseSpec(
            suffix="data-protection",
            category="data_protection",
            heading="5. DATA PROTECTION AND PRIVACY",
            paragraphs=(
                (
                    "Employee shall handle personal data and confidential records only "
                    "as authorized by Employer, shall follow applicable privacy policies, "
                    "and shall promptly report any suspected security incident."
                ),
                (
                    "Employer may process Employee's personal data for employment "
                    "administration, compliance, and security purposes in accordance "
                    "with applicable law."
                ),
            ),
        ),
        ClauseSpec(
            suffix="termination",
            category="termination",
            heading="6. TERM, TERMINATION, AND NON-COMPETE",
            paragraphs=(
                (
                    "Employment is at will and may be terminated by either Party with "
                    f"{ctx['notice_days']} days' written notice, or immediately for "
                    "cause. Employer shall pay accrued salary and benefits through the "
                    "termination date."
                ),
                (
                    f"For {ctx['non_compete_months']} months after termination, Employee "
                    "shall not provide substantially similar services to a direct "
                    "competitor in the same geographic market, to the extent permitted "
                    "by applicable law."
                ),
            ),
        ),
        ClauseSpec(
            suffix="governing-law",
            category="governing_law",
            heading="7. GOVERNING LAW, NOTICES, AND SIGNATURES",
            paragraphs=(
                (
                    f"This Agreement is governed by the laws of the State of "
                    f"{ctx['governing_law']}, without regard to conflict-of-law rules. "
                    "Notices must be in writing and delivered to the other Party's last "
                    "known address."
                ),
                (
                    "IN WITNESS WHEREOF, the Parties have executed this synthetic "
                    "instrument on the effective date."
                ),
                f"{ctx['party_a']} By: ____________________ Name: Synthetic Signatory",
                f"{ctx['party_b']} By: ____________________ Name: Synthetic Signatory",
            ),
        ),
    ]


def _lease_clauses(ctx: dict[str, str]) -> list[ClauseSpec]:
    return [
        ClauseSpec(
            suffix="parties",
            category="parties",
            heading="1. PARTIES AND PREMISES",
            paragraphs=(
                (
                    f"This synthetic Commercial Lease Agreement is entered into on "
                    f"{ctx['date']} between {ctx['party_a']} (Landlord) and "
                    f"{ctx['party_b']} (Tenant)."
                ),
                (
                    "Landlord leases to Tenant the synthetic premises described as Suite "
                    "400, 100 Example Street, comprising approximately 5,000 rentable "
                    "square feet, together with non-exclusive access to common areas."
                ),
            ),
        ),
        ClauseSpec(
            suffix="rent",
            category="rent",
            heading="2. TERM AND RENT ESCALATION",
            paragraphs=(
                (
                    f"The lease term is {ctx['term_years']} years beginning on "
                    f"{ctx['date']}, with an option to renew for one additional term of "
                    "three years on written notice."
                ),
                (
                    "Tenant shall pay base rent monthly in advance. On each anniversary "
                    f"of the commencement date, base rent increases by {ctx['escalation']}."
                ),
            ),
        ),
        ClauseSpec(
            suffix="deposit",
            category="deposit",
            heading="3. SECURITY DEPOSIT AND REPAIRS",
            paragraphs=(
                (
                    "Tenant shall deposit a security deposit equal to one month's base "
                    "rent. Landlord may apply the deposit to cure unpaid rent or "
                    "restore the premises at the end of the term."
                ),
                (
                    "Tenant shall keep the premises in good repair, ordinary wear and "
                    "tear excepted, and shall promptly notify Landlord of conditions "
                    "requiring structural repairs."
                ),
            ),
        ),
        ClauseSpec(
            suffix="use",
            category="use",
            heading="4. USE AND ALTERATIONS",
            paragraphs=(
                (
                    "Tenant shall use the premises solely for general office purposes "
                    "and shall comply with all applicable laws and building rules."
                ),
                (
                    "Tenant shall not make structural alterations without Landlord's "
                    "prior written consent. Non-structural alterations may be made with "
                    "notice, provided Tenant removes them at the end of the term if "
                    "required by Landlord."
                ),
            ),
        ),
        ClauseSpec(
            suffix="assignment",
            category="assignment",
            heading="5. ASSIGNMENT AND SUBLETTING",
            paragraphs=(
                (
                    "Tenant shall not assign this Agreement or sublet all or part of "
                    "the premises without Landlord's prior written consent, which shall "
                    "not be unreasonably withheld or delayed."
                ),
                (
                    "No assignment or sublease releases Tenant from its payment and "
                    "performance obligations unless Landlord expressly agrees in writing."
                ),
            ),
        ),
        ClauseSpec(
            suffix="insurance",
            category="insurance",
            heading="6. INSURANCE AND INDEMNITY",
            paragraphs=(
                (
                    "Tenant shall maintain commercial general liability insurance and "
                    "property insurance for its personal property in commercially "
                    "reasonable amounts and shall name Landlord as an additional insured."
                ),
                (
                    "Tenant shall indemnify Landlord against third-party claims arising "
                    "from Tenant's use of the premises, except to the extent caused by "
                    "Landlord's negligence. Landlord's aggregate liability is limited to "
                    f"{ctx['liability_cap']}."
                ),
            ),
        ),
        ClauseSpec(
            suffix="default",
            category="default",
            heading="7. DEFAULT AND TERMINATION",
            paragraphs=(
                (
                    f"If Tenant fails to pay rent when due and does not cure within "
                    f"{ctx['notice_days']} days after written notice, Landlord may "
                    "terminate this Agreement and pursue available remedies."
                ),
                (
                    "If Landlord fails to perform a material obligation and does not "
                    "cure within thirty (30) days after written notice, Tenant may "
                    "terminate this Agreement without penalty."
                ),
            ),
        ),
        ClauseSpec(
            suffix="governing-law",
            category="governing_law",
            heading="8. GOVERNING LAW, NOTICES, AND SIGNATURES",
            paragraphs=(
                (
                    f"This Agreement is governed by the laws of the State of "
                    f"{ctx['governing_law']}, without regard to conflict-of-law rules. "
                    "Notices must be in writing and delivered to the addresses stated "
                    "above."
                ),
                (
                    "IN WITNESS WHEREOF, the Parties have executed this synthetic "
                    "instrument on the effective date."
                ),
                f"{ctx['party_a']} By: ____________________ Name: Synthetic Signatory",
                f"{ctx['party_b']} By: ____________________ Name: Synthetic Signatory",
            ),
        ),
    ]


CLAUSE_BUILDERS = {
    "nda": _nda_clauses,
    "msa": _msa_clauses,
    "saas": _saas_clauses,
    "employment": _employment_clauses,
    "lease": _lease_clauses,
}


def _document_context(seed: int, fixture_id: str, contract_type: str, index: int) -> dict[str, str]:
    # MSA-02 and MSA-03 share non-party clause options to act as twin fixtures;
    # parties, dates and governing law stay distinct.
    variant_key = "msa_twin" if fixture_id in {"msa_02", "msa_03"} else fixture_id
    party_a, party_b = PARTY_PAIRS[(index + seed) % len(PARTY_PAIRS)]
    return {
        "party_a": party_a,
        "party_b": party_b,
        "date": EFFECTIVE_DATES[(index + seed) % len(EFFECTIVE_DATES)],
        "governing_law": GOVERNING_LAWS[(index * 2 + seed) % len(GOVERNING_LAWS)],
        "notice_days": _pick(seed, f"{variant_key}:notice_days", NOTICE_DAYS),
        "payment_days": _pick(seed, f"{variant_key}:payment_days", PAYMENT_DAYS),
        "confidentiality_years": _pick(
            seed, f"{variant_key}:confidentiality_years", CONFIDENTIALITY_YEARS
        ),
        "liability_cap": _pick(seed, f"{variant_key}:liability_cap", LIABILITY_CAPS),
        "term_years": _pick(seed, f"{variant_key}:term_years", TERM_YEARS),
        "sla": _pick(seed, f"{variant_key}:sla", SLA_LEVELS),
        "non_compete_months": _pick(seed, f"{variant_key}:non_compete_months", NON_COMPETE_MONTHS),
        "escalation": _pick(seed, f"{variant_key}:escalation", ESCALATIONS),
        "contract_type": contract_type,
    }


def render_document(
    seed: int,
    contract_type: str,
    number: str,
    *,
    index: int,
) -> tuple[bytes, DocumentRecord]:
    """Render one PDF and return (bytes, record)."""
    fixture_code = f"{contract_type.upper()}-{number}"
    fixture_id = f"{contract_type}_{number}"
    label = CONTRACT_LABELS[contract_type]
    title = f"Synthetic {label} {fixture_code}"
    ctx = _document_context(seed, fixture_id, contract_type, index)
    specs = CLAUSE_BUILDERS[contract_type](ctx)
    total_pages = len(specs)

    page_texts: list[str] = []
    clause_records: list[ClauseRecord] = []
    for page_no, spec in enumerate(specs, start=1):
        header = (
            f"LEXGROUND SYNTHETIC INSTRUMENT | {fixture_code} | PAGE {page_no} OF {total_pages}"
        )
        footer = "Synthetic legal document for LexGround evaluation only. Not legal advice."
        clause_lines = [spec.heading]
        for paragraph in spec.paragraphs:
            clause_lines.extend(wrap_text(paragraph))
        clause_text = "\n".join(clause_lines)
        page_text = "\n".join([header, clause_text, footer])
        page_texts.append(page_text)
        clause_start = len(header) + 1
        clause_records.append(
            ClauseRecord(
                clause_id=f"{fixture_id}-{spec.suffix}",
                category=spec.category,
                page_no=page_no,
                char_start=clause_start,
                char_end=clause_start + len(clause_text),
            )
        )

    page_records: list[PageRecord] = []
    offset = 0
    for page_no, page_text in enumerate(page_texts, start=1):
        start = offset
        end = start + len(page_text)
        page_records.append(
            PageRecord(page_no=page_no, text=page_text, char_start=start, char_end=end)
        )
        offset = end + 1

    pdf_bytes = build_pdf(
        pages=[text.split("\n") for text in page_texts],
        title=title,
        author="LexGround synthetic corpus generator",
        subject=f"Synthetic {label} fixture {fixture_code}",
        keywords=f"synthetic, legal, {contract_type}, {fixture_code}",
    )
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    record = DocumentRecord(
        fixture_id=fixture_id,
        fixture_code=fixture_code,
        contract_type=contract_type,
        title=title,
        parties=(ctx["party_a"], ctx["party_b"]),
        effective_date=ctx["date"],
        governing_law=ctx["governing_law"],
        filename=f"pdfs/{fixture_id}.pdf",
        sha256=sha256,
        pages=tuple(page_records),
        clauses=tuple(clause_records),
    )
    return pdf_bytes, record


def _record_to_manifest(document: DocumentRecord) -> dict[str, Any]:
    return {
        "fixture_id": document.fixture_id,
        "fixture_code": document.fixture_code,
        "contract_type": document.contract_type,
        "title": document.title,
        "parties": list(document.parties),
        "effective_date": document.effective_date,
        "governing_law": document.governing_law,
        "filename": document.filename,
        "doc_id": document.doc_id,
        "sha256": document.sha256,
        "page_count": document.page_count,
        "pages": [
            {
                "page_no": page.page_no,
                "text": page.text,
                "char_start": page.char_start,
                "char_end": page.char_end,
            }
            for page in document.pages
        ],
        "clauses": [
            {
                "clause_id": clause.clause_id,
                "category": clause.category,
                "page_no": clause.page_no,
                "char_start": clause.char_start,
                "char_end": clause.char_end,
            }
            for clause in document.clauses
        ],
    }


def generate_corpus(seed: int, version: str, output: Path) -> dict[str, Any]:
    """Generate PDFs and manifest under ``output``; return the manifest."""
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError("version must match ^[a-z0-9][a-z0-9_-]*$")
    output.mkdir(parents=True, exist_ok=True)
    pdfs_dir = output / "pdfs"
    pdfs_dir.mkdir(parents=True, exist_ok=True)
    documents: list[dict[str, Any]] = []
    counts: dict[str, int] = {contract_type: 0 for contract_type in CONTRACT_LABELS}
    for index, (contract_type, number) in enumerate(SPEC_ORDER):
        pdf_bytes, record = render_document(seed, contract_type, number, index=index)
        target = output / "pdfs" / f"{record.fixture_id}.pdf"
        target.write_bytes(pdf_bytes)
        counts[contract_type] += 1
        documents.append(_record_to_manifest(record))
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "corpus_version": version,
        "seed": seed,
        "generator": "tools/gen_corpus.py",
        "generator_command": (
            f"uv run python tools/gen_corpus.py --seed {seed} --version {version}"
        ),
        "conventions": {
            "pages.char_start/char_end": (
                "document-text offsets (inclusive start, exclusive end) where "
                "document text is page texts joined by a single newline"
            ),
            "clauses.char_start/char_end": (
                "page-relative offsets (inclusive start, exclusive end) into the "
                "page text at page_no"
            ),
        },
        "counts": {"total": len(documents), "by_type": counts},
        "documents": documents,
    }
    manifest_path = output / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True, help="Deterministic seed.")
    parser.add_argument("--version", required=True, help="Corpus version identifier.")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output directory (defaults to evals/datasets/<version>).",
    )
    args = parser.parse_args(argv)
    output = args.output if args.output is not None else DATASET_ROOT / args.version
    try:
        manifest = generate_corpus(args.seed, args.version, output)
    except ValueError as exc:
        parser.error(str(exc))
    counts = manifest["counts"]
    print(
        f"generated {counts['total']} synthetic contracts in {output} "
        f"({manifest['corpus_version']}, seed {args.seed})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
