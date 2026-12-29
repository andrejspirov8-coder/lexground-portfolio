#!/usr/bin/env python3
"""Deterministic retrieval metric functions for the R2 benchmark.

The benchmark labels source clause spans (page number + page-relative,
end-exclusive character span). Retrieved chunks are mapped back to labelled
clauses by page and character overlap, so metrics never depend on chunk
boundaries or chunk identifiers. All functions are pure and offline-testable.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

METRIC_CUTOFFS: tuple[int, ...] = (1, 3, 5, 10)
RANK_CUTOFF = 10
PAGE_HIT_CUTOFF = 5


@dataclass(frozen=True)
class RetrievedChunk:
    """Minimal retrieved hit fields needed for qrel-span mapping."""

    rank: int
    chunk_id: str
    doc_id: str
    page_no: int
    page_char_start: int
    page_char_end: int


@dataclass(frozen=True)
class ClauseQrel:
    """One source-clause relevance label."""

    clause_id: str
    page_no: int
    page_char_start: int
    page_char_end: int
    grade: int


@dataclass(frozen=True)
class AnswerableQueryMetrics:
    """Metrics for one answerable query; lower-level details aid auditing."""

    targets_total: int
    targets_found_at_10: int
    first_target_rank: int | None
    top_grade: int
    recall_at_1: float
    recall_at_3: float
    recall_at_5: float
    recall_at_10: float
    mrr_at_10: float
    ndcg_at_10: float
    page_hit_at_5: float


def _validate_qrel(qrel: ClauseQrel) -> None:
    if qrel.grade not in (0, 1, 2):
        raise ValueError(f"unsupported qrel grade: {qrel.grade}")
    if qrel.page_no < 1:
        raise ValueError(f"invalid qrel page number: {qrel.page_no}")
    if not 0 <= qrel.page_char_start < qrel.page_char_end:
        raise ValueError(f"invalid qrel span for {qrel.clause_id}")


def overlaps(chunk: RetrievedChunk, qrel: ClauseQrel) -> bool:
    """Return True when a chunk span overlaps a labelled clause span."""
    return (
        chunk.page_no == qrel.page_no
        and chunk.page_char_start < qrel.page_char_end
        and qrel.page_char_start < chunk.page_char_end
    )


def chunk_grade(chunk: RetrievedChunk, qrels: Sequence[ClauseQrel]) -> int:
    """Return the maximum qrel grade overlapped by a retrieved chunk."""
    grades = [qrel.grade for qrel in qrels if overlaps(chunk, qrel)]
    return max(grades, default=0)


def evaluate_answerable_query(
    hits: Sequence[RetrievedChunk],
    qrels: Sequence[ClauseQrel],
    *,
    top_k: int = RANK_CUTOFF,
) -> AnswerableQueryMetrics:
    """Compute Recall@1/3/5/10, MRR@10, nDCG@10 and page-hit@5.

    Relevance is clause-level: a clause counts once, at the rank where the
    first retrieved chunk overlaps it, so overlapping chunks cannot inflate
    recall or nDCG. Grade-2 qrels are answer targets; grade-1 qrels are
    supporting clauses used only in graded nDCG; grade-0 qrels are explicit
    distractors and never add gain.
    """
    if top_k < RANK_CUTOFF:
        raise ValueError("evaluation top_k must be at least 10")
    for qrel in qrels:
        _validate_qrel(qrel)
    targets = [qrel for qrel in qrels if qrel.grade == 2]
    if not targets:
        raise ValueError("answerable query requires at least one grade-2 qrel")
    ordered = sorted(hits, key=lambda hit: hit.rank)
    if [hit.rank for hit in ordered] != list(range(1, len(ordered) + 1)):
        raise ValueError("retrieved hits must be ranked sequentially from 1")
    if len(ordered) > top_k:
        raise ValueError("retrieved hit list exceeds evaluation top_k")

    recall: dict[int, float] = {}
    for cutoff in METRIC_CUTOFFS:
        window = ordered[:cutoff]
        found = sum(1 for target in targets if any(overlaps(hit, target) for hit in window))
        recall[cutoff] = found / len(targets)

    first_target_rank: int | None = None
    for hit in ordered[:RANK_CUTOFF]:
        if any(overlaps(hit, target) for target in targets):
            first_target_rank = hit.rank
            break
    mrr_at_10 = 0.0 if first_target_rank is None else 1.0 / first_target_rank

    graded = [qrel for qrel in qrels if qrel.grade > 0]
    seen_clauses: set[str] = set()
    dcg = 0.0
    for hit in ordered[:RANK_CUTOFF]:
        newly_covered: list[ClauseQrel] = []
        for qrel in graded:
            if qrel.clause_id in seen_clauses:
                continue
            if overlaps(hit, qrel):
                seen_clauses.add(qrel.clause_id)
                newly_covered.append(qrel)
        if newly_covered:
            gain = sum((2**qrel.grade) - 1 for qrel in newly_covered)
            dcg += gain / math.log2(hit.rank + 1)
    ideal_gains = sorted(((2**qrel.grade) - 1 for qrel in graded), reverse=True)
    idcg = sum(gain / math.log2(index + 2) for index, gain in enumerate(ideal_gains))
    ndcg_at_10 = 0.0 if idcg == 0.0 else dcg / idcg

    target_pages = {qrel.page_no for qrel in targets}
    top_pages = {hit.page_no for hit in ordered[:PAGE_HIT_CUTOFF]}
    page_hit_at_5 = len(target_pages & top_pages) / len(target_pages)

    found_at_10 = sum(
        1 for target in targets if any(overlaps(hit, target) for hit in ordered[:RANK_CUTOFF])
    )
    top_grade = chunk_grade(ordered[0], qrels) if ordered else 0
    return AnswerableQueryMetrics(
        targets_total=len(targets),
        targets_found_at_10=found_at_10,
        first_target_rank=first_target_rank,
        top_grade=top_grade,
        recall_at_1=recall[1],
        recall_at_3=recall[3],
        recall_at_5=recall[5],
        recall_at_10=recall[10],
        mrr_at_10=mrr_at_10,
        ndcg_at_10=ndcg_at_10,
        page_hit_at_5=page_hit_at_5,
    )


def aggregate_answerable(metrics: Sequence[AnswerableQueryMetrics]) -> dict[str, object]:
    """Aggregate per-query metrics into macro-averaged benchmark metrics."""
    if not metrics:
        raise ValueError("cannot aggregate zero answerable queries")
    count = len(metrics)

    def mean(name: str) -> float:
        return sum(float(getattr(item, name)) for item in metrics) / count

    return {
        "queries": count,
        "targets_total": sum(item.targets_total for item in metrics),
        "targets_found_at_10": sum(item.targets_found_at_10 for item in metrics),
        "recall_at_1": mean("recall_at_1"),
        "recall_at_3": mean("recall_at_3"),
        "recall_at_5": mean("recall_at_5"),
        "recall_at_10": mean("recall_at_10"),
        "mrr_at_10": mean("mrr_at_10"),
        "ndcg_at_10": mean("ndcg_at_10"),
        "page_hit_at_5": mean("page_hit_at_5"),
        "queries_with_target_in_top_10": sum(1 for item in metrics if item.targets_found_at_10 > 0),
        "queries_with_target_at_rank_1": sum(1 for item in metrics if item.first_target_rank == 1),
    }


def summarize_unanswerable(returned_hit_counts: Sequence[int]) -> dict[str, object]:
    """Summarize unanswerable queries separately without relevance claims.

    R2 has no abstention mechanism; lexical/semantic retrieval returns the
    best available chunks up to top-k. These counts are descriptive only and
    must not be reported as abstention quality.
    """
    count = len(returned_hit_counts)
    total_hits = sum(returned_hit_counts)
    return {
        "queries": count,
        "total_returned_hits": total_hits,
        "mean_returned_hits": (total_hits / count) if count else 0.0,
        "queries_returning_any_hit": sum(1 for value in returned_hit_counts if value > 0),
        "note": "R2 has no abstention mechanism; reported separately, not a quality metric.",
    }


def leakage_counts(requested_doc_id: str, hit_doc_ids: Sequence[str]) -> dict[str, int]:
    """Count cross-document leaks and total returned hits."""
    leaks = sum(1 for doc_id in hit_doc_ids if doc_id != requested_doc_id)
    return {"returns_total": len(hit_doc_ids), "cross_doc_leaks": leaks}
