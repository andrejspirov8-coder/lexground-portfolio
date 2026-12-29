"""Deterministic abstention contract helpers (pure functions, no model calls).

Abstention is a first-class outcome distinct from technical failure. The strict
draft schema already forbids claims and citations when ``abstained`` is true;
these helpers enforce bounded pre-generation abstention decisions and validate
the explanation surface without adding unsupported content.
"""

from __future__ import annotations

from lexground.analyze.models import (
    AbstentionReason,
    AnalysisError,
    EvidenceContext,
    FindingDraft,
)
from lexground.models import ErrorCode

DEFAULT_EXPLANATIONS: dict[AbstentionReason, str] = {
    AbstentionReason.NO_EVIDENCE: (
        "No evidence was retrieved from the requested document to answer the question."
    ),
    AbstentionReason.INSUFFICIENT_EVIDENCE: (
        "The retrieved evidence is insufficient to answer the question."
    ),
    AbstentionReason.CONTRADICTORY_EVIDENCE: (
        "The document contains contradictory evidence, so no single answer is supported."
    ),
    AbstentionReason.OUTSIDE_DOCUMENT_SCOPE: (
        "The question asks for information outside the requested document scope."
    ),
    AbstentionReason.CITATION_VERIFICATION_FAILED: (
        "Citation verification did not support an answer to the question."
    ),
}


def deterministic_abstention_reason(context: EvidenceContext) -> AbstentionReason | None:
    """Return a mandatory pre-generation abstention reason, if any.

    Retrieval returned no hits -> ``no_evidence``. Retrieval returned hits but
    the context budget excluded every passage -> ``insufficient_evidence``.
    """
    if context.total_candidate_chars == 0 and not context.items and not context.omitted:
        return AbstentionReason.NO_EVIDENCE
    if not context.items:
        if any(item.reason == "context_budget" for item in context.omitted):
            return AbstentionReason.INSUFFICIENT_EVIDENCE
        return AbstentionReason.NO_EVIDENCE
    return None


def validate_abstention_draft(draft: FindingDraft) -> str:
    """Validate the structural abstention surface and return a clear explanation.

    The strict model already excludes claims/citations when abstained. This
    check rejects an empty or trivial explanation and any citation-like token
    that could masquerade as a verified quotation reference.
    """
    if not draft.abstained or draft.abstention_reason is None:
        raise AnalysisError(
            ErrorCode.ANALYSIS_FAILED,
            "Abstention draft is missing its reason.",
        )
    if draft.claims:
        raise AnalysisError(
            ErrorCode.ANALYSIS_FAILED,
            "Abstention draft must not include claims or citations.",
        )
    explanation = draft.answer.strip()
    if len(explanation.split()) < 3:
        raise AnalysisError(
            ErrorCode.ANALYSIS_FAILED,
            "Abstention explanation is too brief to state what is missing.",
        )
    if "[" in explanation and "]" in explanation and "C" in explanation:
        # A conservative structural guard against inline citation markers in
        # an abstention explanation. The explanation remains plain text.
        lowered = explanation.lower()
        if "[c" in lowered:
            raise AnalysisError(
                ErrorCode.ANALYSIS_FAILED,
                "Abstention explanation must not contain citation markers.",
            )
    return abstention_reason_explanation(draft.abstention_reason)


def abstention_reason_explanation(reason: AbstentionReason) -> str:
    """Return the deterministic default explanation for a pre-generation abstention."""
    return DEFAULT_EXPLANATIONS[reason]


__all__ = [
    "DEFAULT_EXPLANATIONS",
    "abstention_reason_explanation",
    "deterministic_abstention_reason",
    "validate_abstention_draft",
]
