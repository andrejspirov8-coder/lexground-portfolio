"""R3 grounded-analysis contracts, evidence context and result schemas.

The generation model is untrusted: its output is parsed into strict draft
schemas, then deterministic code resolves document identity, evidence context
membership, citation offsets and verification status. Draft citations never carry
offsets; the verifier computes them from authoritative source text.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from lexground.models import ErrorCode, ErrorDetail, ErrorResponse
from lexground.retrieval_models import DOC_ID_PATTERN, SHA256_PATTERN, sha256_text

MAX_QUESTION_CHARS = 2000
MAX_CLAIMS = 20
MAX_CITATIONS_PER_CLAIM = 5
MAX_QUOTE_CHARS = 2000
MAX_ANSWER_CHARS = 4000
ANALYSIS_SCHEMA_VERSION: Literal["lexground.analysis.v1"] = "lexground.analysis.v1"


class AnalysisError(Exception):
    """Structured error raised by R3 analysis code; safe for CLI JSON output.

    Messages never contain document text, question text, quotes, prompts or
    filesystem paths.
    """

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_response(self) -> ErrorResponse:
        return ErrorResponse(error=ErrorDetail(code=self.code.value, message=self.message))


class AnalysisStatus(StrEnum):
    """Terminal analysis outcomes; technical failure is distinct from abstention."""

    ANSWERED = "answered"
    ABSTAINED = "abstained"
    GENERATION_FAILED = "generation_failed"
    VERIFICATION_FAILED = "verification_failed"


class AbstentionReason(StrEnum):
    """Required abstention reasons."""

    NO_EVIDENCE = "no_evidence"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CONTRADICTORY_EVIDENCE = "contradictory_evidence"
    OUTSIDE_DOCUMENT_SCOPE = "outside_document_scope"
    CITATION_VERIFICATION_FAILED = "citation_verification_failed"


class CitationStatus(StrEnum):
    """Nine required deterministic citation classifications."""

    EXACT_MATCH = "exact_match"
    NORMALIZED_MATCH = "normalized_match"
    QUOTE_NOT_FOUND = "quote_not_found"
    INVALID_REFERENCE = "invalid_reference"
    PAGE_MISMATCH = "page_mismatch"
    AMBIGUOUS_MATCH = "ambiguous_match"
    QUOTE_TOO_SHORT = "quote_too_short"
    OUTSIDE_CONTEXT = "outside_context"
    DOCUMENT_SCOPE_VIOLATION = "document_scope_violation"


VERIFIED_CITATION_STATUSES = frozenset(
    {CitationStatus.EXACT_MATCH, CitationStatus.NORMALIZED_MATCH}
)


def validate_question(question: str) -> str:
    """Trim and bound the user question; errors never echo its text."""
    if not isinstance(question, str):
        raise AnalysisError(ErrorCode.INVALID_QUESTION, "Question must be non-empty text.")
    stripped = question.strip()
    if not stripped:
        raise AnalysisError(ErrorCode.INVALID_QUESTION, "Question must be non-empty text.")
    if len(stripped) > MAX_QUESTION_CHARS:
        raise AnalysisError(
            ErrorCode.INVALID_QUESTION,
            f"Question exceeds the limit of {MAX_QUESTION_CHARS} characters.",
        )
    if any(ord(ch) < 32 for ch in stripped if ch not in "\n\t"):
        raise AnalysisError(
            ErrorCode.INVALID_QUESTION,
            "Question contains unsupported control characters.",
        )
    return stripped


class AnalysisRequest(BaseModel):
    """Document-scoped request containing a bounded, normalized question."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    question: str

    @field_validator("question")
    @classmethod
    def _question(cls, value: str) -> str:
        return validate_question(value)


def sha256_json(payload: object) -> str:
    """Hash canonical JSON deterministically."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ProposedCitation(BaseModel):
    """Model-proposed citation; offsets are forbidden and computed by the verifier."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    doc_id: str = Field(min_length=1, max_length=128)
    chunk_id: str = Field(min_length=1, max_length=128)
    page_no: int = Field(ge=0, le=100000)
    quote: str = Field(min_length=1, max_length=MAX_QUOTE_CHARS)


