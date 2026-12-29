"""Deterministic analysis orchestration: bounded generation, verification, abstention.

This module contains pure orchestration helpers used by the service and the
offline analysis evaluator. It never retries citation verification or policy
failures; only transient provider failures and malformed structured output are
retried up to the configured bound.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from lexground.analyze.context import retrieval_metadata
from lexground.analyze.models import (
    AbstentionReason,
    AnalysisError,
    AnalysisOptions,
    AnalysisResult,
    AnalysisStatus,
    EvidenceContext,
    FindingDraft,
    GenerationAttempt,
    GenerationMetadata,
    GenerationModelIdentity,
    GenerationOptions,
    RetrievalMetadata,
    TimingMetadata,
    VerificationSummary,
    verification_summary_from_results,
)
from lexground.analyze.prompt import PromptPayload
from lexground.analyze.provider import DraftValidationError, FindingModel, parse_finding_draft
from lexground.models import ErrorCode, IngestedDocument
from lexground.retrieval_models import Chunk
from lexground.verify.abstain import abstention_reason_explanation, validate_abstention_draft
from lexground.verify.citations import verify_claims

PerfCounter = Callable[[], float]
MetadataStatus = Literal["not_called", "succeeded", "failed"]
FailureStage = Literal["identity", "generation", "parse", "schema"]
AttemptOutcome = Literal[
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

_RETRYABLE_PROVIDER_ERRORS = frozenset(
    {
        ErrorCode.GENERATION_TIMEOUT,
        ErrorCode.GENERATION_UNAVAILABLE,
        ErrorCode.GENERATION_PROVIDER_ERROR,
    }
)


@dataclass(frozen=True)
class IdentityResolution:
    """Outcome of resolving/validating the configured generation model identity."""

    identity: GenerationModelIdentity | None
    failure_code: ErrorCode | None = None
    failure_message: str | None = None


@dataclass(frozen=True)
class GenerationOutcome:
    """Result of bounded generation + strict parsing, with full metadata."""

    draft: FindingDraft | None
    metadata: GenerationMetadata
    failure_code: ErrorCode | None = None
    failure_message: str | None = None


def _generation_options(options: AnalysisOptions) -> GenerationOptions:
    return GenerationOptions(
        temperature=options.temperature,
        seed=options.seed,
        max_predict=options.max_predict,
        num_ctx=options.num_ctx,
    )


def _metadata(
    *,
    status: MetadataStatus,
    identity: GenerationModelIdentity | None,
    prompt: PromptPayload,
    options: AnalysisOptions,
    attempts: list[GenerationAttempt] | None = None,
    parsing_failures: int = 0,
    generation_seconds: float = 0.0,
    eval_count: int | None = None,
    prompt_eval_count: int | None = None,
    done_reason: str | None = None,
    failure_stage: FailureStage | None = None,
    failure_code: str | None = None,
) -> GenerationMetadata:
    return GenerationMetadata(
        status=status,
        model=identity.model if identity is not None else None,
        model_digest=identity.model_digest if identity is not None else None,
        model_digest_kind=identity.model_digest_kind if identity is not None else None,
        descriptor_sha256=identity.descriptor_sha256 if identity is not None else None,
        server_version=identity.server_version if identity is not None else None,
        context_length=identity.context_length if identity is not None else None,
        capabilities=list(identity.capabilities) if identity is not None else [],
        options=_generation_options(options),
        prompt_version=prompt.version,
        prompt_sha256=prompt.sha256,
        schema_sha256=prompt.schema_sha256,
        attempts=attempts or [],
        parsing_failures=parsing_failures,
        generation_seconds=generation_seconds,
        eval_count=eval_count,
        prompt_eval_count=prompt_eval_count,
        done_reason=done_reason,
        failure_stage=failure_stage,
        failure_code=failure_code,
    )


def resolve_generation_identity(
    model: FindingModel,
    *,
    configured_model: str,
    options: AnalysisOptions,
    prompt: PromptPayload,
) -> IdentityResolution:
    """Resolve identity, verify configured tag and check the context bound."""
    try:
        identity = model.identity()
    except AnalysisError as exc:
        return IdentityResolution(identity=None, failure_code=exc.code, failure_message=exc.message)
    except Exception:
        return IdentityResolution(
            identity=None,
            failure_code=ErrorCode.GENERATION_FAILED,
            failure_message="Generation provider identity could not be resolved.",
        )
    if identity.model != configured_model:
        return IdentityResolution(
            identity=identity,
            failure_code=ErrorCode.GENERATION_INVALID_RESPONSE,
            failure_message="Generation provider identity does not match the configured model.",
        )
    if identity.context_length is not None and options.num_ctx > identity.context_length:
        return IdentityResolution(
            identity=identity,
            failure_code=ErrorCode.GENERATION_CONTEXT_LIMIT,
            failure_message="Requested context window exceeds the model context limit.",
        )
    return IdentityResolution(identity=identity)


def identity_failure_metadata(
    resolution: IdentityResolution,
    *,
    prompt: PromptPayload,
    options: AnalysisOptions,
) -> GenerationMetadata:
    """Build metadata for an identity/configuration failure with no generation call."""
    return _metadata(
        status="failed",
        identity=resolution.identity,
        prompt=prompt,
        options=options,
        failure_stage="identity",
        failure_code=(resolution.failure_code or ErrorCode.GENERATION_FAILED).value,
    )


def not_called_metadata(
    identity: GenerationModelIdentity | None,
    *,
    prompt: PromptPayload,
    options: AnalysisOptions,
    configured_model: str | None = None,
) -> GenerationMetadata:
    """Build metadata for deterministic pre-generation abstention."""
    metadata = _metadata(
        status="not_called",
        identity=identity,
        prompt=prompt,
        options=options,
    )
    if identity is None and configured_model is not None:
        return metadata.model_copy(update={"model": configured_model})
    return metadata


def generate_draft(
    model: FindingModel,
    *,
    identity: GenerationModelIdentity,
    prompt: PromptPayload,
    options: AnalysisOptions,
    perf_counter: PerfCounter = time.perf_counter,
) -> GenerationOutcome:
    """Call the model with bounded retries and strict schema parsing."""
    attempts: list[GenerationAttempt] = []
    parsing_failures = 0
    total_seconds = 0.0
    total_attempts = 1 + options.max_retries
    last_eval_count: int | None = None
    last_prompt_eval_count: int | None = None
    last_done_reason: str | None = None
    generation_options = _generation_options(options)

    def _outcome_failure(
        code: ErrorCode,
        message: str,
        stage: FailureStage,
        *,
        attempt_seconds: float = 0.0,
    ) -> GenerationOutcome:
        metadata = _metadata(
            status="failed",
            identity=identity,
            prompt=prompt,
            options=options,
            attempts=attempts,
            parsing_failures=parsing_failures,
            generation_seconds=total_seconds + attempt_seconds,
            eval_count=last_eval_count,
            prompt_eval_count=last_prompt_eval_count,
            done_reason=last_done_reason,
            failure_stage=stage,
            failure_code=code.value,
        )
        return GenerationOutcome(
            draft=None,
            metadata=metadata,
            failure_code=code,
            failure_message=message,
        )

    for attempt_number in range(1, total_attempts + 1):
        attempt_start = perf_counter()
        try:
            completion = model.generate(
                system=prompt.system,
                user=prompt.user,
                schema=prompt.schema,
                options=generation_options,
                timeout_seconds=options.timeout_seconds,
            )
        except AnalysisError as exc:
            duration = max(0.0, perf_counter() - attempt_start)
            total_seconds += duration
            attempts.append(
                GenerationAttempt(
                    attempt=attempt_number,
                    outcome=_provider_outcome(exc.code),
                    error_code=exc.code.value,
                    duration_seconds=duration,
                )
            )
            retryable = exc.code in _RETRYABLE_PROVIDER_ERRORS
            if retryable and attempt_number < total_attempts:
                continue
            return _outcome_failure(exc.code, exc.message, "generation")
        except Exception:
            duration = max(0.0, perf_counter() - attempt_start)
            total_seconds += duration
            attempts.append(
                GenerationAttempt(
                    attempt=attempt_number,
                    outcome="provider_error",
                    error_code=ErrorCode.GENERATION_FAILED.value,
                    duration_seconds=duration,
                )
            )
            return _outcome_failure(
                ErrorCode.GENERATION_FAILED,
                "Generation provider failed unexpectedly.",
                "generation",
            )
        duration = max(0.0, perf_counter() - attempt_start)
        total_seconds += duration
        last_eval_count = completion.eval_count
        last_prompt_eval_count = completion.prompt_eval_count
        last_done_reason = completion.done_reason

        if completion.model != identity.model:
            attempts.append(
                GenerationAttempt(
                    attempt=attempt_number,
                    outcome="invalid_response",
                    error_code=ErrorCode.GENERATION_INVALID_RESPONSE.value,
                    duration_seconds=duration,
                    eval_count=completion.eval_count,
                    prompt_eval_count=completion.prompt_eval_count,
                    done_reason=completion.done_reason,
                )
            )
            return _outcome_failure(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned a different model identity.",
                "generation",
            )
        if completion.done is not True:
            attempts.append(
                GenerationAttempt(
                    attempt=attempt_number,
                    outcome="incomplete",
                    error_code=ErrorCode.GENERATION_INCOMPLETE.value,
                    duration_seconds=duration,
                    eval_count=completion.eval_count,
                    prompt_eval_count=completion.prompt_eval_count,
                    done_reason=completion.done_reason,
                )
            )
            return _outcome_failure(
                ErrorCode.GENERATION_INCOMPLETE,
                "Generation provider returned an incomplete response.",
                "generation",
            )
        if completion.done_reason == "length":
            attempts.append(
                GenerationAttempt(
                    attempt=attempt_number,
                    outcome="incomplete",
                    error_code=ErrorCode.GENERATION_INCOMPLETE.value,
                    duration_seconds=duration,
                    eval_count=completion.eval_count,
                    prompt_eval_count=completion.prompt_eval_count,
                    done_reason=completion.done_reason,
                )
            )
            return _outcome_failure(
                ErrorCode.GENERATION_INCOMPLETE,
                "Generation stopped at the configured output length limit.",
                "generation",
            )
        if (
            completion.prompt_eval_count is not None
            and completion.prompt_eval_count >= options.num_ctx
        ):
            attempts.append(
                GenerationAttempt(
                    attempt=attempt_number,
                    outcome="context_limit",
                    error_code=ErrorCode.GENERATION_CONTEXT_LIMIT.value,
                    duration_seconds=duration,
                    eval_count=completion.eval_count,
                    prompt_eval_count=completion.prompt_eval_count,
                    done_reason=completion.done_reason,
                )
            )
            return _outcome_failure(
                ErrorCode.GENERATION_CONTEXT_LIMIT,
                "Prompt filled the model context window; silent truncation cannot be ruled out.",
                "generation",
            )
        try:
            draft = parse_finding_draft(completion.content)
        except DraftValidationError as exc:
            parsing_failures += 1
            outcome_name: AttemptOutcome = (
                "json_invalid" if exc.kind == "json_invalid" else "schema_invalid"
            )
            attempts.append(
                GenerationAttempt(
                    attempt=attempt_number,
                    outcome=outcome_name,
                    error_code=ErrorCode.GENERATION_INVALID_RESPONSE.value,
                    duration_seconds=duration,
                    eval_count=completion.eval_count,
                    prompt_eval_count=completion.prompt_eval_count,
                    done_reason=completion.done_reason,
                )
            )
            if attempt_number < total_attempts:
                continue
            terminal_stage: FailureStage = "parse" if exc.kind == "json_invalid" else "schema"
            return _outcome_failure(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                (
                    "Model response was not valid JSON."
                    if exc.kind == "json_invalid"
                    else "Model response did not match the required structured-output schema."
                ),
                terminal_stage,
            )
        attempts.append(
            GenerationAttempt(
                attempt=attempt_number,
                outcome="success",
                duration_seconds=duration,
                eval_count=completion.eval_count,
                prompt_eval_count=completion.prompt_eval_count,
                done_reason=completion.done_reason,
            )
        )
        metadata = _metadata(
            status="succeeded",
            identity=identity,
            prompt=prompt,
            options=options,
            attempts=attempts,
            parsing_failures=parsing_failures,
            generation_seconds=total_seconds,
            eval_count=completion.eval_count,
            prompt_eval_count=completion.prompt_eval_count,
            done_reason=completion.done_reason,
        )
        return GenerationOutcome(draft=draft, metadata=metadata)

    return _outcome_failure(
        ErrorCode.GENERATION_FAILED,
        "Generation failed after bounded retries.",
        "generation",
    )


def _provider_outcome(code: ErrorCode) -> AttemptOutcome:
    if code is ErrorCode.GENERATION_TIMEOUT:
        return "timeout"
    if code is ErrorCode.GENERATION_UNAVAILABLE:
        return "unavailable"
    if code is ErrorCode.GENERATION_REDIRECT_BLOCKED:
        return "redirect_blocked"
    if code is ErrorCode.GENERATION_INVALID_RESPONSE:
        return "invalid_response"
    if code is ErrorCode.GENERATION_INCOMPLETE:
        return "incomplete"
    if code is ErrorCode.GENERATION_CONTEXT_LIMIT:
        return "context_limit"
    return "provider_error"


def timing_metadata(
    *,
    started_perf: float,
    retrieval_seconds: float,
    generation_seconds: float,
    verification_started_perf: float | None = None,
    verification_ended_perf: float | None = None,
    perf_counter: PerfCounter = time.perf_counter,
) -> TimingMetadata:
    """Compute measured phase timings with end-to-end wall time."""
    now_perf = perf_counter()
    if verification_started_perf is not None and verification_ended_perf is not None:
        verification_seconds = max(0.0, verification_ended_perf - verification_started_perf)
    else:
        verification_seconds = 0.0
    total_seconds = max(0.0, now_perf - started_perf)
    return TimingMetadata(
        retrieval_seconds=max(0.0, retrieval_seconds),
        generation_seconds=max(0.0, generation_seconds),
        verification_seconds=verification_seconds,
        total_seconds=total_seconds,
    )


def build_generation_failed_result(
    *,
    doc_id: str,
    question_sha256: str,
    retrieval: RetrievalMetadata,
    metadata: GenerationMetadata,
    error_code: ErrorCode,
    error_message: str,
    timing: TimingMetadata,
    analyzed_at: datetime,
) -> AnalysisResult:
    """Build a technical generation_failed result (distinct from abstention)."""
    return AnalysisResult(
        doc_id=doc_id,
        question_sha256=question_sha256,
        status=AnalysisStatus.GENERATION_FAILED,
        abstained=False,
        answer=None,
        error_code=error_code.value,
        error_message=error_message,
        generation=metadata,
        retrieval=retrieval,
        verification=VerificationSummary(
            total_citations=0,
            verified_citations=0,
            review_required=0,
            status_counts={},
        ),
        timing=timing,
        analyzed_at=analyzed_at,
    )


def build_pre_generation_abstention(
    *,
    doc_id: str,
    question_sha256: str,
    reason: AbstentionReason,
    context: EvidenceContext,
    returned_hits: int,
    metadata: GenerationMetadata,
    timing: TimingMetadata,
    analyzed_at: datetime,
) -> AnalysisResult:
    """Build a deterministic abstention with no model call and no citations."""
    return AnalysisResult(
        doc_id=doc_id,
        question_sha256=question_sha256,
        status=AnalysisStatus.ABSTAINED,
        abstained=True,
        abstention_reason=reason,
        answer=abstention_reason_explanation(reason),
        generation=metadata,
        retrieval=retrieval_metadata(context, returned_hits=returned_hits),
        verification=VerificationSummary(
            total_citations=0,
            verified_citations=0,
            review_required=0,
            status_counts={},
        ),
        timing=timing,
        analyzed_at=analyzed_at,
    )


def finalize_draft_result(
    *,
    document: IngestedDocument,
    chunks: list[Chunk],
    context: EvidenceContext,
    returned_hits: int,
    question_sha256: str,
    options: AnalysisOptions,
    outcome: GenerationOutcome,
    retrieval_seconds: float,
    started_perf: float,
    analyzed_at: datetime,
    perf_counter: PerfCounter = time.perf_counter,
) -> AnalysisResult:
    """Apply abstention/verification deterministically to a parsed draft.

    Any invalid citation or unsupported claim rejects the entire answer
    (fail-closed verification_failed); invalid citations are never silently
    dropped while keeping claims. Abstention drafts never carry claims or
    citations. Verification failures are never retried.
    """
    retrieval_meta = retrieval_metadata(context, returned_hits=returned_hits)
    if outcome.draft is None:
        timing = timing_metadata(
            started_perf=started_perf,
            retrieval_seconds=retrieval_seconds,
            generation_seconds=outcome.metadata.generation_seconds,
            perf_counter=perf_counter,
        )
        return build_generation_failed_result(
            doc_id=document.doc_id,
            question_sha256=question_sha256,
            retrieval=retrieval_meta,
            metadata=outcome.metadata,
            error_code=outcome.failure_code or ErrorCode.GENERATION_FAILED,
            error_message=outcome.failure_message or "Generation failed.",
            timing=timing,
            analyzed_at=analyzed_at,
        )
    draft = outcome.draft
    if draft.abstained:
        explanation = validate_abstention_draft(draft)
        timing = timing_metadata(
            started_perf=started_perf,
            retrieval_seconds=retrieval_seconds,
            generation_seconds=outcome.metadata.generation_seconds,
            perf_counter=perf_counter,
        )
        return AnalysisResult(
            doc_id=document.doc_id,
            question_sha256=question_sha256,
            status=AnalysisStatus.ABSTAINED,
            abstained=True,
            abstention_reason=draft.abstention_reason,
            answer=explanation,
            generation=outcome.metadata,
            retrieval=retrieval_meta,
            verification=VerificationSummary(
                total_citations=0,
                verified_citations=0,
                review_required=0,
                status_counts={},
            ),
            timing=timing,
            analyzed_at=analyzed_at,
        )

    verification_start = perf_counter()
    verified_claims = verify_claims(
        draft.claims,
        document=document,
        document_chunks=chunks,
        context=context,
        config=options.verification_config,
    )
    verification_end = perf_counter()
    verification_results = [citation for claim in verified_claims for citation in claim.citations]
    verification_summary = verification_summary_from_results(verification_results)
    timing = timing_metadata(
        started_perf=started_perf,
        retrieval_seconds=retrieval_seconds,
        generation_seconds=outcome.metadata.generation_seconds,
        verification_started_perf=verification_start,
        verification_ended_perf=verification_end,
        perf_counter=perf_counter,
    )
    if all(claim.supported_by_verified_citations for claim in verified_claims):
        return AnalysisResult(
            doc_id=document.doc_id,
            question_sha256=question_sha256,
            status=AnalysisStatus.ANSWERED,
            abstained=False,
            answer="\n".join(claim.text for claim in verified_claims),
            claims=verified_claims,
            verified_citations=verification_results,
            verification_results=verification_results,
            generation=outcome.metadata,
            retrieval=retrieval_meta,
            verification=verification_summary,
            timing=timing,
            analyzed_at=analyzed_at,
        )
    return AnalysisResult(
        doc_id=document.doc_id,
        question_sha256=question_sha256,
        status=AnalysisStatus.VERIFICATION_FAILED,
        abstained=False,
        answer=None,
        claims=[],
        verified_citations=[],
        verification_results=verification_results,
        rejected_claims=verified_claims,
        generation=outcome.metadata,
        retrieval=retrieval_meta,
        verification=verification_summary,
        timing=timing,
        analyzed_at=analyzed_at,
    )


__all__ = [
    "GenerationOutcome",
    "IdentityResolution",
    "build_generation_failed_result",
    "build_pre_generation_abstention",
    "finalize_draft_result",
    "generate_draft",
    "identity_failure_metadata",
    "not_called_metadata",
    "resolve_generation_identity",
    "timing_metadata",
]
