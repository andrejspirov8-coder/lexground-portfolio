"""Evidence-context assembly: only verified R2 retrieval hits, bounded and explicit.

Context passages are untrusted data. Every hit is re-resolved against
authoritative SQLite/deterministic chunks and source page text before it can be
included. Ordering follows retrieval rank deterministically; exact duplicates
and already-covered overlapping text are removed (trimmed character counts are
recorded on each item, and fully covered chunks are recorded as omitted).
Budget exclusion is recorded and never silent.
"""

from __future__ import annotations

from collections.abc import Sequence

from lexground.analyze.models import (
    AnalysisError,
    EvidenceContext,
    EvidenceItem,
    EvidenceSummary,
    OmittedEvidence,
    RetrievalMetadata,
)
from lexground.models import ErrorCode, IngestedDocument
from lexground.retrieval_models import (
    Chunk,
    RetrievalHit,
    RetrievalResponse,
    sha256_text,
)


def _validated_hit_records(
    document: IngestedDocument,
    chunks: Sequence[Chunk],
    response: RetrievalResponse,
) -> list[tuple[RetrievalHit, Chunk]]:
    """Revalidate every retrieval hit against deterministic chunk provenance."""
    if response.doc_id != document.doc_id:
        raise AnalysisError(
            ErrorCode.ANALYSIS_FAILED,
            "Retrieval response scope does not match the requested document.",
        )
    chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
    records: list[tuple[RetrievalHit, Chunk]] = []
    for hit in response.hits:
        chunk = chunk_by_id.get(hit.chunk_id)
        if chunk is None:
            raise AnalysisError(
                ErrorCode.ANALYSIS_FAILED,
                "Retrieval result provenance validation failed.",
            )
        if (
            hit.doc_id != document.doc_id
            or hit.doc_id != chunk.doc_id
            or hit.page_no != chunk.page_no
            or hit.page_char_start != chunk.page_char_start
            or hit.page_char_end != chunk.page_char_end
            or hit.char_start != chunk.char_start
            or hit.char_end != chunk.char_end
            or hit.sha256 != chunk.sha256
            or hit.text != chunk.text
        ):
            raise AnalysisError(
                ErrorCode.ANALYSIS_FAILED,
                "Retrieval result provenance validation failed.",
            )
        if not 1 <= hit.page_no <= document.page_count:
            raise AnalysisError(
                ErrorCode.ANALYSIS_FAILED,
                "Retrieval result provenance validation failed.",
            )
        page = document.pages[hit.page_no - 1]
        page_slice = page.text[hit.page_char_start : hit.page_char_end]
        if (
            page_slice != hit.text
            or document.text[hit.char_start : hit.char_end] != hit.text
            or hit.char_start != page.char_start + hit.page_char_start
            or hit.char_end != page.char_start + hit.page_char_end
            or sha256_text(hit.text) != hit.sha256
        ):
            raise AnalysisError(
                ErrorCode.ANALYSIS_FAILED,
                "Retrieval result provenance validation failed.",
            )
        records.append((hit, chunk))
    return records


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Merge half-open page-relative intervals deterministically."""
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged: list[tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def _uncovered_segments(
    start: int,
    end: int,
    covered: list[tuple[int, int]],
) -> list[tuple[int, int]]:
    """Return contiguous sub-spans of ``[start, end)`` not covered by intervals."""
    segments: list[tuple[int, int]] = []
    cursor = start
    for covered_start, covered_end in covered:
        if covered_end <= cursor:
            continue
        if covered_start >= end:
            break
        if covered_start > cursor:
            segments.append((cursor, min(covered_start, end)))
        cursor = max(cursor, covered_end)
        if cursor >= end:
            break
    if cursor < end:
        segments.append((cursor, end))
    return [(seg_start, seg_end) for seg_start, seg_end in segments if seg_end > seg_start]


def build_evidence_context(
    *,
    document: IngestedDocument,
    chunks: Sequence[Chunk],
    retrieval: RetrievalResponse,
    budget_chars: int,
) -> EvidenceContext:
    """Assemble deterministic, budgeted, overlap-deduplicated evidence context."""
    if budget_chars < 1:
        raise AnalysisError(
            ErrorCode.INVALID_ANALYSIS_OPTIONS,
            "Context budget must be positive.",
        )
    records = _validated_hit_records(document, chunks, retrieval)
    items: list[EvidenceItem] = []
    omitted: list[OmittedEvidence] = []
    seen_chunk_ids: set[str] = set()
    covered_by_page: dict[int, list[tuple[int, int]]] = {}
    used_chars = 0
    total_candidate_chars = sum(len(hit.text) for hit, _ in records)
    for hit, chunk in records:
        if hit.chunk_id in seen_chunk_ids:
            omitted.append(
                OmittedEvidence(
                    chunk_id=chunk.chunk_id,
                    page_no=chunk.page_no,
                    retrieval_rank=hit.rank,
                    reason="duplicate_chunk",
                    char_count=len(chunk.text),
                )
            )
            continue
        seen_chunk_ids.add(chunk.chunk_id)
        covered = _merge_intervals(covered_by_page.get(chunk.page_no, []))
        remaining = _uncovered_segments(
            chunk.page_char_start,
            chunk.page_char_end,
            covered,
        )
        if not remaining:
            omitted.append(
                OmittedEvidence(
                    chunk_id=chunk.chunk_id,
                    page_no=chunk.page_no,
                    retrieval_rank=hit.rank,
                    reason="overlapping_passage",
                    char_count=len(chunk.text),
                )
            )
            continue
        # Choose the largest remaining contiguous segment (earliest on ties).
        seg_start, seg_end = max(
            remaining,
            key=lambda segment: (segment[1] - segment[0], -segment[0]),
        )
        local_start = seg_start - chunk.page_char_start
        local_end = seg_end - chunk.page_char_start
        segment_text = chunk.text[local_start:local_end]
        trimmed_chars = len(chunk.text) - len(segment_text)
        if used_chars + len(segment_text) > budget_chars:
            omitted.append(
                OmittedEvidence(
                    chunk_id=chunk.chunk_id,
                    page_no=chunk.page_no,
                    retrieval_rank=hit.rank,
                    reason="context_budget",
                    char_count=len(segment_text),
                )
            )
            continue
        page = document.pages[chunk.page_no - 1]
        if page.text[seg_start:seg_end] != segment_text:
            raise AnalysisError(
                ErrorCode.ANALYSIS_FAILED,
                "Context segment failed source provenance validation.",
            )
        evidence_index = len(items) + 1
        items.append(
            EvidenceItem(
                evidence_id=f"E{evidence_index}",
                doc_id=chunk.doc_id,
                chunk_id=chunk.chunk_id,
                page_no=chunk.page_no,
                page_char_start=seg_start,
                page_char_end=seg_end,
                char_start=page.char_start + seg_start,
                char_end=page.char_start + seg_end,
                sha256=sha256_text(segment_text),
                text=segment_text,
                retrieval_rank=hit.rank,
                retrieval_score=float(hit.score),
                retrieval_method=retrieval.method,
                trimmed_chars=trimmed_chars,
            )
        )
        covered_by_page[chunk.page_no] = _merge_intervals([*covered, (seg_start, seg_end)])
        used_chars += len(segment_text)
    return EvidenceContext(
        doc_id=document.doc_id,
        method=retrieval.method,
        top_k=retrieval.top_k,
        query_sha256=retrieval.query_sha256,
        score_kind=retrieval.score_kind,
        budget_chars=budget_chars,
        used_chars=used_chars,
        remaining_chars=budget_chars - used_chars,
        total_candidate_chars=total_candidate_chars,
        items=items,
        omitted=omitted,
    )


def build_full_document_context(
    *,
    document: IngestedDocument,
    chunks: Sequence[Chunk],
    query_sha256: str,
    budget_chars: int,
) -> EvidenceContext:
    """Build the direct-LLM baseline context from all chunks in ordinal order.

    This is used only by the analysis evaluator for baseline A; the production
    service always uses retrieval-scoped evidence.
    """
    if budget_chars < 1:
        raise AnalysisError(
            ErrorCode.INVALID_ANALYSIS_OPTIONS,
            "Context budget must be positive.",
        )
    if not chunks:
        raise AnalysisError(ErrorCode.ANALYSIS_FAILED, "Document has no verified chunks.")
    top_k = len(chunks)
    candidates = list(chunks)
    items: list[EvidenceItem] = []
    omitted: list[OmittedEvidence] = []
    used_chars = 0
    total_candidate_chars = sum(len(chunk.text) for chunk in candidates)
    for rank, chunk in enumerate(candidates, start=1):
        page_slice = document.pages[chunk.page_no - 1].text[
            chunk.page_char_start : chunk.page_char_end
        ]
        if page_slice != chunk.text:
            raise AnalysisError(
                ErrorCode.ANALYSIS_FAILED,
                "Chunk provenance validation failed.",
            )
        if used_chars + len(chunk.text) > budget_chars:
            omitted.append(
                OmittedEvidence(
                    chunk_id=chunk.chunk_id,
                    page_no=chunk.page_no,
                    retrieval_rank=rank,
                    reason="context_budget",
                    char_count=len(chunk.text),
                )
            )
            continue
        items.append(
            EvidenceItem(
                evidence_id=f"E{len(items) + 1}",
                doc_id=chunk.doc_id,
                chunk_id=chunk.chunk_id,
                page_no=chunk.page_no,
                page_char_start=chunk.page_char_start,
                page_char_end=chunk.page_char_end,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                sha256=chunk.sha256,
                text=chunk.text,
                retrieval_rank=rank,
                retrieval_score=0.0,
                retrieval_method="full_document",
            )
        )
        used_chars += len(chunk.text)
    for rank, chunk in enumerate(chunks[top_k:], start=top_k + 1):
        omitted.append(
            OmittedEvidence(
                chunk_id=chunk.chunk_id,
                page_no=chunk.page_no,
                retrieval_rank=rank,
                reason="context_budget",
                char_count=len(chunk.text),
            )
        )
    return EvidenceContext(
        doc_id=document.doc_id,
        method="full_document",
        top_k=top_k,
        query_sha256=query_sha256,
        score_kind="not_applicable",
        budget_chars=budget_chars,
        used_chars=used_chars,
        remaining_chars=budget_chars - used_chars,
        total_candidate_chars=total_candidate_chars,
        items=items,
        omitted=omitted,
    )


def evidence_summaries(context: EvidenceContext) -> list[EvidenceSummary]:
    """Return content-minimised evidence metadata for analysis results."""
    return [
        EvidenceSummary(
            evidence_id=item.evidence_id,
            chunk_id=item.chunk_id,
            page_no=item.page_no,
            page_char_start=item.page_char_start,
            page_char_end=item.page_char_end,
            char_start=item.char_start,
            char_end=item.char_end,
            sha256=item.sha256,
            text_chars=len(item.text),
            retrieval_rank=item.retrieval_rank,
            retrieval_score=item.retrieval_score,
            retrieval_method=item.retrieval_method,
            trimmed_chars=item.trimmed_chars,
        )
        for item in context.items
    ]


def retrieval_metadata(context: EvidenceContext, *, returned_hits: int) -> RetrievalMetadata:
    """Build retrieval metadata; production contexts are R2-backed only."""
    if context.method not in {"semantic", "lexical", "full_document"}:
        raise AnalysisError(
            ErrorCode.ANALYSIS_FAILED,
            "Analysis context has an unsupported evidence source.",
        )
    if context.score_kind not in {
        "cosine_similarity",
        "bm25_negated",
        "not_applicable",
    }:
        raise AnalysisError(
            ErrorCode.ANALYSIS_FAILED,
            "Retrieval context has an unexpected scoring kind.",
        )
    if returned_hits < len(context.items) + len(context.omitted):
        raise AnalysisError(
            ErrorCode.ANALYSIS_FAILED,
            "Retrieval context accounting exceeds returned hits.",
        )
    return RetrievalMetadata(
        method=context.method,
        top_k=context.top_k,
        query_sha256=context.query_sha256,
        score_kind=context.score_kind,
        returned_hits=returned_hits,
        evidence_included=len(context.items),
        evidence_omitted=len(context.omitted),
        budget_chars=context.budget_chars,
        used_chars=context.used_chars,
        remaining_chars=context.remaining_chars,
        evidence=evidence_summaries(context),
        omitted=list(context.omitted),
    )


__all__ = [
    "build_evidence_context",
    "build_full_document_context",
    "evidence_summaries",
    "retrieval_metadata",
]