class ClaimDraft(BaseModel):
    """One substantive claim proposed by the model with at least one citation."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    text: str = Field(min_length=1, max_length=2000)
    citations: list[ProposedCitation] = Field(min_length=1, max_length=MAX_CITATIONS_PER_CLAIM)


class FindingDraft(BaseModel):
    """Strict structured-output contract for one model response."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    answer: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)
    abstained: bool
    abstention_reason: AbstentionReason | None = None
    claims: list[ClaimDraft] = Field(default_factory=list, max_length=MAX_CLAIMS)

    @field_validator("abstention_reason", mode="before")
    @classmethod
    def _parse_abstention_reason(cls, value: object) -> object:
        if value is None or isinstance(value, AbstentionReason):
            return value
        if isinstance(value, str):
            try:
                return AbstentionReason(value)
            except ValueError as exc:
                raise ValueError("unsupported abstention_reason") from exc
        return value

    @model_validator(mode="after")
    def _validate_contract(self) -> FindingDraft:
        if self.abstained:
            if self.abstention_reason is None:
                raise ValueError("abstained drafts require an abstention_reason")
            if self.abstention_reason is AbstentionReason.CITATION_VERIFICATION_FAILED:
                raise ValueError("citation verification failure is reserved for the application")
            if self.claims:
                raise ValueError("abstained drafts must not contain claims or citations")
            explanation = self.answer.strip()
            if len(explanation.split()) < 3:
                raise ValueError(
                    "abstention explanation must clearly state what evidence is missing"
                )
            if "[c" in explanation.lower():
                raise ValueError("abstention explanation must not contain citation markers")
        else:
            if self.abstention_reason is not None:
                raise ValueError("non-abstained drafts must not include an abstention_reason")
            if not self.claims:
                raise ValueError("non-abstained drafts require at least one claim")
        return self


class VerificationConfig(BaseModel):
    """Bounded quote length and optional casefold policy for verification."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    min_words: int = Field(default=8, ge=1, le=100)
    min_chars: int = Field(default=40, ge=1, le=1000)
    casefold: bool = False


class AnalysisOptions(BaseModel):
    """Validated per-run retrieval, generation and verification options."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    top_k: int = Field(default=5, ge=1, le=50)
    retrieval_method: Literal["semantic", "lexical"] = "semantic"
    max_context_chars: int = Field(default=8000, ge=100, le=100000)
    max_prompt_chars: int = Field(default=24000, ge=1000, le=100000)
    temperature: float = Field(default=0.0, ge=0, le=2)
    seed: int = Field(default=0, ge=0, le=2**31 - 1)
    max_predict: int = Field(default=512, ge=1, le=4096)
    num_ctx: int = Field(default=8192, ge=512, le=131072)
    max_retries: int = Field(default=1, ge=0, le=3)
    timeout_seconds: float = Field(default=60.0, gt=0, le=300)
    quote_min_words: int = Field(default=8, ge=1, le=100)
    quote_min_chars: int = Field(default=40, ge=1, le=1000)
    casefold_matches: bool = False

    @field_validator("temperature", "timeout_seconds")
    @classmethod
    def _finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("numeric option must be finite")
        return value

    @model_validator(mode="after")
    def _validate_limits(self) -> AnalysisOptions:
        if self.max_context_chars >= self.max_prompt_chars:
            raise ValueError("max_context_chars must be smaller than max_prompt_chars")
        return self

    @property
    def verification_config(self) -> VerificationConfig:
        return VerificationConfig(
            min_words=self.quote_min_words,
            min_chars=self.quote_min_chars,
            casefold=self.casefold_matches,
        )

    def options_fingerprint(self) -> str:
        """Fingerprint generation parameters without run/retrieval limits."""
        return sha256_json(
            {
                "temperature": self.temperature,
                "seed": self.seed,
                "max_predict": self.max_predict,
                "num_ctx": self.num_ctx,
            }
        )


