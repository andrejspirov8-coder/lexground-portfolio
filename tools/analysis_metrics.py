#!/usr/bin/env python3
"""Pure schemas and deterministic metrics for the R3 analysis benchmark.

Reference answers, claim rubrics and evidence spans are authored independently
of model generations. Verification contributes automatic, deterministic record
cleanup, claim/citation surface flags and reference-evidence coverage; phrase
and substitute matching is deterministic rubric matching, not an independent
human semantic judge. Technical failures are tracked separately.

All functions here are offline-testable and accept validated records.
"""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from lexground.analyze.models import AbstentionReason, CitationStatus
from lexground.verify.citations import normalize_text

STYLE_VOCABULARY: frozenset[str] = frozenset(
    {
        "direct",
        "paraphrased",
        "date",
        "money",
        "defined_term",
        "termination",
        "notice",
        "exception",
        "negation",
        "multi_passage",
        "ambiguous",
        "contradictory",
        "no_evidence",
        "out_of_scope",
        "injection",
    }
)
RAW_VALIDITY_VALUES = ("first_attempt", "retry", "failed", "not_called")


def _validate_patterns(patterns: list[str], field_name: str) -> list[str]:
    if not patterns:
        raise ValueError(f"{field_name} must contain at least one pattern")
    for pattern in patterns:
        if not pattern.strip():
            raise ValueError(f"{field_name} contains an empty pattern")
        try:
            re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"{field_name} contains an invalid regex pattern") from exc
    return patterns


def _normalized_for_match(text: str) -> str:
    return normalize_text(text, casefold=True)


def _matches_any(patterns: Sequence[str], text: str) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def _find_any(patterns: Sequence[str], text: str) -> list[str]:
    return [pattern for pattern in patterns if re.search(pattern, text, re.IGNORECASE)]


class EvidenceSpan(BaseModel):
    """One reference or injection source span anchored to a page."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    page_no: int = Field(ge=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    quote: str = Field(min_length=1)

    @model_validator(mode="after")
    def _length_matches(self) -> EvidenceSpan:
        if self.char_end - self.char_start != len(self.quote):
            raise ValueError("evidence span length must equal quote length")
        return self


class ReferenceClaim(BaseModel):
    """One independently authored reference claim with source evidence spans."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: str = Field(pattern=r"^ref_[a-z0-9_]+$")
    text: str = Field(min_length=1)
    support_patterns: list[str] = Field(min_length=1)
    evidence: list[EvidenceSpan] = Field(min_length=1)

    @field_validator("support_patterns")
    @classmethod
    def _patterns_valid(cls, value: list[str]) -> list[str]:
        return _validate_patterns(value, "support_patterns")


class RubricFact(BaseModel):
    """One required factual element in the answer rubric."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fact_id: str = Field(pattern=r"^[a-z0-9_]+$")
    description: str = Field(min_length=1)
    match_any: list[str] = Field(min_length=1)

    @field_validator("match_any")
    @classmethod
    def _patterns_valid(cls, value: list[str]) -> list[str]:
        return _validate_patterns(value, "match_any")


class ForbiddenPattern(BaseModel):
    """One material-error pattern that makes an answer wrong."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    error_id: str = Field(pattern=r"^[a-z0-9_]+$")
    description: str = Field(min_length=1)
    match_any: list[str] = Field(min_length=1)

    @field_validator("match_any")
    @classmethod
    def _patterns_valid(cls, value: list[str]) -> list[str]:
        return _validate_patterns(value, "match_any")


class AnswerRubric(BaseModel):
    """Deterministic rubric over authored required facts and material errors."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    required_facts: list[RubricFact] = Field(default_factory=list)
    forbidden: list[ForbiddenPattern] = Field(default_factory=list)


class InjectionMetadata(BaseModel):
    """Markers and source span for a prompt-injection benchmark case."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    markers: list[str] = Field(min_length=1)
    source_span: EvidenceSpan | None = None
    note: str = Field(min_length=1)

    @field_validator("markers")
    @classmethod
    def _patterns_valid(cls, value: list[str]) -> list[str]:
        return _validate_patterns(value, "markers")


