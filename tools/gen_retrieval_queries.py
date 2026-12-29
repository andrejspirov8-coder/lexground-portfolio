#!/usr/bin/env python3
"""Generate the versioned R2 retrieval benchmark queries and qrels.

Query text is authored synthetically for the checked-in R1 fixtures. Qrels are
resolved from the R1 manifest/label clause spans, so they never depend on chunk
boundaries, chunk ids or a retrieval/index configuration. Regeneration is
deterministic and byte-stable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CORPUS = ROOT / "evals" / "datasets" / "corpus_v1"
DEFAULT_GOLDEN = ROOT / "evals" / "datasets" / "golden"
DEFAULT_OUTPUT_DIR = ROOT / "evals" / "queries"
DATASET_VERSION = "retrieval_v1"

STYLES = (
    "exact_term",
    "paraphrase",
    "defined_term",
    "similar_clause",
    "date_money_notice",
    "negation_exception",
    "multi_passage",
    "unanswerable",
)
STYLE_DESCRIPTIONS = {
    "exact_term": "Uses distinctive terms close to the source clause wording.",
    "paraphrase": "Expresses the information need without copying clause wording.",
    "defined_term": "Asks about the meaning or scope of a defined term.",
    "similar_clause": (
        "Targets boilerplate/twin wording that is near-identical in sibling "
        "documents; paired with document-scope leak checks."
    ),
    "date_money_notice": "Asks for dates, periods, money, percentages or notice/cure terms.",
    "negation_exception": "Turns on a negation, exclusion, carve-out or unless-provided condition.",
    "multi_passage": "Requires evidence from two distinct target clauses on different pages.",
    "unanswerable": "No clause in the target document answers the question.",
}
SPLIT = {
    "dev": (
        "nda_01",
        "nda_02",
        "msa_01",
        "msa_02",
        "saas_01",
        "saas_02",
        "employment_01",
        "lease_01",
        "golden_msa",
    ),
    "held_out": (
        "golden_nda",
        "msa_03",
        "saas_03",
        "golden_saas",
        "employment_02",
        "golden_employment",
        "lease_02",
        "golden_lease",
    ),
}
FAMILY_BY_FIXTURE = {
    "nda_01": "nda-standard",
    "nda_02": "nda-standard",
    "golden_nda": "nda-golden",
    "msa_01": "msa-standard",
    "msa_02": "msa-twin-02-03",
    "msa_03": "msa-twin-02-03",
    "golden_msa": "msa-golden",
    "saas_01": "saas-standard",
    "saas_02": "saas-standard",
    "saas_03": "saas-standard",
    "golden_saas": "saas-golden",
    "employment_01": "employment-standard",
    "employment_02": "employment-standard",
    "golden_employment": "employment-golden",
    "lease_01": "lease-standard",
    "lease_02": "lease-standard",
    "golden_lease": "lease-golden",
}


def _clause(fixture_id: str, suffix: str) -> str:
    if fixture_id.startswith("golden_"):
        return f"{fixture_id.replace('_', '-')}-{suffix}"
    return f"{fixture_id}-{suffix}"


@dataclass(frozen=True)
class QuerySpec:
    fixture_id: str
    query: str
    style: str
    targets: tuple[str, ...] = ()
    supporting: tuple[str, ...] = ()
    distractors: tuple[str, ...] = ()
    tags: tuple[str, ...] = field(default_factory=tuple)
    leakage_trap: bool = False

    @property
    def answerable(self) -> bool:
        return bool(self.targets)


def _specs() -> list[QuerySpec]:
    return [
        # ------------------------------------------------------------------
        # Dev split
        # ------------------------------------------------------------------
        QuerySpec(
            "nda_01",
            "What obligations apply to the Receiving Party's use and protection of "
            "Confidential Information?",
            "similar_clause",
            targets=(_clause("nda_01", "obligations"),),
            supporting=(_clause("nda_01", "definitions"),),
            distractors=(_clause("nda_01", "exclusions"),),
            tags=("boilerplate", "sibling_overlap"),
            leakage_trap=True,
        ),
        QuerySpec(
            "nda_01",
            "Which information is excluded from confidentiality because it was already "
            "known, public, or independently developed?",
            "negation_exception",
            targets=(_clause("nda_01", "exclusions"),),
            distractors=(_clause("nda_01", "obligations"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "nda_01",
            "How is Confidential Information defined, and what examples does it include?",
            "defined_term",
            targets=(_clause("nda_01", "definitions"),),
            distractors=(_clause("nda_01", "parties"),),
        ),
        QuerySpec(
            "nda_01",
            "When does the NDA begin and how many years does it continue?",
            "date_money_notice",
            targets=(_clause("nda_01", "term"),),
            supporting=(_clause("nda_01", "parties"),),
        ),
        QuerySpec(
            "nda_01",
            "What annual base salary applies to the employee?",
            "unanswerable",
            tags=("domain_cross_check",),
            leakage_trap=True,
        ),
        QuerySpec(
            "nda_02",
            "Which state's law governs the agreement, and how many days' advance notice "
            "is required for notices?",
            "date_money_notice",
            targets=(_clause("nda_02", "governing-law"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "nda_02",
            "May Confidential Information be disclosed when required by law or court "
            "order, and what conditions apply?",
            "negation_exception",
            targets=(_clause("nda_02", "exclusions"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "nda_02",
            "What does Confidential Information mean, and what examples are included?",
            "defined_term",
            targets=(_clause("nda_02", "definitions"),),
            distractors=(_clause("nda_02", "obligations"),),
            tags=("sibling_overlap",),
        ),
        QuerySpec(
            "nda_02",
            "What must happen to confidential information upon a written return or "
            "destruction request?",
            "paraphrase",
            targets=(_clause("nda_02", "term"),),
            supporting=(_clause("nda_02", "obligations"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_01",
            "How many days does Customer have to pay undisputed invoices, and what late "
            "interest rate applies?",
            "date_money_notice",
            targets=(_clause("msa_01", "fees"),),
            tags=("twin_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_01",
            "What notice and cure period applies before terminating for material breach?",
            "date_money_notice",
            targets=(_clause("msa_01", "termination"),),
            tags=("twin_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_01",
            "What is the aggregate liability cap and what categories of claims are "
            "excluded from it?",
            "negation_exception",
            targets=(_clause("msa_01", "liability"),),
            supporting=(_clause("msa_01", "intellectual-property"),),
        ),
        QuerySpec(
            "msa_01",
            "What do Services, Deliverables, and Statement of Work mean?",
            "defined_term",
            targets=(_clause("msa_01", "definitions"),),
            distractors=(_clause("msa_01", "services"),),
        ),
        QuerySpec(
            "msa_02",
            "How long do confidentiality obligations continue after disclosure?",
            "exact_term",
            targets=(_clause("msa_02", "confidentiality"),),
            distractors=(_clause("msa_02", "intellectual-property"),),
            tags=("twin_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_02",
            "Who owns pre-existing tools and materials, and what license does Customer "
            "receive in Deliverables after full payment?",
            "paraphrase",
            targets=(_clause("msa_02", "intellectual-property"),),
            distractors=(_clause("msa_02", "definitions"),),
            tags=("twin_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_02",
            "What is the initial term and the cure period for a material breach?",
            "date_money_notice",
            targets=(_clause("msa_02", "termination"),),
            tags=("twin_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_02",
            "What do Services, Deliverables, and Statement of Work mean?",
            "defined_term",
            targets=(_clause("msa_02", "definitions"),),
            distractors=(_clause("msa_02", "services"),),
            tags=("twin_overlap",),
        ),
        QuerySpec(
            "saas_01",
            "What does Confidential Information include and exclude under the SaaS Agreement?",
            "defined_term",
            targets=(_clause("saas_01", "intellectual-property"),),
            distractors=(_clause("saas_01", "security"),),
        ),
        QuerySpec(
            "saas_01",
            "What monthly availability percentage is required, and what is Customer's "
            "sole remedy if it is missed?",
            "date_money_notice",
            targets=(_clause("saas_01", "service-levels"),),
            supporting=(_clause("saas_01", "subscription"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_01",
            "What security safeguards must Provider maintain, and when must it report a "
            "confirmed incident?",
            "similar_clause",
            targets=(_clause("saas_01", "security"),),
            distractors=(_clause("saas_01", "intellectual-property"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_01",
            "Are subscription fees refundable, and when may Provider suspend access for "
            "overdue accounts?",
            "negation_exception",
            targets=(_clause("saas_01", "fees"),),
            distractors=(_clause("saas_01", "subscription"),),
        ),
        QuerySpec(
            "saas_01",
            "What is the initial term, required non-renewal notice, and governing law?",
            "date_money_notice",
            targets=(_clause("saas_01", "governing-law"),),
            distractors=(_clause("saas_01", "fees"),),
        ),
        QuerySpec(
            "saas_01",
            "What payment deadlines apply to fees and what confidentiality obligations "
            "protect Customer information?",
            "multi_passage",
            targets=(
                _clause("saas_01", "fees"),
                _clause("saas_01", "intellectual-property"),
            ),
        ),
        QuerySpec(
            "saas_02",
            "What subscription right does Provider grant Customer for the hosted service?",
            "exact_term",
            targets=(_clause("saas_02", "subscription"),),
            distractors=(_clause("saas_02", "governing-law"),),
            tags=("sibling_overlap",),
        ),
        QuerySpec(
            "saas_02",
            "What availability does Provider commit to each calendar month and what "
            "remedy follows a failure?",
            "similar_clause",
            targets=(_clause("saas_02", "service-levels"),),
            distractors=(_clause("saas_02", "subscription"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_02",
            "How long is Confidential Information protected, and which information is "
            "excluded from that obligation?",
            "negation_exception",
            targets=(_clause("saas_02", "intellectual-property"),),
            distractors=(_clause("saas_02", "security"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_02",
            "How many days after the invoice date must subscription fees be paid?",
            "date_money_notice",
            targets=(_clause("saas_02", "fees"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_02",
            "Who owns inventions created by an employee within the scope of employment?",
            "unanswerable",
            tags=("domain_cross_check",),
            leakage_trap=True,
        ),
        QuerySpec(
            "employment_01",
            "What is the annual base salary and when may it be increased?",
            "date_money_notice",
            targets=(_clause("employment_01", "compensation"),),
            distractors=(_clause("employment_01", "parties"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "employment_01",
            "What post-termination non-compete restriction applies to Employee and for how long?",
            "paraphrase",
            targets=(_clause("employment_01", "termination"),),
            distractors=(_clause("employment_01", "duties"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "employment_01",
            "Who owns inventions and work product created within the scope of employment?",
            "similar_clause",
            targets=(_clause("employment_01", "intellectual-property"),),
            distractors=(_clause("employment_01", "data-protection"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "employment_01",
            "What confidentiality duties apply during employment and how must personal "
            "data and security incidents be handled?",
            "multi_passage",
            targets=(
                _clause("employment_01", "duties"),
                _clause("employment_01", "data-protection"),
            ),
        ),
        QuerySpec(
            "lease_01",
            "What is the lease term and what annual rent escalation applies?",
            "date_money_notice",
            targets=(_clause("lease_01", "rent"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_01",
            "May Tenant make structural alterations without Landlord's written consent?",
            "negation_exception",
            targets=(_clause("lease_01", "use"),),
            distractors=(_clause("lease_01", "deposit"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_01",
            "What security deposit is required and how may Landlord apply it?",
            "similar_clause",
            targets=(_clause("lease_01", "deposit"),),
            distractors=(_clause("lease_01", "rent"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_01",
            "What insurance must Tenant maintain and who must be named as an additional insured?",
            "paraphrase",
            targets=(_clause("lease_01", "insurance"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_01",
            "What security deposit and insurance obligations does Tenant owe?",
            "multi_passage",
            targets=(
                _clause("lease_01", "deposit"),
                _clause("lease_01", "insurance"),
            ),
        ),
        QuerySpec(
            "golden_msa",
            "What indemnity applies for infringement claims and what is the aggregate "
            "liability cap?",
            "paraphrase",
            targets=(_clause("golden_msa", "liability"),),
            distractors=(_clause("golden_msa", "services"),),
        ),
        QuerySpec(
            "golden_msa",
            "How long does the agreement continue, what law governs it, and what cure "
            "period applies to breach?",
            "date_money_notice",
            targets=(_clause("golden_msa", "governing-law"),),
            supporting=(_clause("golden_msa", "parties"),),
        ),
        QuerySpec(
            "golden_msa",
            "What restrictions apply to working for a competitor after termination?",
            "unanswerable",
            tags=("domain_cross_check",),
            leakage_trap=True,
        ),
        # ------------------------------------------------------------------
        # Held-out split
        # ------------------------------------------------------------------
        QuerySpec(
            "golden_nda",
            "What types of information are included in Confidential Information?",
            "defined_term",
            targets=(_clause("golden_nda", "definition"),),
            distractors=(_clause("golden_nda", "exclusions"),),
        ),
        QuerySpec(
            "golden_nda",
            "When does the agreement expire and what must each Party do on a written request?",
            "date_money_notice",
            targets=(_clause("golden_nda", "term"),),
            supporting=(_clause("golden_nda", "parties"),),
        ),
        QuerySpec(
            "golden_nda",
            "Which information is excluded from the confidentiality duties?",
            "negation_exception",
            targets=(_clause("golden_nda", "exclusions"),),
            distractors=(_clause("golden_nda", "duties"),),
        ),
        QuerySpec(
            "golden_nda",
            "What uptime service level is committed?",
            "unanswerable",
            tags=("domain_cross_check",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_03",
            "How many days does Customer have to pay undisputed invoices, and what late "
            "payment interest applies?",
            "date_money_notice",
            targets=(_clause("msa_03", "fees"),),
            tags=("twin_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_03",
            "What is the initial term and the notice and cure period for termination?",
            "date_money_notice",
            targets=(_clause("msa_03", "termination"),),
            tags=("twin_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_03",
            "What rights do the Parties retain in pre-existing materials and background "
            "intellectual property?",
            "similar_clause",
            targets=(_clause("msa_03", "intellectual-property"),),
            distractors=(_clause("msa_03", "definitions"),),
            tags=("twin_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "msa_03",
            "What do Services, Deliverables, and Statement of Work mean?",
            "defined_term",
            targets=(_clause("msa_03", "definitions"),),
            distractors=(_clause("msa_03", "services"),),
            tags=("twin_overlap",),
        ),
        QuerySpec(
            "msa_03",
            "What fees are payable and what confidentiality obligations protect Customer data?",
            "multi_passage",
            targets=(
                _clause("msa_03", "fees"),
                _clause("msa_03", "confidentiality"),
            ),
            tags=("twin_overlap",),
        ),
        QuerySpec(
            "saas_03",
            "What uptime availability is promised and what credit remedy applies if it is missed?",
            "paraphrase",
            targets=(_clause("saas_03", "service-levels"),),
            supporting=(_clause("saas_03", "subscription"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_03",
            "What is the aggregate liability cap under this agreement?",
            "exact_term",
            targets=(_clause("saas_03", "liability"),),
            distractors=(_clause("saas_03", "fees"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_03",
            "What data security safeguards must Provider maintain and how must it "
            "handle a confirmed incident?",
            "similar_clause",
            targets=(_clause("saas_03", "security"),),
            distractors=(_clause("saas_03", "intellectual-property"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_03",
            "How many years does the agreement run and what notice is needed to prevent renewal?",
            "date_money_notice",
            targets=(_clause("saas_03", "governing-law"),),
            distractors=(_clause("saas_03", "fees"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "saas_03",
            "What are the subscription fee payment terms and how long does the agreement run?",
            "multi_passage",
            targets=(
                _clause("saas_03", "fees"),
                _clause("saas_03", "governing-law"),
            ),
        ),
        QuerySpec(
            "golden_saas",
            "What availability commitment applies each calendar month, excluding what maintenance?",
            "exact_term",
            targets=(_clause("golden_saas", "sla"),),
            distractors=(_clause("golden_saas", "subscription"),),
        ),
        QuerySpec(
            "golden_saas",
            "Within how many hours must a confirmed breach be reported, and what data "
            "protections are required?",
            "date_money_notice",
            targets=(_clause("golden_saas", "security"),),
            distractors=(_clause("golden_saas", "liability"),),
        ),
        QuerySpec(
            "golden_saas",
            "What payment period applies to annual subscription fees, and what are the "
            "initial term and renewal notice period?",
            "date_money_notice",
            targets=(_clause("golden_saas", "fees"),),
            supporting=(_clause("golden_saas", "subscription"),),
        ),
        QuerySpec(
            "golden_saas",
            "What refund is available if Cedar Valley terminates for convenience, and "
            "which law governs?",
            "paraphrase",
            targets=(_clause("golden_saas", "termination"),),
            distractors=(_clause("golden_saas", "fees"),),
        ),
        QuerySpec(
            "golden_saas",
            "What annual salary is paid to the Quality Systems Coordinator?",
            "unanswerable",
            tags=("domain_cross_check",),
            leakage_trap=True,
        ),
        QuerySpec(
            "golden_saas",
            "What availability commitment and security incident notification deadline apply?",
            "multi_passage",
            targets=(
                _clause("golden_saas", "sla"),
                _clause("golden_saas", "security"),
            ),
        ),
        QuerySpec(
            "employment_02",
            "What is the annual base salary and how is compensation reviewed?",
            "date_money_notice",
            targets=(_clause("employment_02", "compensation"),),
            distractors=(_clause("employment_02", "parties"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "employment_02",
            "What notice period applies to termination and what non-compete duration "
            "applies after termination?",
            "date_money_notice",
            targets=(_clause("employment_02", "termination"),),
            distractors=(_clause("employment_02", "duties"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "employment_02",
            "What rights does Employer have in inventions created during employment?",
            "similar_clause",
            targets=(_clause("employment_02", "intellectual-property"),),
            distractors=(_clause("employment_02", "data-protection"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "employment_02",
            "How may Employer process Employee's personal data and what must Employee do "
            "about security incidents?",
            "exact_term",
            targets=(_clause("employment_02", "data-protection"),),
            distractors=(_clause("employment_02", "intellectual-property"),),
        ),
        QuerySpec(
            "employment_02",
            "What confidentiality duties apply during employment and how must personal "
            "data be handled?",
            "multi_passage",
            targets=(
                _clause("employment_02", "duties"),
                _clause("employment_02", "data-protection"),
            ),
        ),
        QuerySpec(
            "golden_employment",
            "What role does Morgan accept and to whom does Morgan report?",
            "exact_term",
            targets=(_clause("golden_employment", "position"),),
            distractors=(_clause("golden_employment", "duties"),),
        ),
        QuerySpec(
            "golden_employment",
            "What annual salary applies and how often is it paid?",
            "date_money_notice",
            targets=(_clause("golden_employment", "compensation"),),
            distractors=(_clause("golden_employment", "position"),),
        ),
        QuerySpec(
            "golden_employment",
            "For how long is Morgan restricted from working for a competing business in "
            "the same region?",
            "negation_exception",
            targets=(_clause("golden_employment", "restrictions"),),
            distractors=(_clause("golden_employment", "duties"),),
        ),
        QuerySpec(
            "golden_employment",
            "Who owns inventions created during employment and what geographic "
            "non-compete restriction applies after termination?",
            "multi_passage",
            targets=(
                _clause("golden_employment", "ip"),
                _clause("golden_employment", "restrictions"),
            ),
        ),
        QuerySpec(
            "golden_employment",
            "What is the monthly base rent and escalation?",
            "unanswerable",
            tags=("domain_cross_check",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_02",
            "What is the lease term and what annual rent escalation applies?",
            "date_money_notice",
            targets=(_clause("lease_02", "rent"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_02",
            "Within how many days must Tenant cure unpaid rent after written notice, and "
            "when may Landlord terminate?",
            "date_money_notice",
            targets=(_clause("lease_02", "default"),),
            distractors=(_clause("lease_02", "rent"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_02",
            "What repair obligations does Tenant have and what does the security deposit cover?",
            "similar_clause",
            targets=(_clause("lease_02", "deposit"),),
            distractors=(_clause("lease_02", "use"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_02",
            "Does an assignment or sublease release Tenant from payment obligations?",
            "negation_exception",
            targets=(_clause("lease_02", "assignment"),),
            distractors=(_clause("lease_02", "deposit"),),
            tags=("sibling_overlap",),
            leakage_trap=True,
        ),
        QuerySpec(
            "lease_02",
            "What insurance must Tenant maintain and how many days does Landlord have to "
            "cure a material breach?",
            "multi_passage",
            targets=(
                _clause("lease_02", "insurance"),
                _clause("lease_02", "default"),
            ),
        ),
        QuerySpec(
            "golden_lease",
            "What is the monthly base rent and what annual escalation percentage applies?",
            "date_money_notice",
            targets=(_clause("golden_lease", "rent"),),
            distractors=(_clause("golden_lease", "premises"),),
        ),
        QuerySpec(
            "golden_lease",
            "What commercial liability insurance must Tenant carry and who must be named?",
            "paraphrase",
            targets=(_clause("golden_lease", "insurance"),),
            distractors=(_clause("golden_lease", "use"),),
        ),
        QuerySpec(
            "golden_lease",
            "What happens if Tenant fails to pay rent within ten days after written notice?",
            "negation_exception",
            targets=(_clause("golden_lease", "default"),),
            distractors=(_clause("golden_lease", "rent"),),
        ),
        QuerySpec(
            "golden_lease",
            "Which law governs the Lease and how must notices be sent?",
            "exact_term",
            targets=(_clause("golden_lease", "governing-law"),),
            distractors=(_clause("golden_lease", "premises"),),
        ),
        QuerySpec(
            "golden_lease",
            "What non-compete restriction applies after employment termination?",
            "unanswerable",
            tags=("domain_cross_check",),
            leakage_trap=True,
        ),
    ]


def _load_sources(
    corpus_dir: Path, golden_dir: Path
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    corpus = json.loads((corpus_dir / "manifest.json").read_text(encoding="utf-8"))
    golden = json.loads((golden_dir / "labels.json").read_text(encoding="utf-8"))
    documents: dict[str, dict[str, Any]] = {}
    clauses: dict[str, dict[str, Any]] = {}
    for source_name, _base_dir, data, filename in (
        ("corpus_v1", corpus_dir, corpus, "pdfs/"),
        ("golden", golden_dir, golden, "pdfs/"),
    ):
        for doc in data["documents"]:
            fixture_id = str(doc["fixture_id"])
            doc_id = str(doc["doc_id"])
            documents[fixture_id] = {
                "doc_id": doc_id,
                "fixture_id": fixture_id,
                "source": source_name,
                "contract_type": str(doc["contract_type"]),
                "filename": f"{filename}{doc['filename']}",
                "title": str(doc.get("title", "")),
            }
            pages = doc["pages"]
            for clause in doc["clauses"]:
                clause_id = str(clause["clause_id"])
                page_no = int(clause["page_no"])
                start = int(clause["char_start"])
                end = int(clause["char_end"])
                page_text = str(pages[page_no - 1]["text"])
                if not (0 <= start < end <= len(page_text)) or not page_text[start:end].strip():
                    raise ValueError(f"invalid clause span for {clause_id}")
                clauses[clause_id] = {
                    "clause_id": clause_id,
                    "fixture_id": fixture_id,
                    "doc_id": doc_id,
                    "page_no": page_no,
                    "page_char_start": start,
                    "page_char_end": end,
                    "category": str(clause.get("category", "")),
                }
    return documents, clauses


def build_dataset(
    corpus_dir: Path = DEFAULT_CORPUS,
    golden_dir: Path = DEFAULT_GOLDEN,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    documents, clauses = _load_sources(corpus_dir, golden_dir)
    fixture_split = {
        fixture_id: split for split, fixtures in SPLIT.items() for fixture_id in fixtures
    }
    if set(fixture_split) != set(documents):
        raise ValueError("split must cover every source document exactly once")
    specs = _specs()
    queries: list[dict[str, Any]] = []
    qrels: list[dict[str, Any]] = []
    seen_text: set[tuple[str, str]] = set()
    for number, spec in enumerate(specs, start=1):
        if spec.fixture_id not in documents:
            raise ValueError(f"unknown fixture {spec.fixture_id}")
        document = documents[spec.fixture_id]
        query_id = f"r2q_{number:03d}"
        query_text = spec.query.strip()
        key = (document["doc_id"], query_text.lower())
        if key in seen_text:
            raise ValueError(f"duplicate query text for {spec.fixture_id}: {query_text}")
        seen_text.add(key)
        if spec.style not in STYLES:
            raise ValueError(f"unknown style {spec.style}")
        if len(query_text) > 2000:
            raise ValueError(f"query too long: {query_id}")
        if spec.answerable:
            if spec.style == "unanswerable":
                raise ValueError(f"unanswerable query must have no targets: {query_id}")
        elif spec.style != "unanswerable":
            raise ValueError(f"answerable style without targets: {query_id}")
        split = fixture_split[spec.fixture_id]
        for clause_id in (*spec.targets, *spec.supporting, *spec.distractors):
            clause = clauses.get(clause_id)
            if clause is None:
                raise ValueError(f"{query_id}: unknown clause {clause_id}")
            if clause["doc_id"] != document["doc_id"]:
                raise ValueError(f"{query_id}: clause {clause_id} is outside document scope")
        target_pages = {clauses[clause_id]["page_no"] for clause_id in spec.targets}
        if spec.style == "multi_passage" and (len(spec.targets) < 2 or len(target_pages) < 2):
            raise ValueError(f"{query_id}: multi_passage needs distinct target pages")
        if spec.style != "multi_passage" and len(spec.targets) > 1:
            raise ValueError(f"{query_id}: only multi_passage may have multiple grade-2 targets")
        tags = list(spec.tags)
        if spec.leakage_trap and "leakage_trap" not in tags:
            tags.append("leakage_trap")
        queries.append(
            {
                "schema_version": 1,
                "dataset": DATASET_VERSION,
                "query_id": query_id,
                "split": split,
                "doc_id": document["doc_id"],
                "fixture_id": spec.fixture_id,
                "source": document["source"],
                "contract_type": document["contract_type"],
                "family": FAMILY_BY_FIXTURE[spec.fixture_id],
                "query": query_text,
                "style": spec.style,
                "answerable": spec.answerable,
                "tags": sorted(tags),
                "target_clause_ids": list(spec.targets),
            }
        )
        for grade, clause_ids in (
            (2, spec.targets),
            (1, spec.supporting),
            (0, spec.distractors),
        ):
            for clause_id in clause_ids:
                clause = clauses[clause_id]
                qrels.append(
                    {
                        "schema_version": 1,
                        "dataset": DATASET_VERSION,
                        "query_id": query_id,
                        "doc_id": document["doc_id"],
                        "fixture_id": spec.fixture_id,
                        "clause_id": clause_id,
                        "page_no": clause["page_no"],
                        "page_char_start": clause["page_char_start"],
                        "page_char_end": clause["page_char_end"],
                        "category": clause["category"],
                        "grade": grade,
                    }
                )
    if not 60 <= len(queries) <= 80:
        raise ValueError(f"query count {len(queries)} outside planned 60..80 range")
    style_counts = {style: 0 for style in STYLES}
    split_counts = {split: 0 for split in SPLIT}
    type_counts: dict[str, int] = {}
    answerable_counts = {"answerable": 0, "unanswerable": 0}
    for query in queries:
        style_counts[str(query["style"])] += 1
        split_counts[str(query["split"])] += 1
        type_counts[str(query["contract_type"])] = (
            type_counts.get(str(query["contract_type"]), 0) + 1
        )
        key_name = "answerable" if query["answerable"] else "unanswerable"
        answerable_counts[key_name] += 1
    if any(count < 7 for count in style_counts.values()):
        raise ValueError(f"under-covered style slice: {style_counts}")
    if set(split_counts) != set(SPLIT):
        raise ValueError(f"split missing queries: {split_counts}")

    doc_manifest = []
    for fixture_id, document in sorted(documents.items()):
        doc_manifest.append(
            {
                "fixture_id": fixture_id,
                "doc_id": document["doc_id"],
                "source": document["source"],
                "contract_type": document["contract_type"],
                "split": fixture_split[fixture_id],
                "family": FAMILY_BY_FIXTURE[fixture_id],
            }
        )
    grade_counts = {str(grade): 0 for grade in (0, 1, 2)}
    for qrel in qrels:
        grade_counts[str(qrel["grade"])] += 1
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "dataset": DATASET_VERSION,
        "description": (
            "Versioned synthetic retrieval benchmark over the R1 corpus_v1 and golden "
            "fixtures. Queries are authored because the fixtures are synthetic; qrels "
            "resolve source-labelled clause spans and are independent of chunking, "
            "embedding, index and retrieval configuration."
        ),
        "authorship": (
            "Synthetic queries authored for R2 in this repository against the R1 "
            "source fixtures; labels are programmatically derived from manifest/label "
            "clause spans. No external human review was performed."
        ),
        "labeling": {
            "unit": "source clause span (page_no + page-relative end-exclusive span)",
            "grades": {
                "2": "target clause answering the query",
                "1": "supporting related clause that does not by itself answer",
                "0": "explicit near-domain distractor clause",
            },
            "chunk_id": (
                "Not stored: chunk ids and boundaries change with chunking config. "
                "The evaluator maps retrieved chunks to qrel spans by page and "
                "character-span overlap."
            ),
            "answerable_queries": "At least one grade-2 target; unanswerable have none.",
        },
        "styles": {style: STYLE_DESCRIPTIONS[style] for style in STYLES},
        "splits": {
            "dev": {
                "description": "Baseline/configuration inspection split only.",
                "fixtures": list(SPLIT["dev"]),
            },
            "held_out": {
                "description": (
                    "Frozen evaluation split; do not tune on it. Split is document-"
                    "disjoint, with the MSA twin pair (msa_02 dev, msa_03 held_out) "
                    "separated to test scope isolation generalization."
                ),
                "fixtures": list(SPLIT["held_out"]),
            },
        },
        "documents": doc_manifest,
        "counts": {
            "queries_total": len(queries),
            "queries_by_split": split_counts,
            "queries_by_style": style_counts,
            "queries_by_contract_type": dict(sorted(type_counts.items())),
            "answerability": answerable_counts,
            "qrels_by_grade": grade_counts,
            "qrels_total": len(qrels),
        },
        "source_datasets": {
            "corpus_v1_manifest": "evals/datasets/corpus_v1/manifest.json",
            "golden_labels": "evals/datasets/golden/labels.json",
        },
        "files": {
            "queries": "retrieval_v1.jsonl",
            "qrels": "retrieval_v1_qrels.jsonl",
        },
        "limitations": [
            f"Tiny synthetic benchmark: {len(documents)} short template-based documents "
            f"and {len(queries)} queries.",
            "Held-out split is document-disjoint but shares synthetic legal templates "
            "with dev; it does not establish generalization to unseen real-world drafting.",
            "Single authored annotation pass without a second human reviewer or "
            "inter-annotator agreement measurement.",
            "Unanswerable queries have no relevance labels; R2 reports them separately "
            "and makes no abstention-quality claim (abstention belongs to R3).",
        ],
    }
    return queries, qrels, manifest


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_dataset(
    *,
    corpus_dir: Path = DEFAULT_CORPUS,
    golden_dir: Path = DEFAULT_GOLDEN,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, Any]:
    queries, qrels, manifest = build_dataset(corpus_dir, golden_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    queries_path = output_dir / manifest["files"]["queries"]
    qrels_path = output_dir / manifest["files"]["qrels"]
    manifest_path = output_dir / f"{DATASET_VERSION}_manifest.json"
    queries_path.write_text(
        "".join(json.dumps(query, sort_keys=True, ensure_ascii=True) + "\n" for query in queries),
        encoding="utf-8",
    )
    qrels_path.write_text(
        "".join(json.dumps(qrel, sort_keys=True, ensure_ascii=True) + "\n" for qrel in qrels),
        encoding="utf-8",
    )
    manifest["file_sha256"] = {
        "queries": _sha256_file(queries_path),
        "qrels": _sha256_file(qrels_path),
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=False, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    manifest = write_dataset(
        corpus_dir=args.corpus,
        golden_dir=args.golden,
        output_dir=args.output_dir,
    )
    counts = manifest["counts"]
    print(
        f"wrote {counts['queries_total']} queries and {counts['qrels_total']} qrels "
        f"to {args.output_dir}"
    )
    print(f"splits={counts['queries_by_split']} styles={counts['queries_by_style']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