class EvidenceItem(BaseModel):
    """One verified retrieval passage presented to the model as untrusted data."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(pattern=r"^E[1-9][0-9]*$")
    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    chunk_id: str = Field(pattern=r"^chunk_[0-9a-f]{64}$")
    page_no: int = Field(ge=1)
    page_char_start: int = Field(ge=0)
    page_char_end: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    sha256: str = Field(pattern=SHA256_PATTERN)
    text: str = Field(min_length=1)
    retrieval_rank: int = Field(ge=1)
    retrieval_score: float
    retrieval_method: Literal["semantic", "lexical", "full_document"]
    trimmed_chars: int = Field(default=0, ge=0)

    @field_validator("retrieval_score")
    @classmethod
    def _finite_score(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("retrieval score must be finite")
        return value

    @model_validator(mode="after")
    def _validate_invariants(self) -> EvidenceItem:
        if self.page_char_end - self.page_char_start != len(self.text):
            raise ValueError("evidence page span length must equal its text length")
        if self.char_end - self.char_start != len(self.text):
            raise ValueError("evidence document span length must equal its text length")
        if self.sha256 != sha256_text(self.text):
            raise ValueError("evidence hash does not match its text")
        return self


class OmittedEvidence(BaseModel):
    """Explicit record of an evidence passage omitted from the prompt context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str = Field(min_length=1)
    page_no: int = Field(ge=1)
    retrieval_rank: int = Field(ge=1)
    reason: Literal["context_budget", "duplicate_chunk", "overlapping_passage"]
    char_count: int = Field(ge=0)


class EvidenceContext(BaseModel):
    """Deterministically ordered, budget-accounted untrusted evidence context."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    method: Literal["semantic", "lexical", "full_document"]
    top_k: int = Field(ge=1, le=100000)
    query_sha256: str = Field(pattern=SHA256_PATTERN)
    score_kind: Literal["cosine_similarity", "bm25_negated", "not_applicable"]
    budget_chars: int = Field(ge=1)
    used_chars: int = Field(ge=0)
    remaining_chars: int = Field(ge=0)
    total_candidate_chars: int = Field(ge=0)
    items: list[EvidenceItem]
    omitted: list[OmittedEvidence]

    @model_validator(mode="after")
    def _validate_accounting(self) -> EvidenceContext:
        if self.used_chars != sum(len(item.text) for item in self.items):
            raise ValueError("used_chars does not match included evidence")
        if self.used_chars + self.remaining_chars != self.budget_chars:
            raise ValueError("context budget accounting does not balance")
        if self.used_chars > self.budget_chars:
            raise ValueError("included evidence exceeds the context budget")
        seen_chunks: set[str] = set()
        for expected_index, item in enumerate(self.items, start=1):
            if item.evidence_id != f"E{expected_index}":
                raise ValueError("evidence ids must be sequential from E1")
            if item.doc_id != self.doc_id:
                raise ValueError("evidence item escaped the requested document")
            if item.chunk_id in seen_chunks:
                raise ValueError("evidence context contains duplicate chunks")
            if not 1 <= item.retrieval_rank <= self.top_k:
                raise ValueError("evidence rank is outside the requested top-k")
            seen_chunks.add(item.chunk_id)
        for omitted in self.omitted:
            if not 1 <= omitted.retrieval_rank <= self.top_k:
                raise ValueError("omitted evidence rank is outside the requested top-k")
            if omitted.chunk_id in seen_chunks:
                raise ValueError("chunk is both included and omitted")
        return self


class CitationSpan(BaseModel):
    """A verifier-computed authoritative source span for one candidate match."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    page_no: int = Field(ge=1)
    page_char_start: int = Field(ge=0)
    page_char_end: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)

    @model_validator(mode="after")
    def _validate_span(self) -> CitationSpan:
        if self.page_char_end <= self.page_char_start:
            raise ValueError("citation page span must be non-empty")
        if self.char_end - self.char_start != self.page_char_end - self.page_char_start:
            raise ValueError("citation page and document spans must have equal length")
        return self