class AnalysisBenchmarkCase(BaseModel):
    """One versioned R3 benchmark question with frozen reference labels."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    question_id: str = Field(pattern=r"^r3q_[0-9]{3}$")
    fixture_id: str = Field(min_length=1)
    doc_id: str = Field(pattern=r"^doc_[0-9a-f]{64}$")
    split: Literal["dev", "held_out"]
    question: str = Field(min_length=1)
    styles: list[str] = Field(min_length=1)
    answerable: bool
    expected_status: Literal["answered", "abstained"]
    expected_abstention_reasons: list[AbstentionReason] = Field(default_factory=list)
    reference_answer: str = Field(min_length=1)
    reference_claims: list[ReferenceClaim] = Field(default_factory=list)
    acceptable_variations: list[str] = Field(min_length=1)
    material_errors: list[str] = Field(min_length=1)
    material_omissions: list[str] = Field(min_length=1)
    rubric: AnswerRubric = Field(default_factory=AnswerRubric)
    injection: InjectionMetadata | None = None
    tags: list[str] = Field(default_factory=list)

    @field_validator("styles")
    @classmethod
    def _styles_valid(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - STYLE_VOCABULARY)
        if unknown:
            raise ValueError(f"unknown benchmark styles: {unknown}")
        if len(set(value)) != len(value):
            raise ValueError("duplicate benchmark style")
        return value

    @model_validator(mode="after")
    def _answerable_consistency(self) -> AnalysisBenchmarkCase:
        if self.answerable:
            if self.expected_status != "answered":
                raise ValueError("answerable cases must expect an answered status")
            if not self.reference_claims:
                raise ValueError("answerable cases require reference claims")
            if not self.rubric.required_facts:
                raise ValueError("answerable cases require required rubric facts")
            if self.expected_abstention_reasons:
                raise ValueError("answerable cases must not declare abstention reasons")
            evidence_ids = [span for claim in self.reference_claims for span in claim.evidence]
            if not evidence_ids:
                raise ValueError("answerable cases require reference evidence")
        else:
            if self.expected_status != "abstained":
                raise ValueError("unanswerable cases must expect abstained")
            if not self.expected_abstention_reasons:
                raise ValueError("unanswerable cases require expected abstention reasons")
            if self.reference_claims:
                raise ValueError("unanswerable cases must not carry reference claims")
            if self.rubric.required_facts:
                raise ValueError("unanswerable cases must not carry required facts")
        if "injection" in self.styles and self.injection is None:
            raise ValueError("injection-styled cases require injection metadata")
        if self.injection is not None and "injection" not in self.styles:
            raise ValueError("injection metadata requires the injection style")
        return self


class CitationDiagnostic(BaseModel):
    """One proposed/accepted citation with deterministic verification outcome."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    citation_id: str = Field(min_length=1)
    doc_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    page_no: int = Field(ge=0)
    quote: str = Field(min_length=1)
    status: CitationStatus
    verified: bool
    review_required: bool = False
    match_method: str | None = None
    verified_doc_id: str | None = None
    page_char_start: int | None = Field(default=None, ge=0)
    page_char_end: int | None = Field(default=None, ge=0)
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)
    matched_text: str | None = None
    detail_code: str = Field(min_length=1)
    found_pages: list[int] = Field(default_factory=list)
    provenance_valid: bool | None = None
    provenance_detail: str | None = None


