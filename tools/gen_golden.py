#!/usr/bin/env python3
"""Build the five hand-authored golden PDFs and their labels.

The page text and clause labels below are authored directly in this module
(outside ``tools/gen_corpus.py``). They were not produced from parser output:
``labels.json`` is derived only from the hand-written strings, and the parser
comparison tests check both ``pypdfium2`` and ``pypdf`` against it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.pdf_writer import build_pdf  # noqa: E402

DEFAULT_OUTPUT = ROOT / "evals" / "datasets" / "golden"


@dataclass(frozen=True)
class GoldenClause:
    clause_id: str
    category: str
    quote: str


@dataclass(frozen=True)
class GoldenPage:
    lines: tuple[str, ...]
    clauses: tuple[GoldenClause, ...]


@dataclass(frozen=True)
class GoldenDocument:
    fixture_id: str
    contract_type: str
    title: str
    parties: tuple[str, str]
    effective_date: str
    governing_law: str
    author: str
    subject: str
    keywords: str
    pages: tuple[GoldenPage, ...]


GOLDEN_DOCUMENTS: tuple[GoldenDocument, ...] = (
    GoldenDocument(
        fixture_id="golden_nda",
        contract_type="nda",
        title="Harbor Studio Mutual Non-Disclosure Agreement (Golden Fixture)",
        parties=("Harbor Studio Design Cooperative", "Lantern Query Systems Ltd."),
        effective_date="2026-09-01",
        governing_law="Oregon",
        author="LexGround hand-authored golden set",
        subject="Golden synthetic mutual NDA",
        keywords="golden, synthetic, nda",
        pages=(
            GoldenPage(
                lines=(
                    "HARBOR STUDIO MUTUAL NDA - GOLDEN FIXTURE",
                    "Page 1 of 6",
                    "PARTIES AND EFFECTIVE DATE",
                    "This Agreement is made on 2026-09-01 between Harbor Studio",
                    "Design Cooperative and Lantern Query Systems Ltd. (the 'Parties').",
                    "The Parties will explore a possible joint research project.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-nda-parties",
                        category="parties",
                        quote=(
                            "This Agreement is made on 2026-09-01 between Harbor Studio\n"
                            "Design Cooperative and Lantern Query Systems Ltd. (the 'Parties')."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "HARBOR STUDIO MUTUAL NDA - GOLDEN FIXTURE",
                    "Page 2 of 6",
                    "CONFIDENTIAL INFORMATION",
                    "Confidential Information includes research notes, datasets, source",
                    "code, and any information marked confidential at disclosure.",
                    "Oral disclosures are confidential if confirmed in writing within",
                    "ten (10) business days.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-nda-definition",
                        category="definitions",
                        quote=(
                            "Confidential Information includes research notes, datasets, source\n"
                            "code, and any information marked confidential at disclosure."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "HARBOR STUDIO MUTUAL NDA - GOLDEN FIXTURE",
                    "Page 3 of 6",
                    "RECEIVING PARTY DUTIES",
                    "Each Receiving Party shall use the Confidential Information only",
                    "for the joint research project and shall apply reasonable care.",
                    "Disclosure to advisors is permitted only under written confidentiality",
                    "terms no less protective than this Agreement.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-nda-duties",
                        category="confidentiality",
                        quote=(
                            "Each Receiving Party shall use the Confidential Information only\n"
                            "for the joint research project and shall apply reasonable care."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "HARBOR STUDIO MUTUAL NDA - GOLDEN FIXTURE",
                    "Page 4 of 6",
                    "EXCLUSIONS AND LEGALLY REQUIRED DISCLOSURE",
                    "The duties do not apply to information that is already public",
                    "without breach, independently developed, or lawfully received",
                    "from a third party without a confidentiality duty.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-nda-exclusions",
                        category="exclusions",
                        quote=(
                            "The duties do not apply to information that is already public\n"
                            "without breach, independently developed, or lawfully received\n"
                            "from a third party without a confidentiality duty."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "HARBOR STUDIO MUTUAL NDA - GOLDEN FIXTURE",
                    "Page 5 of 6",
                    "TERM AND RETURN OF MATERIALS",
                    "This Agreement expires on 2029-09-01. On written request, each",
                    "Party shall return or destroy the other Party's Confidential",
                    "Information and confirm completion in writing.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-nda-term",
                        category="term",
                        quote=(
                            "This Agreement expires on 2029-09-01. On written request, each\n"
                            "Party shall return or destroy the other Party's Confidential\n"
                            "Information and confirm completion in writing."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "HARBOR STUDIO MUTUAL NDA - GOLDEN FIXTURE",
                    "Page 6 of 6",
                    "GOVERNING LAW AND SIGNATURES",
                    "Oregon law governs this Agreement. Notices must be written and",
                    "delivered to the addresses stated in the project charter.",
                    "Signed for Harbor Studio Design Cooperative: ____________________",
                    "Signed for Lantern Query Systems Ltd.: ____________________",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-nda-governing-law",
                        category="governing_law",
                        quote=(
                            "Oregon law governs this Agreement. Notices must be written and\n"
                            "delivered to the addresses stated in the project charter."
                        ),
                    ),
                ),
            ),
        ),
    ),
    GoldenDocument(
        fixture_id="golden_msa",
        contract_type="msa",
        title="Willamette Cloud Master Services Agreement (Golden Fixture)",
        parties=("Willamette Cloud Services LLC", "Pioneer Chart Company"),
        effective_date="2026-10-12",
        governing_law="Washington",
        author="LexGround hand-authored golden set",
        subject="Golden synthetic master services agreement",
        keywords="golden, synthetic, msa",
        pages=(
            GoldenPage(
                lines=(
                    "WILLAMETTE CLOUD MSA - GOLDEN FIXTURE",
                    "Page 1 of 6",
                    "PARTIES AND EFFECTIVE DATE",
                    "This Agreement is entered into on 2026-10-12 between Willamette",
                    "Cloud Services LLC and Pioneer Chart Company.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-msa-parties",
                        category="parties",
                        quote=(
                            "This Agreement is entered into on 2026-10-12 between Willamette\n"
                            "Cloud Services LLC and Pioneer Chart Company."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "WILLAMETTE CLOUD MSA - GOLDEN FIXTURE",
                    "Page 2 of 6",
                    "SERVICES AND STATEMENTS OF WORK",
                    "Willamette shall perform the implementation services described",
                    "in each signed statement of work. Pioneer shall provide timely",
                    "decisions and access to subject-matter experts.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-msa-services",
                        category="services",
                        quote=(
                            "Willamette shall perform the implementation services described\n"
                            "in each signed statement of work."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "WILLAMETTE CLOUD MSA - GOLDEN FIXTURE",
                    "Page 3 of 6",
                    "FEES AND PAYMENT",
                    "Pioneer shall pay invoices within thirty (30) days after receipt.",
                    "Pioneer may dispute an invoice in good faith before the due date,",
                    "and Willamette shall not suspend undisputed services during review.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-msa-fees",
                        category="fees",
                        quote=(
                            "Pioneer shall pay invoices within thirty (30) days after receipt.\n"
                            "Pioneer may dispute an invoice in good faith before the due date,\n"
                            "and Willamette shall not suspend undisputed services during review."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "WILLAMETTE CLOUD MSA - GOLDEN FIXTURE",
                    "Page 4 of 6",
                    "CONFIDENTIALITY AND DATA PROTECTION",
                    "Each Party shall protect the other Party's Confidential Information",
                    "for five (5) years. Willamette shall process Pioneer data only",
                    "under documented instructions and shall report security incidents.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-msa-confidentiality",
                        category="confidentiality",
                        quote=(
                            "Each Party shall protect the other Party's Confidential Information\n"
                            "for five (5) years. Willamette shall process Pioneer data only\n"
                            "under documented instructions and shall report security incidents."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "WILLAMETTE CLOUD MSA - GOLDEN FIXTURE",
                    "Page 5 of 6",
                    "LIABILITY AND INDEMNITY",
                    "Willamette shall indemnify Pioneer against third-party claims that",
                    "the services infringe copyright or trade secret rights. Except for",
                    "excluded claims, aggregate liability is capped at fees paid in the",
                    "twelve (12) months before the claim.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-msa-liability",
                        category="liability",
                        quote=(
                            "Willamette shall indemnify Pioneer against third-party claims that\n"
                            "the services infringe copyright or trade secret rights. Except for\n"
                            "excluded claims, aggregate liability is capped at fees paid in the\n"
                            "twelve (12) months before the claim."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "WILLAMETTE CLOUD MSA - GOLDEN FIXTURE",
                    "Page 6 of 6",
                    "TERM, GOVERNING LAW, AND SIGNATURES",
                    "This Agreement continues for three (3) years and is governed by",
                    "Washington law. Either Party may terminate for uncured material",
                    "breach after thirty (30) days' written notice.",
                    "Signed for Willamette Cloud Services LLC: ____________________",
                    "Signed for Pioneer Chart Company: ____________________",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-msa-governing-law",
                        category="governing_law",
                        quote=(
                            "This Agreement continues for three (3) years and is governed by\n"
                            "Washington law. Either Party may terminate for uncured material\n"
                            "breach after thirty (30) days' written notice."
                        ),
                    ),
                ),
            ),
        ),
    ),
    GoldenDocument(
        fixture_id="golden_saas",
        contract_type="saas",
        title="Sundial Metrics Subscription Agreement (Golden Fixture)",
        parties=("Sundial Metrics Inc.", "Cedar Valley Freight Cooperative"),
        effective_date="2026-11-03",
        governing_law="Colorado",
        author="LexGround hand-authored golden set",
        subject="Golden synthetic SaaS subscription agreement",
        keywords="golden, synthetic, saas",
        pages=(
            GoldenPage(
                lines=(
                    "SUNDIAL METRICS SUBSCRIPTION - GOLDEN FIXTURE",
                    "Page 1 of 6",
                    "PARTIES AND SUBSCRIPTION",
                    "This Agreement is made on 2026-11-03 between Sundial Metrics Inc.",
                    "and Cedar Valley Freight Cooperative. Sundial grants a subscription",
                    "to its hosted analytics platform for internal business use.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-saas-subscription",
                        category="subscription",
                        quote=(
                            "Sundial grants a subscription\n"
                            "to its hosted analytics platform for internal business use."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "SUNDIAL METRICS SUBSCRIPTION - GOLDEN FIXTURE",
                    "Page 2 of 6",
                    "SERVICE LEVELS",
                    "Sundial shall make the platform available at least 99.9% of the",
                    "time each calendar month, excluding scheduled maintenance.",
                    "Service credits are the sole remedy for missed availability.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-saas-sla",
                        category="sla",
                        quote=(
                            "Sundial shall make the platform available at least 99.9% of the\n"
                            "time each calendar month, excluding scheduled maintenance."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "SUNDIAL METRICS SUBSCRIPTION - GOLDEN FIXTURE",
                    "Page 3 of 6",
                    "FEES AND RENEWAL",
                    "Cedar Valley shall pay annual subscription fees within forty-five",
                    "(45) days of invoice. The initial term is two (2) years and renews",
                    "for one-year periods unless either Party gives sixty (60) days' notice.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-saas-fees",
                        category="fees",
                        quote=(
                            "Cedar Valley shall pay annual subscription fees within forty-five\n"
                            "(45) days of invoice. The initial term is two (2) years and renews\n"
                            "for one-year periods unless either Party gives "
                            "sixty (60) days' notice."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "SUNDIAL METRICS SUBSCRIPTION - GOLDEN FIXTURE",
                    "Page 4 of 6",
                    "SECURITY AND DATA PROCESSING",
                    "Sundial shall encrypt customer data in transit and at rest, limit",
                    "personnel access, and notify Cedar Valley of a confirmed breach",
                    "within seventy-two (72) hours after discovery.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-saas-security",
                        category="data_protection",
                        quote=(
                            "Sundial shall encrypt customer data in transit and at rest, limit\n"
                            "personnel access, and notify Cedar Valley of a confirmed breach\n"
                            "within seventy-two (72) hours after discovery."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "SUNDIAL METRICS SUBSCRIPTION - GOLDEN FIXTURE",
                    "Page 5 of 6",
                    "INTELLECTUAL PROPERTY AND LIABILITY",
                    "Sundial retains ownership of the platform. Cedar Valley retains",
                    "ownership of its shipment data. Sundial's aggregate liability is",
                    "limited to fees paid in the six (6) months before the claim.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-saas-liability",
                        category="liability",
                        quote=(
                            "Sundial's aggregate liability is\n"
                            "limited to fees paid in the six (6) months before the claim."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "SUNDIAL METRICS SUBSCRIPTION - GOLDEN FIXTURE",
                    "Page 6 of 6",
                    "TERMINATION AND GOVERNING LAW",
                    "Colorado law governs this Agreement. Cedar Valley may terminate",
                    "for convenience with thirty (30) days' written notice and receive",
                    "a pro-rata refund of prepaid fees.",
                    "Signed for Sundial Metrics Inc.: ____________________",
                    "Signed for Cedar Valley Freight Cooperative: ____________________",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-saas-termination",
                        category="termination",
                        quote=(
                            "Colorado law governs this Agreement. Cedar Valley may terminate\n"
                            "for convenience with thirty (30) days' written notice and receive\n"
                            "a pro-rata refund of prepaid fees."
                        ),
                    ),
                ),
            ),
        ),
    ),
    GoldenDocument(
        fixture_id="golden_employment",
        contract_type="employment",
        title="Pinecrest Instruments Employment Agreement (Golden Fixture)",
        parties=("Pinecrest Instruments Corp.", "Morgan Sample"),
        effective_date="2026-12-01",
        governing_law="Minnesota",
        author="LexGround hand-authored golden set",
        subject="Golden synthetic employment agreement",
        keywords="golden, synthetic, employment",
        pages=(
            GoldenPage(
                lines=(
                    "PINECREST INSTRUMENTS EMPLOYMENT - GOLDEN FIXTURE",
                    "Page 1 of 6",
                    "PARTIES AND POSITION",
                    "This Agreement is made on 2026-12-01 between Pinecrest Instruments",
                    "Corp. and Morgan Sample. Morgan accepts the role of Quality Systems",
                    "Coordinator and reports to the Director of Compliance.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-employment-position",
                        category="parties",
                        quote=(
                            "Morgan accepts the role of Quality Systems\n"
                            "Coordinator and reports to the Director of Compliance."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "PINECREST INSTRUMENTS EMPLOYMENT - GOLDEN FIXTURE",
                    "Page 2 of 6",
                    "COMPENSATION",
                    "Pinecrest shall pay an annual salary of 120,000 synthetic currency",
                    "units, payable twice monthly. Morgan may participate in the standard",
                    "retirement plan subject to its terms.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-employment-compensation",
                        category="compensation",
                        quote=(
                            "Pinecrest shall pay an annual salary of 120,000 synthetic currency\n"
                            "units, payable twice monthly."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "PINECREST INSTRUMENTS EMPLOYMENT - GOLDEN FIXTURE",
                    "Page 3 of 6",
                    "DUTIES AND CONFIDENTIALITY",
                    "Morgan shall perform assigned quality audits, maintain accurate",
                    "records, and protect trade secrets during and after employment.",
                    "Morgan shall not disclose confidential test methods to third parties.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-employment-duties",
                        category="duties",
                        quote=(
                            "Morgan shall perform assigned quality audits, maintain accurate\n"
                            "records, and protect trade secrets during and after employment."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "PINECREST INSTRUMENTS EMPLOYMENT - GOLDEN FIXTURE",
                    "Page 4 of 6",
                    "INVENTIONS AND COMPANY PROPERTY",
                    "Inventions created within the scope of employment belong to",
                    "Pinecrest. Morgan assigns all rights and shall return company",
                    "property and records upon termination.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-employment-ip",
                        category="ip",
                        quote=(
                            "Inventions created within the scope of employment belong to\n"
                            "Pinecrest. Morgan assigns all rights and shall return company\n"
                            "property and records upon termination."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "PINECREST INSTRUMENTS EMPLOYMENT - GOLDEN FIXTURE",
                    "Page 5 of 6",
                    "TERMINATION AND RESTRICTED DUTIES",
                    "Either Party may end employment with fourteen (14) days' written",
                    "notice. For six (6) months, Morgan shall not work for a competing",
                    "medical device calibration business in the same sales region.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-employment-restrictions",
                        category="non_compete",
                        quote=(
                            "For six (6) months, Morgan shall not work for a competing\n"
                            "medical device calibration business in the same sales region."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "PINECREST INSTRUMENTS EMPLOYMENT - GOLDEN FIXTURE",
                    "Page 6 of 6",
                    "GOVERNING LAW AND SIGNATURES",
                    "Minnesota law governs this Agreement. Notices must be delivered to",
                    "the Human Resources office or Morgan's last recorded address.",
                    "Signed for Pinecrest Instruments Corp.: ____________________",
                    "Signed by Morgan Sample: ____________________",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-employment-governing-law",
                        category="governing_law",
                        quote=(
                            "Minnesota law governs this Agreement. Notices must be delivered to\n"
                            "the Human Resources office or Morgan's last recorded address."
                        ),
                    ),
                ),
            ),
        ),
    ),
    GoldenDocument(
        fixture_id="golden_lease",
        contract_type="lease",
        title="Chestnut Row Commercial Lease (Golden Fixture)",
        parties=("Chestnut Row Properties LP", "Tidepool Mapping Studio LLC"),
        effective_date="2027-01-05",
        governing_law="Georgia",
        author="LexGround hand-authored golden set",
        subject="Golden synthetic commercial lease",
        keywords="golden, synthetic, lease",
        pages=(
            GoldenPage(
                lines=(
                    "CHESTNUT ROW COMMERCIAL LEASE - GOLDEN FIXTURE",
                    "Page 1 of 6",
                    "PARTIES AND PREMISES",
                    "This Lease is made on 2027-01-05 between Chestnut Row Properties LP",
                    "and Tidepool Mapping Studio LLC. Landlord leases Suite 210,",
                    "450 Chestnut Row, containing approximately 3,200 square feet.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-lease-premises",
                        category="parties",
                        quote=(
                            "Landlord leases Suite 210,\n"
                            "450 Chestnut Row, containing approximately 3,200 square feet."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "CHESTNUT ROW COMMERCIAL LEASE - GOLDEN FIXTURE",
                    "Page 2 of 6",
                    "TERM AND RENT",
                    "The term is five (5) years beginning on 2027-02-01. Monthly base",
                    "rent is 8,000 synthetic currency units, increasing by four percent",
                    "(4%) on each anniversary of the commencement date.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-lease-rent",
                        category="rent",
                        quote=(
                            "Monthly base\n"
                            "rent is 8,000 synthetic currency units, increasing by four percent\n"
                            "(4%) on each anniversary of the commencement date."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "CHESTNUT ROW COMMERCIAL LEASE - GOLDEN FIXTURE",
                    "Page 3 of 6",
                    "USE AND ALTERATIONS",
                    "Tenant shall use the premises only as a cartography and design",
                    "studio. Non-structural alterations require Landlord's written",
                    "approval before construction begins.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-lease-use",
                        category="use",
                        quote=(
                            "Tenant shall use the premises only as a cartography and design\n"
                            "studio. Non-structural alterations require Landlord's written\n"
                            "approval before construction begins."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "CHESTNUT ROW COMMERCIAL LEASE - GOLDEN FIXTURE",
                    "Page 4 of 6",
                    "ASSIGNMENT AND INSURANCE",
                    "Tenant shall not assign the Lease without Landlord's consent. Tenant",
                    "shall carry commercial liability insurance of at least 1,000,000",
                    "synthetic currency units and name Landlord as additional insured.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-lease-insurance",
                        category="insurance",
                        quote=(
                            "Tenant\n"
                            "shall carry commercial liability insurance of at least 1,000,000\n"
                            "synthetic currency units and name Landlord as additional insured."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "CHESTNUT ROW COMMERCIAL LEASE - GOLDEN FIXTURE",
                    "Page 5 of 6",
                    "DEFAULT AND REMEDIES",
                    "If Tenant does not pay rent within ten (10) days after written",
                    "notice, Landlord may terminate the Lease and apply the security",
                    "deposit to unpaid amounts and restoration costs.",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-lease-default",
                        category="default",
                        quote=(
                            "If Tenant does not pay rent within ten (10) days after written\n"
                            "notice, Landlord may terminate the Lease and apply the security\n"
                            "deposit to unpaid amounts and restoration costs."
                        ),
                    ),
                ),
            ),
            GoldenPage(
                lines=(
                    "CHESTNUT ROW COMMERCIAL LEASE - GOLDEN FIXTURE",
                    "Page 6 of 6",
                    "GOVERNING LAW AND SIGNATURES",
                    "Georgia law governs this Lease. Notices must be sent by certified mail",
                    "to the addresses listed in the parties section above.",
                    "Signed for Chestnut Row Properties LP: ____________________",
                    "Signed for Tidepool Mapping Studio LLC: ____________________",
                    "Hand-authored synthetic fixture. Not legal advice.",
                ),
                clauses=(
                    GoldenClause(
                        clause_id="golden-lease-governing-law",
                        category="governing_law",
                        quote=(
                            "Georgia law governs this Lease. Notices must be sent by "
                            "certified mail\n"
                            "to the addresses listed in the parties section above."
                        ),
                    ),
                ),
            ),
        ),
    ),
)


def build_golden(output: Path) -> dict[str, Any]:
    """Write golden PDFs, labels.json and return the labels document."""
    output.mkdir(parents=True, exist_ok=True)
    pdfs_dir = output / "pdfs"
    pdfs_dir.mkdir(parents=True, exist_ok=True)
    documents: list[dict[str, Any]] = []
    for document in GOLDEN_DOCUMENTS:
        page_texts = ["\n".join(page.lines) for page in document.pages]
        pdf_bytes = build_pdf(
            pages=[page.lines for page in document.pages],
            title=document.title,
            author=document.author,
            subject=document.subject,
            keywords=document.keywords,
        )
        sha256 = hashlib.sha256(pdf_bytes).hexdigest()
        (pdfs_dir / f"{document.fixture_id}.pdf").write_bytes(pdf_bytes)
        page_records: list[dict[str, Any]] = []
        clause_records: list[dict[str, Any]] = []
        offset = 0
        for page_no, (page, page_text) in enumerate(
            zip(document.pages, page_texts, strict=True), start=1
        ):
            start = offset
            end = start + len(page_text)
            page_records.append(
                {
                    "page_no": page_no,
                    "text": page_text,
                    "char_start": start,
                    "char_end": end,
                }
            )
            offset = end + 1
            for clause in page.clauses:
                occurrences = page_text.count(clause.quote)
                if occurrences != 1:
                    raise ValueError(
                        f"{clause.clause_id}: quote must occur exactly once in page "
                        f"{page_no}, found {occurrences}"
                    )
                clause_start = page_text.index(clause.quote)
                clause_records.append(
                    {
                        "clause_id": clause.clause_id,
                        "category": clause.category,
                        "page_no": page_no,
                        "char_start": clause_start,
                        "char_end": clause_start + len(clause.quote),
                    }
                )
        documents.append(
            {
                "fixture_id": document.fixture_id,
                "contract_type": document.contract_type,
                "title": document.title,
                "parties": list(document.parties),
                "effective_date": document.effective_date,
                "governing_law": document.governing_law,
                "filename": f"pdfs/{document.fixture_id}.pdf",
                "doc_id": f"doc_{sha256}",
                "sha256": sha256,
                "page_count": len(page_records),
                "pages": page_records,
                "clauses": clause_records,
            }
        )
    labels: dict[str, Any] = {
        "schema_version": 1,
        "dataset": "golden",
        "authorship": (
            "Hand-authored page text and clause quotes in tools/gen_golden.py; "
            "labels are derived from those strings, never from parser output."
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
        "documents": documents,
    }
    (output / "labels.json").write_text(
        json.dumps(labels, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return labels


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    labels = build_golden(args.output)
    print(f"wrote {len(labels['documents'])} golden PDFs and labels.json to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