class VerifiedCitation(BaseModel):
    """One deterministically verified (or rejected) proposed citation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    citation_id: str = Field(pattern=r"^C[1-9][0-9]*$")
    status: CitationStatus
    verified: bool
    review_required: bool = False
    doc_id: str
    chunk_id: str
    page_no: int = Field(ge=0)
    quote: str = Field(min_length=1)
    verified_doc_id: str | None = None
    match_method: str | None = None
    page_char_start: int | None = Field(default=None, ge=0)
    page_char_end: int | None = Field(default=None, ge=0)
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)
    matched_text: str | None = None
    normalized_quote_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)
    detail_code: str = Field(min_length=1)
    found_pages: list[int] = Field(default_factory=list)
    candidate_spans: list[CitationSpan] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_status_consistency(self) -> VerifiedCitation:
        expected_verified = self.status in VERIFIED_CITATION_STATUSES
        if self.verified != expected_verified:
            raise ValueError("verified flag does not match citation status")
        if self.verified:
            if self.page_char_start is None or self.page_char_end is None:
                raise ValueError("verified citations require page offsets")
            if self.char_start is None or self.char_end is None:
                raise ValueError("verified citations require document offsets")
            if self.matched_text is None or self.match_method is None:
                raise ValueError("verified citations require matched text and method")
            if self.verified_doc_id is None:
                raise ValueError("verified citations require verified_doc_id")
            if self.page_char_end <= self.page_char_start:
                raise ValueError("verified citation span must be non-empty")
            if self.char_end - self.char_start != self.page_char_end - self.page_char_start:
                raise ValueError("verified citation span lengths must match")
        else:
            if any(
                value is not None
                for value in (
                    self.page_char_start,
                    self.page_char_end,
                    self.char_start,
                    self.char_end,
                    self.matched_text,
                    self.match_method,
                )
            ):
                raise ValueError("unverified citations must not carry computed spans")
        if self.review_required and self.status is not CitationStatus.NORMALIZED_MATCH:
            raise ValueError("review_required applies only to normalized matches")
        return self


class VerifiedClaim(BaseModel):
    """One draft claim with all its citation verification outcomes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: str = Field(pattern=r"^claim_[1-9][0-9]*$")
    text: str = Field(min_length=1)
    supported_by_verified_citations: bool
    citations: list[VerifiedCitation] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_support(self) -> VerifiedClaim:
        expected = all(citation.verified for citation in self.citations)
        if self.supported_by_verified_citations != expected:
            raise ValueError("supported flag must require all claim citations to verify")
        ids = [citation.citation_id for citation in self.citations]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate citation ids within a claim")
        return self