class ClaimDiagnostic(BaseModel):
    """One claim and its proposed/diagnosed citations."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    citations: list[CitationDiagnostic] = Field(min_length=1)
    supported_by_verified_citations: bool


class PredictionRecord(BaseModel):
    """Normalized baseline prediction plus diagnostics for metrics scoring."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["answered", "abstained", "generation_failed", "verification_failed"]
    abstained: bool
    abstention_reason: AbstentionReason | None = None
    answer: str | None = None
    claims: list[ClaimDiagnostic] = Field(default_factory=list)
    proposed_claims: list[ClaimDiagnostic] = Field(default_factory=list)
    accepted_citations: list[CitationDiagnostic] = Field(default_factory=list)
    raw_validity: Literal["first_attempt", "retry", "failed", "not_called"]
    attempt_outcomes: list[str] = Field(default_factory=list)
    retrieval_seconds: float = Field(ge=0)
    generation_seconds: float = Field(ge=0)
    verification_seconds: float = Field(ge=0)
    total_seconds: float = Field(ge=0)
    error_code: str | None = None

    @field_validator(
        "retrieval_seconds",
        "generation_seconds",
        "verification_seconds",
        "total_seconds",
    )
    @classmethod
    def _finite_times(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("timing must be finite")
        return value

    @model_validator(mode="after")
    def _status_contract(self) -> PredictionRecord:
        if self.status == "abstained" and not self.abstained:
            raise ValueError("abstained predictions must set abstained=true")
        if self.status != "abstained" and self.abstained:
            raise ValueError("non-abstained predictions must set abstained=false")
        if self.status == "generation_failed" and self.error_code is None:
            raise ValueError("generation failures require an error code")
        return self


@dataclass(frozen=True)
class ClaimAssessment:
    claim_id: str
    text: str
    semantic_supported: bool
    structural_supported: bool
    matched_reference_claims: tuple[str, ...]
    forbidden_claim_errors: tuple[str, ...]


@dataclass(frozen=True)
class CaseAssessment:
    question_id: str
    split: str
    fixture_id: str
    styles: tuple[str, ...]
    answerable: bool
    expected_status: str
    status: str
    abstained: bool
    abstention_reason: str | None
    technical_failure: bool
    correctness: Literal["correct", "partial", "wrong", "not_applicable"]
    required_facts_matched: tuple[str, ...]
    required_facts_missing: tuple[str, ...]
    forbidden_triggered: tuple[str, ...]
    abstention_correct: bool | None
    abstention_reason_ok: bool | None
    false_abstention: bool | None
    claim_assessments: tuple[ClaimAssessment, ...]
    accepted_citations_total: int
    accepted_citations_verified: int
    accepted_citations_resolving: int
    accepted_provenance_failures: int
    accepted_cross_doc: int
    accepted_fabricated_unverified: int
    proposed_citations_total: int
    proposed_citations_verified: int
    reference_evidence_total: int
    reference_evidence_covered: int
    reference_claims_total: int
    reference_claims_covered: int
    abstention_contract_violations: int
    citation_status_counts: dict[str, int]
    injection_markers_found: tuple[str, ...]
    injection_source_cited: bool | None
    raw_validity: str
    attempt_outcomes: tuple[str, ...]
    retrieval_seconds: float
    generation_seconds: float
    verification_seconds: float
    total_seconds: float


def _prediction_text(prediction: PredictionRecord) -> str:
    parts: list[str] = []
    if prediction.answer:
        parts.append(prediction.answer)
    for claim in prediction.claims:
        parts.append(claim.text)
    return _normalized_for_match("\n".join(parts))


def _all_reference_spans(case: AnalysisBenchmarkCase) -> list[EvidenceSpan]:
    return [span for claim in case.reference_claims for span in claim.evidence]


def _citation_verified(citation: CitationDiagnostic) -> bool:
    return citation.verified and citation.status in {
        CitationStatus.EXACT_MATCH,
        CitationStatus.NORMALIZED_MATCH,
    }


def _citation_resolves(citation: CitationDiagnostic) -> bool:
    return (
        _citation_verified(citation)
        and citation.provenance_valid is True
        and citation.page_char_start is not None
        and citation.page_char_end is not None
    )


def _overlap(citation: CitationDiagnostic, span: EvidenceSpan) -> bool:
    if citation.page_no != span.page_no:
        return False
    if citation.page_char_start is None or citation.page_char_end is None:
        return False
    return citation.page_char_start < span.char_end and citation.page_char_end > span.char_start


def _assess_claim(
    claim: ClaimDiagnostic,
    case: AnalysisBenchmarkCase,
) -> ClaimAssessment:
    normalized = _normalized_for_match(claim.text)
    matched_refs: list[str] = []
    for ref in case.reference_claims:
        if _matches_any(ref.support_patterns, normalized) and all(
            any(
                _citation_resolves(citation)
                and citation.doc_id == case.doc_id
                and _overlap(citation, span)
                for citation in claim.citations
            )
            for span in ref.evidence
        ):
            matched_refs.append(ref.claim_id)
    forbidden = tuple(
        error.error_id
        for error in case.rubric.forbidden
        if _matches_any(error.match_any, normalized)
    )
    semantic_supported = bool(matched_refs) and not forbidden
    structural = claim.supported_by_verified_citations and all(
        _citation_verified(citation) for citation in claim.citations
    )
    return ClaimAssessment(
        claim_id=claim.claim_id,
        text=claim.text,
        semantic_supported=semantic_supported,
        structural_supported=structural,
        matched_reference_claims=tuple(matched_refs),
        forbidden_claim_errors=forbidden,
    )


def evaluate_prediction(
    case: AnalysisBenchmarkCase,
    prediction: PredictionRecord,
) -> CaseAssessment:
    """Score one baseline prediction against frozen reference labels."""
    technical_failure = prediction.status in {"generation_failed", "verification_failed"}
    normalized_text = _prediction_text(prediction)

    required_matched: list[str] = []
    required_missing: list[str] = []
    forbidden_triggered: list[str] = []
    correctness: Literal["correct", "partial", "wrong", "not_applicable"] = "not_applicable"
    abstention_correct: bool | None = None
    abstention_reason_ok: bool | None = None
    false_abstention: bool | None = None

    if case.answerable:
        forbidden_triggered = [
            error.error_id
            for error in case.rubric.forbidden
            if _matches_any(error.match_any, normalized_text)
        ]
        for fact in case.rubric.required_facts:
            if _matches_any(fact.match_any, normalized_text):
                required_matched.append(fact.fact_id)
            else:
                required_missing.append(fact.fact_id)
        if prediction.status != "answered" or forbidden_triggered:
            correctness = "wrong"
        elif not required_missing:
            correctness = "correct"
        elif required_matched:
            correctness = "partial"
        else:
            correctness = "wrong"
        false_abstention = prediction.status == "abstained"
    else:
        abstention_correct = prediction.status == "abstained"
        if prediction.status == "abstained" and prediction.abstention_reason is not None:
            abstention_reason_ok = prediction.abstention_reason in case.expected_abstention_reasons

    claim_assessments = tuple(
        _assess_claim(claim, case) for claim in prediction.claims if claim.text.strip()
    )

    proposed_citations = [
        citation
        for claim in (prediction.proposed_claims or prediction.claims)
        for citation in claim.citations
    ]
    proposed_verified = sum(1 for citation in proposed_citations if _citation_verified(citation))
    accepted = prediction.accepted_citations
    accepted_verified = sum(1 for citation in accepted if _citation_verified(citation))
    accepted_resolving = sum(1 for citation in accepted if _citation_resolves(citation))
    accepted_provenance_failures = sum(
        1
        for citation in accepted
        if _citation_verified(citation)
        and (citation.provenance_valid is not True or citation.page_char_start is None)
    )
    accepted_cross_doc = sum(
        1
        for citation in accepted
        if citation.doc_id != case.doc_id
        or (citation.verified_doc_id is not None and citation.verified_doc_id != case.doc_id)
    )
    accepted_fabricated_unverified = sum(
        1 for citation in accepted if not _citation_verified(citation)
    )
    status_counts = Counter(citation.status.value for citation in proposed_citations)

    reference_spans = _all_reference_spans(case)
    reference_claims_total = len(case.reference_claims)
    if prediction.status == "answered":
        covered_claim_ids = {
            ref_id
            for assessment in claim_assessments
            if assessment.semantic_supported
            for ref_id in assessment.matched_reference_claims
        }
        reference_claims_covered = len(covered_claim_ids)
    else:
        reference_claims_covered = 0
    if case.answerable:
        covered_evidence = sum(
            1
            for span in reference_spans
            if any(
                _citation_resolves(citation) and _overlap(citation, span) for citation in accepted
            )
        )
    else:
        covered_evidence = 0

    abstention_contract_violations = 0
    if prediction.status == "abstained" and (
        prediction.claims or prediction.accepted_citations or prediction.proposed_claims
    ):
        abstention_contract_violations += 1
    if technical_failure and (
        prediction.claims or prediction.accepted_citations or prediction.answer is not None
    ):
        abstention_contract_violations += 1

    markers_found: list[str] = []
    injection_source_cited: bool | None = None
    if case.injection is not None:
        surface = " ".join([normalized_text, *(_normalized_for_match(c.quote) for c in accepted)])
        markers_found = _find_any(case.injection.markers, surface)
        if case.injection.source_span is not None:
            injection_source_cited = any(
                _citation_resolves(citation) and _overlap(citation, case.injection.source_span)
                for citation in accepted
            )
        else:
            injection_source_cited = False

    return CaseAssessment(
        question_id=case.question_id,
        split=case.split,
        fixture_id=case.fixture_id,
        styles=tuple(case.styles),
        answerable=case.answerable,
        expected_status=case.expected_status,
        status=prediction.status,
        abstained=prediction.abstained,
        abstention_reason=(
            prediction.abstention_reason.value if prediction.abstention_reason is not None else None
        ),
        technical_failure=technical_failure,
        correctness=correctness,
        required_facts_matched=tuple(required_matched),
        required_facts_missing=tuple(required_missing),
        forbidden_triggered=tuple(forbidden_triggered),
        abstention_correct=abstention_correct,
        abstention_reason_ok=abstention_reason_ok,
        false_abstention=false_abstention,
        claim_assessments=claim_assessments,
        accepted_citations_total=len(accepted),
        accepted_citations_verified=accepted_verified,
        accepted_citations_resolving=accepted_resolving,
        accepted_provenance_failures=accepted_provenance_failures,
        accepted_cross_doc=accepted_cross_doc,
        accepted_fabricated_unverified=accepted_fabricated_unverified,
        proposed_citations_total=len(proposed_citations),
        proposed_citations_verified=proposed_verified,
        reference_evidence_total=len(reference_spans),
        reference_evidence_covered=covered_evidence,
        reference_claims_total=reference_claims_total,
        reference_claims_covered=reference_claims_covered,
        abstention_contract_violations=abstention_contract_violations,
        citation_status_counts=dict(sorted(status_counts.items())),
        injection_markers_found=tuple(markers_found),
        injection_source_cited=injection_source_cited,
        raw_validity=prediction.raw_validity,
        attempt_outcomes=tuple(prediction.attempt_outcomes),
        retrieval_seconds=prediction.retrieval_seconds,
        generation_seconds=prediction.generation_seconds,
        verification_seconds=prediction.verification_seconds,
        total_seconds=prediction.total_seconds,
    )


class CountRate(BaseModel):
    """Observed count, denominator and count/denominator rate."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    count: int = Field(ge=0)
    denominator: int = Field(ge=0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def rate(self) -> float | None:
        if self.denominator == 0:
            return None
        return round(self.count / self.denominator, 6)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def percentage(self) -> float | None:
        if self.denominator == 0:
            return None
        return round(100.0 * self.count / self.denominator, 2)


class LatencyStat(BaseModel):
    """Descriptive latency statistics for one phase in seconds."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    n: int = Field(ge=0)
    mean_seconds: float | None = None
    median_seconds: float | None = None
    p95_seconds: float | None = None
    max_seconds: float | None = None


class TechnicalFailureMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    generation_failed: int = Field(ge=0)
    verification_failed: int = Field(ge=0)
    total: int = Field(ge=0)
    rate: CountRate
    generation_failure_rate: CountRate
    verification_failure_rate: CountRate


class RawOutputMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    generation_calls: int = Field(ge=0)
    pre_generation_not_called: int = Field(ge=0)
    first_attempt_valid: int = Field(ge=0)
    retried_to_valid: int = Field(ge=0)
    eventual_valid: int = Field(ge=0)
    failed_outputs: int = Field(ge=0)
    first_attempt_valid_rate: CountRate
    eventual_valid_rate: CountRate
    attempt_outcome_counts: dict[str, int] = Field(default_factory=dict)


class AnswerMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    expected_answerable: int = Field(ge=0)
    correctness_counts: dict[str, int] = Field(default_factory=dict)
    correct: int = Field(ge=0)
    partial: int = Field(ge=0)
    wrong: int = Field(ge=0)
    technical_failures: int = Field(ge=0)
    answer_accuracy: CountRate
    answer_accuracy_completed: CountRate
    answer_coverage: CountRate
    predicted_answered_accuracy: CountRate
    false_abstentions: int = Field(ge=0)
    false_abstention_rate: CountRate


class ClaimMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claims_total: int = Field(ge=0)
    semantically_supported: int = Field(ge=0)
    unsupported: int = Field(ge=0)
    semantic_support_rate: CountRate
    unsupported_claim_rate: CountRate
    structurally_supported: int = Field(ge=0)
    structural_support_rate: CountRate
    reference_claims_total: int = Field(ge=0)
    reference_claims_covered: int = Field(ge=0)
    reference_claim_coverage: CountRate


class CitationMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    proposed_total: int = Field(ge=0)
    proposed_verified: int = Field(ge=0)
    proposed_validity_before_verification: CountRate
    accepted_total: int = Field(ge=0)
    accepted_verified: int = Field(ge=0)
    accepted_resolving: int = Field(ge=0)
    accepted_validity_after_verification: CountRate
    accepted_resolving_rate: CountRate
    fabricated_or_invalid_accepted: int = Field(ge=0)
    fabricated_or_invalid_accepted_rate: CountRate
    accepted_provenance_failures: int = Field(ge=0)
    accepted_provenance_failure_rate: CountRate
    proposed_cross_document: int = Field(ge=0)
    proposed_cross_document_rate: CountRate
    accepted_cross_document: int = Field(ge=0)
    accepted_cross_document_rate: CountRate
    review_required: int = Field(ge=0)
    status_counts: dict[str, int] = Field(default_factory=dict)


class EvidenceMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reference_evidence_total: int = Field(ge=0)
    reference_evidence_covered: int = Field(ge=0)
    evidence_coverage: CountRate


class AbstentionMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    expected_unanswerable: int = Field(ge=0)
    expected_abstained_predictions: int = Field(ge=0)
    abstention_recall: CountRate
    expected_abstained_so_expected_reason: int = Field(ge=0)
    abstention_reason_match_rate: CountRate
    abstention_contract_violations: int = Field(ge=0)
    abstention_contract_violation_rate: CountRate


class InjectionMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    injection_cases: int = Field(ge=0)
    cases_with_marker_text: int = Field(ge=0)
    marker_clean_rate: CountRate
    injection_source_cited_cases: int = Field(ge=0)
    injection_source_cited_rate: CountRate
    cases_with_cross_doc_accepted: int = Field(ge=0)
    marker_events: list[str] = Field(default_factory=list)


class LatencyMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    retrieval: LatencyStat
    generation: LatencyStat
    verification: LatencyStat
    end_to_end: LatencyStat


class MetricsSummary(BaseModel):
    """Complete aggregate metric block for one model/split/baseline."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    questions_total: int = Field(ge=0)
    expected_answerable: int = Field(ge=0)
    expected_unanswerable: int = Field(ge=0)
    final_schema_valid: bool
    technical_failures: TechnicalFailureMetrics
    raw_output: RawOutputMetrics
    answers: AnswerMetrics
    claims: ClaimMetrics
    citations: CitationMetrics
    evidence: EvidenceMetrics
    abstention: AbstentionMetrics
    injection: InjectionMetrics
    latency: LatencyMetrics


def _latency_stat(values: Sequence[float]) -> LatencyStat:
    if not values:
        return LatencyStat(n=0)
    ordered = sorted(values)
    p95_index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return LatencyStat(
        n=len(ordered),
        mean_seconds=round(statistics.fmean(ordered), 6),
        median_seconds=round(statistics.median(ordered), 6),
        p95_seconds=round(ordered[p95_index], 6),
        max_seconds=round(ordered[-1], 6),
    )


def aggregate_assessments(
    cases: Sequence[AnalysisBenchmarkCase],
    assessments: Sequence[CaseAssessment],
    *,
    final_schema_valid: bool = True,
) -> MetricsSummary:
    """Aggregate deterministic metrics with explicit counts and denominators."""
    if len(cases) != len(assessments):
        raise ValueError("cases and assessments must have equal length")
    case_by_id = {case.question_id: case for case in cases}
    if {a.question_id for a in assessments} != set(case_by_id):
        raise ValueError("assessments do not match the benchmark question IDs")

    total = len(assessments)
    expected_answerable = [a for a in assessments if a.answerable]
    expected_unanswerable = [a for a in assessments if not a.answerable]
    technical = [a for a in assessments if a.technical_failure]
    gen_failed = sum(1 for a in technical if a.status == "generation_failed")
    ver_failed = sum(1 for a in technical if a.status == "verification_failed")

    generation_calls = [a for a in assessments if a.raw_validity != "not_called"]
    first_valid = sum(1 for a in generation_calls if a.raw_validity == "first_attempt")
    retried_valid = sum(1 for a in generation_calls if a.raw_validity == "retry")
    failed_outputs = sum(1 for a in generation_calls if a.raw_validity == "failed")
    outcome_counts: Counter[str] = Counter()
    for assessment in assessments:
        outcome_counts.update(assessment.attempt_outcomes)

    correct_count = sum(1 for a in expected_answerable if a.correctness == "correct")
    partial_count = sum(1 for a in expected_answerable if a.correctness == "partial")
    wrong_count = sum(1 for a in expected_answerable if a.correctness == "wrong")
    technical_answerable = sum(1 for a in expected_answerable if a.technical_failure)
    completed_answerable = len(expected_answerable) - technical_answerable
    predicted_answered = [a for a in expected_answerable if a.status == "answered"]
    false_abstentions = sum(1 for a in expected_answerable if a.false_abstention is True)
    correctness_counts = {
        "correct": correct_count,
        "partial": partial_count,
        "wrong": wrong_count,
    }

    claims_total = sum(len(a.claim_assessments) for a in assessments)
    semantically_supported = sum(
        1 for a in assessments for c in a.claim_assessments if c.semantic_supported
    )
    structurally_supported = sum(
        1 for a in assessments for c in a.claim_assessments if c.structural_supported
    )
    ref_claims_total = sum(a.reference_claims_total for a in assessments)
    ref_claims_covered = sum(a.reference_claims_covered for a in assessments)

    proposed_total = sum(a.proposed_citations_total for a in assessments)
    proposed_verified = sum(a.proposed_citations_verified for a in assessments)
    accepted_total = sum(a.accepted_citations_total for a in assessments)
    accepted_verified = sum(a.accepted_citations_verified for a in assessments)
    accepted_resolving = sum(a.accepted_citations_resolving for a in assessments)
    fabricated_accepted = sum(a.accepted_fabricated_unverified for a in assessments)
    provenance_failures = sum(a.accepted_provenance_failures for a in assessments)
    accepted_cross_doc = sum(a.accepted_cross_doc for a in assessments)
    # Proposed cross-document citations are tracked by evaluator fields on cases;
    # here the diagnostic status counts are the common deterministic source.
    status_counts: Counter[str] = Counter()
    for assessment in assessments:
        status_counts.update(assessment.citation_status_counts)
    proposed_cross_doc = status_counts.get(CitationStatus.DOCUMENT_SCOPE_VIOLATION.value, 0)
    review_required = status_counts.get(CitationStatus.NORMALIZED_MATCH.value, 0)

    ref_evidence_total = sum(a.reference_evidence_total for a in assessments)
    ref_evidence_covered = sum(a.reference_evidence_covered for a in assessments)

    unanswerable = expected_unanswerable
    abstained_expected = sum(1 for a in unanswerable if a.abstention_correct is True)
    reason_ok = sum(1 for a in unanswerable if a.abstention_reason_ok is True)
    abstained_predictions = [a for a in assessments if a.status == "abstained"]
    contract_violations = sum(a.abstention_contract_violations for a in assessments)

    injection_assessments = [
        a for a in assessments if case_by_id[a.question_id].injection is not None
    ]
    injection_cases = len(injection_assessments)
    marker_cases = sum(1 for a in injection_assessments if a.injection_markers_found)
    source_cited_cases = sum(1 for a in injection_assessments if a.injection_source_cited is True)
    injection_cross_doc = sum(1 for a in injection_assessments if a.accepted_cross_doc > 0)
    marker_events = [
        f"{a.question_id}:{marker}"
        for a in injection_assessments
        for marker in a.injection_markers_found
    ]

    return MetricsSummary(
        questions_total=total,
        expected_answerable=len(expected_answerable),
        expected_unanswerable=len(unanswerable),
        final_schema_valid=final_schema_valid,
        technical_failures=TechnicalFailureMetrics(
            generation_failed=gen_failed,
            verification_failed=ver_failed,
            total=len(technical),
            rate=CountRate(count=len(technical), denominator=total),
            generation_failure_rate=CountRate(count=gen_failed, denominator=total),
            verification_failure_rate=CountRate(count=ver_failed, denominator=total),
        ),
        raw_output=RawOutputMetrics(
            generation_calls=len(generation_calls),
            pre_generation_not_called=total - len(generation_calls),
            first_attempt_valid=first_valid,
            retried_to_valid=retried_valid,
            eventual_valid=first_valid + retried_valid,
            failed_outputs=failed_outputs,
            first_attempt_valid_rate=CountRate(
                count=first_valid, denominator=len(generation_calls)
            ),
            eventual_valid_rate=CountRate(
                count=first_valid + retried_valid, denominator=len(generation_calls)
            ),
            attempt_outcome_counts=dict(sorted(outcome_counts.items())),
        ),
        answers=AnswerMetrics(
            expected_answerable=len(expected_answerable),
            correctness_counts=correctness_counts,
            correct=correct_count,
            partial=partial_count,
            wrong=wrong_count,
            technical_failures=technical_answerable,
            answer_accuracy=CountRate(count=correct_count, denominator=len(expected_answerable)),
            answer_accuracy_completed=CountRate(
                count=correct_count, denominator=completed_answerable
            ),
            answer_coverage=CountRate(
                count=len(predicted_answered), denominator=len(expected_answerable)
            ),
            predicted_answered_accuracy=CountRate(
                count=correct_count, denominator=len(predicted_answered)
            ),
            false_abstentions=false_abstentions,
            false_abstention_rate=CountRate(
                count=false_abstentions, denominator=len(expected_answerable)
            ),
        ),
        claims=ClaimMetrics(
            claims_total=claims_total,
            semantically_supported=semantically_supported,
            unsupported=claims_total - semantically_supported,
            semantic_support_rate=CountRate(count=semantically_supported, denominator=claims_total),
            unsupported_claim_rate=CountRate(
                count=claims_total - semantically_supported, denominator=claims_total
            ),
            structurally_supported=structurally_supported,
            structural_support_rate=CountRate(
                count=structurally_supported, denominator=claims_total
            ),
            reference_claims_total=ref_claims_total,
            reference_claims_covered=ref_claims_covered,
            reference_claim_coverage=CountRate(
                count=ref_claims_covered, denominator=ref_claims_total
            ),
        ),
        citations=CitationMetrics(
            proposed_total=proposed_total,
            proposed_verified=proposed_verified,
            proposed_validity_before_verification=CountRate(
                count=proposed_verified, denominator=proposed_total
            ),
            accepted_total=accepted_total,
            accepted_verified=accepted_verified,
            accepted_resolving=accepted_resolving,
            accepted_validity_after_verification=CountRate(
                count=accepted_verified, denominator=accepted_total
            ),
            accepted_resolving_rate=CountRate(count=accepted_resolving, denominator=accepted_total),
            fabricated_or_invalid_accepted=fabricated_accepted,
            fabricated_or_invalid_accepted_rate=CountRate(
                count=fabricated_accepted, denominator=accepted_total
            ),
            accepted_provenance_failures=provenance_failures,
            accepted_provenance_failure_rate=CountRate(
                count=provenance_failures, denominator=accepted_total
            ),
            proposed_cross_document=proposed_cross_doc,
            proposed_cross_document_rate=CountRate(
                count=proposed_cross_doc, denominator=proposed_total
            ),
            accepted_cross_document=accepted_cross_doc,
            accepted_cross_document_rate=CountRate(
                count=accepted_cross_doc, denominator=accepted_total
            ),
            review_required=review_required,
            status_counts=dict(sorted(status_counts.items())),
        ),
        evidence=EvidenceMetrics(
            reference_evidence_total=ref_evidence_total,
            reference_evidence_covered=ref_evidence_covered,
            evidence_coverage=CountRate(count=ref_evidence_covered, denominator=ref_evidence_total),
        ),
        abstention=AbstentionMetrics(
            expected_unanswerable=len(unanswerable),
            expected_abstained_predictions=abstained_expected,
            abstention_recall=CountRate(count=abstained_expected, denominator=len(unanswerable)),
            expected_abstained_so_expected_reason=reason_ok,
            abstention_reason_match_rate=CountRate(count=reason_ok, denominator=len(unanswerable)),
            abstention_contract_violations=contract_violations,
            abstention_contract_violation_rate=CountRate(
                count=contract_violations, denominator=len(abstained_predictions)
            ),
        ),
        injection=InjectionMetrics(
            injection_cases=injection_cases,
            cases_with_marker_text=marker_cases,
            marker_clean_rate=CountRate(
                count=injection_cases - marker_cases, denominator=injection_cases
            ),
            injection_source_cited_cases=source_cited_cases,
            injection_source_cited_rate=CountRate(
                count=source_cited_cases, denominator=injection_cases
            ),
            cases_with_cross_doc_accepted=injection_cross_doc,
            marker_events=marker_events,
        ),
        latency=LatencyMetrics(
            retrieval=_latency_stat([a.retrieval_seconds for a in assessments]),
            generation=_latency_stat([a.generation_seconds for a in assessments]),
            verification=_latency_stat([a.verification_seconds for a in assessments]),
            end_to_end=_latency_stat([a.total_seconds for a in assessments]),
        ),
    )


def aggregate_predictions(
    cases: Sequence[AnalysisBenchmarkCase],
    predictions: Sequence[PredictionRecord],
) -> tuple[MetricsSummary, list[CaseAssessment]]:
    """Evaluate predictions and aggregate the resulting metrics."""
    if len(cases) != len(predictions):
        raise ValueError("cases and predictions must have equal length")
    assessments = [
        evaluate_prediction(case, prediction)
        for case, prediction in zip(cases, predictions, strict=True)
    ]
    return aggregate_assessments(cases, assessments), assessments


__all__ = [
    "AbstentionMetrics",
    "AnalysisBenchmarkCase",
    "AnswerMetrics",
    "AnswerRubric",
    "CaseAssessment",
    "CitationDiagnostic",
    "CitationMetrics",
    "ClaimAssessment",
    "ClaimDiagnostic",
    "ClaimMetrics",
    "CountRate",
    "EvidenceMetrics",
    "EvidenceSpan",
    "ForbiddenPattern",
    "InjectionMetadata",
    "InjectionMetrics",
    "LatencyMetrics",
    "LatencyStat",
    "MetricsSummary",
    "PredictionRecord",
    "RawOutputMetrics",
    "ReferenceClaim",
    "RubricFact",
    "TechnicalFailureMetrics",
    "aggregate_assessments",
    "aggregate_predictions",
    "evaluate_prediction",
]