class GenerationOptions(BaseModel):
    """Explicit model generation options recorded with every run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    temperature: float = Field(ge=0, le=2)
    seed: int = Field(ge=0, le=2**31 - 1)
    max_predict: int = Field(ge=1, le=4096)
    num_ctx: int = Field(ge=512, le=131072)
    stream: Literal[False] = False
    think: Literal[False] = False


class GenerationModelIdentity(BaseModel):
    """Observed local generation model identity and server metadata."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str = Field(min_length=1)
    model_digest: str = Field(pattern=SHA256_PATTERN)
    model_digest_kind: Literal["local_artifact_manifest", "local_model_descriptor"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    descriptor_sha256: str | None = Field(
        default=None, pattern=SHA256_PATTERN, exclude_if=lambda value: value is None
    )
    context_length: int | None = Field(default=None, gt=0)
    capabilities: list[str] = Field(default_factory=list)
    server_version: str = Field(min_length=1)


class GenerationAttempt(BaseModel):
    """One bounded generation attempt outcome (no prompt/content logged)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    attempt: int = Field(ge=1, le=4)
    outcome: Literal[
        "success",
        "timeout",
        "unavailable",
        "provider_error",
        "redirect_blocked",
        "invalid_response",
        "incomplete",
        "context_limit",
        "json_invalid",
        "schema_invalid",
    ]
    error_code: str | None = None
    duration_seconds: float = Field(ge=0)
    eval_count: int | None = Field(default=None, ge=0)
    prompt_eval_count: int | None = Field(default=None, ge=0)
    done_reason: str | None = None

    @field_validator("duration_seconds")
    @classmethod
    def _finite_duration(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("duration must be finite")
        return value


class GenerationMetadata(BaseModel):
    """Recorded generation provenance, options, retries, parsing failures and timing."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["not_called", "succeeded", "failed"]
    model: str | None = None
    model_digest: str | None = Field(default=None, pattern=SHA256_PATTERN)
    server_version: str | None = None
    model_digest_kind: Literal["local_artifact_manifest", "local_model_descriptor"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    descriptor_sha256: str | None = Field(
        default=None, pattern=SHA256_PATTERN, exclude_if=lambda value: value is None
    )
    context_length: int | None = Field(default=None, gt=0)
    capabilities: list[str] = Field(default_factory=list)
    options: GenerationOptions
    prompt_version: str = Field(min_length=1)
    prompt_sha256: str = Field(pattern=SHA256_PATTERN)
    schema_sha256: str = Field(pattern=SHA256_PATTERN)
    attempts: list[GenerationAttempt] = Field(default_factory=list)
    parsing_failures: int = Field(default=0, ge=0)
    generation_seconds: float = Field(default=0.0, ge=0)
    eval_count: int | None = Field(default=None, ge=0)
    prompt_eval_count: int | None = Field(default=None, ge=0)
    done_reason: str | None = None
    failure_stage: Literal["identity", "generation", "parse", "schema"] | None = None
    failure_code: str | None = None

    @field_validator("generation_seconds")
    @classmethod
    def _finite_seconds(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("generation duration must be finite")
        return value

    @model_validator(mode="after")
    def _validate_attempts(self) -> GenerationMetadata:
        for expected_attempt, attempt in enumerate(self.attempts, start=1):
            if attempt.attempt != expected_attempt:
                raise ValueError("generation attempts must be numbered sequentially from 1")
        if self.status == "failed" and self.failure_code is None:
            raise ValueError("failed generation metadata requires a failure_code")
        if self.status == "succeeded" and self.failure_code is not None:
            raise ValueError("succeeded generation metadata must not carry a failure_code")
        return self


class EvidenceSummary(BaseModel):
    """Content-minimised evidence item metadata included in the analysis result."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(pattern=r"^E[1-9][0-9]*$")
    chunk_id: str = Field(min_length=1)
    page_no: int = Field(ge=1)
    page_char_start: int = Field(ge=0)
    page_char_end: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    sha256: str = Field(pattern=SHA256_PATTERN)
    text_chars: int = Field(ge=1)
    retrieval_rank: int = Field(ge=1)
    retrieval_score: float
    retrieval_method: Literal["semantic", "lexical", "full_document"]
    trimmed_chars: int = Field(default=0, ge=0)

    @field_validator("retrieval_score")
    @classmethod
    def _finite_score(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("retrieval score must be finite")
        return value


class RetrievalMetadata(BaseModel):
    """Recorded retrieval/context metadata for one analysis call."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    method: Literal["semantic", "lexical", "full_document"]
    top_k: int = Field(ge=1, le=100000)
    query_sha256: str = Field(pattern=SHA256_PATTERN)
    score_kind: Literal["cosine_similarity", "bm25_negated", "not_applicable"]
    returned_hits: int = Field(ge=0)
    evidence_included: int = Field(ge=0)
    evidence_omitted: int = Field(ge=0)
    budget_chars: int = Field(ge=1)
    used_chars: int = Field(ge=0)
    remaining_chars: int = Field(ge=0)
    evidence: list[EvidenceSummary] = Field(default_factory=list)
    omitted: list[OmittedEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_counts(self) -> RetrievalMetadata:
        if len(self.evidence) != self.evidence_included:
            raise ValueError("evidence_included does not match evidence list")
        if len(self.omitted) != self.evidence_omitted:
            raise ValueError("evidence_omitted does not match omitted list")
        if self.evidence_included + self.evidence_omitted > self.returned_hits:
            raise ValueError("context accounting exceeds returned retrieval hits")
        return self


class VerificationSummary(BaseModel):
    """Counts of deterministic citation verification outcomes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    total_citations: int = Field(ge=0)
    verified_citations: int = Field(ge=0)
    review_required: int = Field(ge=0)
    status_counts: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_summary(self) -> VerificationSummary:
        if self.verified_citations > self.total_citations:
            raise ValueError("verified citations exceed total citations")
        if sum(self.status_counts.values()) != self.total_citations:
            raise ValueError("status counts must sum to total citations")
        verified = self.status_counts.get(CitationStatus.EXACT_MATCH.value, 0) + (
            self.status_counts.get(CitationStatus.NORMALIZED_MATCH.value, 0)
        )
        if verified != self.verified_citations:
            raise ValueError("verified citation count does not match status counts")
        return self


class TimingMetadata(BaseModel):
    """Phase timings in seconds; single-run observations, not benchmarks."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    retrieval_seconds: float = Field(ge=0)
    generation_seconds: float = Field(ge=0)
    verification_seconds: float = Field(ge=0)
    total_seconds: float = Field(ge=0)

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


class AnalysisResult(BaseModel):
    """Final machine-readable R3 analysis result with strict status invariants."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["lexground.analysis.v1"] = ANALYSIS_SCHEMA_VERSION
    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    question_sha256: str = Field(pattern=SHA256_PATTERN)
    status: AnalysisStatus
    abstained: bool
    abstention_reason: AbstentionReason | None = None
    answer: str | None = None
    claims: list[VerifiedClaim] = Field(default_factory=list)
    verified_citations: list[VerifiedCitation] = Field(default_factory=list)
    verification_results: list[VerifiedCitation] = Field(default_factory=list)
    rejected_claims: list[VerifiedClaim] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    generation: GenerationMetadata
    retrieval: RetrievalMetadata
    verification: VerificationSummary
    timing: TimingMetadata
    analyzed_at: datetime

    @model_validator(mode="after")
    def _validate_status_contract(self) -> AnalysisResult:
        verified_results = [item for item in self.verification_results if item.verified]
        if self.verification.verified_citations != len(verified_results):
            raise ValueError("verification summary does not match verification results")
        if self.status is AnalysisStatus.ANSWERED:
            if self.abstained or self.abstention_reason is not None:
                raise ValueError("answered results must not be abstentions")
            if not self.answer or not self.claims:
                raise ValueError("answered results require an answer and claims")
            if (
                self.rejected_claims
                or self.error_code is not None
                or self.error_message is not None
            ):
                raise ValueError("answered results must not carry errors or rejected claims")
            if not all(claim.supported_by_verified_citations for claim in self.claims):
                raise ValueError("answered claims must be supported by verified citations")
            if len(verified_results) != len(self.verification_results):
                raise ValueError("answered results must not contain unverified citations")
            claim_citations = [citation for claim in self.claims for citation in claim.citations]
            if (
                claim_citations != self.verified_citations
                or claim_citations != self.verification_results
            ):
                raise ValueError("verified citations must exactly match all claim citations")
            if any(
                c.doc_id != self.doc_id or c.verified_doc_id != self.doc_id for c in claim_citations
            ):
                raise ValueError("accepted citations must match the result document")
            if self.answer != "\n".join(claim.text for claim in self.claims):
                raise ValueError("answer must be assembled from the accepted claims")
            if [c.citation_id for c in self.verified_citations] != [
                f"C{index}" for index in range(1, len(self.verified_citations) + 1)
            ]:
                raise ValueError("citation ids must be sequential from C1")
        elif self.status is AnalysisStatus.ABSTAINED:
            if not self.abstained or self.abstention_reason is None:
                raise ValueError("abstained results require abstained=true and a reason")
            if not self.answer:
                raise ValueError("abstained results require a missing-evidence explanation")
            if self.claims or self.verified_citations or self.verification_results:
                raise ValueError("abstained results must not include claims or citations")
            if (
                self.rejected_claims
                or self.error_code is not None
                or self.error_message is not None
            ):
                raise ValueError("abstained results must not carry technical errors")
        elif self.status is AnalysisStatus.GENERATION_FAILED:
            if self.abstained or self.abstention_reason is not None or self.answer is not None:
                raise ValueError("generation failures must not contain answers or abstention")
            if self.claims or self.verified_citations or self.verification_results:
                raise ValueError("generation failures must not carry claims or citations")
            if self.rejected_claims or not self.error_code or not self.error_message:
                raise ValueError("generation failures require a structured error")
        else:  # VERIFICATION_FAILED
            if self.abstained or self.abstention_reason is not None or self.answer is not None:
                raise ValueError("verification failures must not contain answers or abstention")
            if self.claims or self.verified_citations:
                raise ValueError(
                    "verification failures must not carry accepted claims or citations"
                )
            if not self.verification_results or not self.rejected_claims:
                raise ValueError("verification failures require rejected citations and claims")
            if self.error_code is not None or self.error_message is not None:
                raise ValueError("verification failures use citation diagnostics, not error fields")
        for index, claim in enumerate(self.claims + self.rejected_claims, start=1):
            if claim.claim_id != f"claim_{index}":
                raise ValueError("claim ids must be sequential from claim_1")
        return self


def verification_summary_from_results(
    results: list[VerifiedCitation],
) -> VerificationSummary:
    """Build deterministic counts from the verifier output."""
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status.value] = counts.get(result.status.value, 0) + 1
    return VerificationSummary(
        total_citations=len(results),
        verified_citations=sum(1 for result in results if result.verified),
        review_required=sum(1 for result in results if result.review_required),
        status_counts=dict(sorted(counts.items())),
    )
