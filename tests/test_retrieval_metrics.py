"""Unit tests for deterministic retrieval metric functions."""

from __future__ import annotations

import math

import pytest
from tools.retrieval_metrics import (
    ClauseQrel,
    RetrievedChunk,
    aggregate_answerable,
    chunk_grade,
    evaluate_answerable_query,
    leakage_counts,
    overlaps,
    summarize_unanswerable,
)


def _chunk(
    rank: int,
    *,
    page_no: int = 1,
    start: int = 0,
    end: int = 100,
    chunk_id: str | None = None,
) -> RetrievedChunk:
    return RetrievedChunk(
        rank=rank,
        chunk_id=chunk_id or f"chunk_{rank}",
        doc_id="doc_x",
        page_no=page_no,
        page_char_start=start,
        page_char_end=end,
    )


QRELS = (
    ClauseQrel("clause-a", 1, 0, 100, 2),
    ClauseQrel("clause-b", 1, 100, 200, 1),
    ClauseQrel("clause-c", 2, 0, 50, 0),
    ClauseQrel("clause-d", 2, 100, 200, 2),
)


def test_overlap_is_page_scoped_and_end_exclusive() -> None:
    qrel = ClauseQrel("clause-a", 1, 10, 20, 2)
    assert overlaps(_chunk(1, page_no=1, start=19, end=30), qrel)
    assert overlaps(_chunk(1, page_no=1, start=0, end=11), qrel)
    assert not overlaps(_chunk(1, page_no=1, start=20, end=30), qrel)
    assert not overlaps(_chunk(1, page_no=1, start=0, end=10), qrel)
    assert not overlaps(_chunk(1, page_no=2, start=10, end=20), qrel)


def test_chunk_grade_uses_maximum_overlapping_grade() -> None:
    assert chunk_grade(_chunk(1, page_no=1, start=50, end=150), QRELS) == 2
    assert chunk_grade(_chunk(1, page_no=1, start=100, end=200), QRELS) == 1
    assert chunk_grade(_chunk(1, page_no=2, start=0, end=50), QRELS) == 0
    assert chunk_grade(_chunk(1, page_no=3, start=0, end=50), QRELS) == 0


def test_evaluate_answerable_query_multi_passage_graded_metrics() -> None:
    hits = (
        _chunk(1, page_no=1, start=100, end=200),
        _chunk(2, page_no=1, start=0, end=100),
        _chunk(3, page_no=2, start=100, end=200),
        # Overlaps an already-covered clause and must not inflate metrics.
        _chunk(4, page_no=1, start=10, end=90),
    )
    metrics = evaluate_answerable_query(hits, QRELS)
    assert metrics.targets_total == 2
    assert metrics.targets_found_at_10 == 2
    assert metrics.first_target_rank == 2
    assert metrics.top_grade == 1
    assert metrics.recall_at_1 == 0.0
    assert metrics.recall_at_3 == 1.0
    assert metrics.recall_at_5 == 1.0
    assert metrics.recall_at_10 == 1.0
    assert metrics.mrr_at_10 == 0.5
    assert metrics.page_hit_at_5 == 1.0

    expected_dcg = 1.0 + 3.0 / math.log2(3) + 3.0 / math.log2(4)
    ideal_gains = (3, 3, 1)
    expected_idcg = sum(gain / math.log2(index + 2) for index, gain in enumerate(ideal_gains))
    assert metrics.ndcg_at_10 == pytest.approx(expected_dcg / expected_idcg)


def test_recall_cutoffs_and_no_hits() -> None:
    qrels = (ClauseQrel("target", 1, 0, 10, 2),)
    late = evaluate_answerable_query(
        (
            _chunk(1, start=100, end=110),
            _chunk(2, start=120, end=130),
            _chunk(3, start=140, end=150),
            _chunk(4, start=5, end=7),
        ),
        qrels,
    )
    assert late.recall_at_1 == 0.0
    assert late.recall_at_3 == 0.0
    assert late.recall_at_5 == 1.0
    assert late.recall_at_10 == 1.0
    assert late.mrr_at_10 == 0.25
    assert late.first_target_rank == 4
    assert late.ndcg_at_10 == pytest.approx(1.0 / math.log2(5))
    assert late.page_hit_at_5 == 1.0

    empty = evaluate_answerable_query((), qrels)
    assert empty.recall_at_10 == 0.0
    assert empty.mrr_at_10 == 0.0
    assert empty.ndcg_at_10 == 0.0
    assert empty.page_hit_at_5 == 0.0
    assert empty.first_target_rank is None
    assert empty.top_grade == 0


def test_duplicate_chunks_overlapping_one_clause_do_not_inflate_metrics() -> None:
    qrels = (
        ClauseQrel("target-a", 1, 0, 50, 2),
        ClauseQrel("target-b", 1, 100, 150, 2),
    )
    hits = (
        _chunk(1, start=0, end=60),
        _chunk(2, start=0, end=40),
    )
    metrics = evaluate_answerable_query(hits, qrels)
    assert metrics.recall_at_10 == 0.5
    assert metrics.mrr_at_10 == 1.0
    expected_dcg = 3.0
    expected_idcg = 3.0 + 3.0 / math.log2(3)
    assert metrics.ndcg_at_10 == pytest.approx(expected_dcg / expected_idcg)
    assert metrics.page_hit_at_5 == 1.0


def test_page_hit_at_5_requires_each_multi_passage_target_page() -> None:
    hits = (
        _chunk(1, page_no=1, start=0, end=100),
        _chunk(2, page_no=1, start=100, end=200),
        _chunk(3, page_no=1, start=200, end=300),
        _chunk(4, page_no=1, start=300, end=400),
        _chunk(5, page_no=1, start=400, end=500),
        _chunk(6, page_no=2, start=100, end=200),
    )
    metrics = evaluate_answerable_query(hits, QRELS)
    assert metrics.recall_at_5 == 0.5
    assert metrics.recall_at_10 == 1.0
    assert metrics.page_hit_at_5 == 0.5
    assert metrics.mrr_at_10 == 1.0


def test_grade_zero_distractor_does_not_add_gain() -> None:
    qrels = (
        ClauseQrel("target", 1, 100, 200, 2),
        ClauseQrel("distractor", 2, 0, 50, 0),
    )
    metrics = evaluate_answerable_query(
        (
            _chunk(1, page_no=2, start=0, end=50),
            _chunk(2, page_no=1, start=100, end=200),
        ),
        qrels,
    )
    assert metrics.top_grade == 0
    assert metrics.recall_at_1 == 0.0
    assert metrics.mrr_at_10 == 0.5
    assert metrics.ndcg_at_10 == pytest.approx(1.0 / math.log2(3))


def test_metric_validation_rejects_malformed_inputs() -> None:
    with pytest.raises(ValueError, match="grade-2"):
        evaluate_answerable_query((_chunk(1),), (ClauseQrel("distractor", 1, 0, 10, 0),))
    with pytest.raises(ValueError, match="grade"):
        evaluate_answerable_query((_chunk(1),), (ClauseQrel("x", 1, 0, 10, 3),))
    with pytest.raises(ValueError, match="span"):
        evaluate_answerable_query((_chunk(1),), (ClauseQrel("x", 1, 10, 10, 2),))
    with pytest.raises(ValueError, match="top_k"):
        evaluate_answerable_query(
            (_chunk(1),),
            (ClauseQrel("x", 1, 0, 10, 2),),
            top_k=5,
        )
    with pytest.raises(ValueError, match="sequential"):
        evaluate_answerable_query(
            (_chunk(1), _chunk(3)),
            (ClauseQrel("x", 1, 0, 10, 2),),
        )
    with pytest.raises(ValueError, match="exceeds"):
        evaluate_answerable_query(
            tuple(_chunk(rank) for rank in range(1, 12)),
            (ClauseQrel("x", 1, 0, 10, 2),),
        )


def test_aggregate_answerable_and_unanswerable_summaries() -> None:
    qrels = (ClauseQrel("target", 1, 0, 10, 2),)
    hit_first = evaluate_answerable_query((_chunk(1, start=0, end=10),), qrels)
    miss = evaluate_answerable_query((_chunk(1, start=50, end=60),), qrels)
    aggregate = aggregate_answerable((hit_first, miss))
    assert aggregate["queries"] == 2
    assert aggregate["targets_total"] == 2
    assert aggregate["targets_found_at_10"] == 1
    assert aggregate["recall_at_1"] == 0.5
    assert aggregate["recall_at_5"] == 0.5
    assert aggregate["mrr_at_10"] == 0.5
    assert aggregate["ndcg_at_10"] == 0.5
    # page_hit@5 is page-level: both hits land on the single target page.
    assert aggregate["page_hit_at_5"] == 1.0
    assert aggregate["queries_with_target_in_top_10"] == 1
    assert aggregate["queries_with_target_at_rank_1"] == 1
    with pytest.raises(ValueError):
        aggregate_answerable(())

    unanswerable = summarize_unanswerable([0, 4, 2])
    assert unanswerable["queries"] == 3
    assert unanswerable["total_returned_hits"] == 6
    assert unanswerable["mean_returned_hits"] == 2.0
    assert unanswerable["queries_returning_any_hit"] == 2
    assert summarize_unanswerable([])["mean_returned_hits"] == 0.0
    assert leakage_counts("doc_a", ["doc_a", "doc_b", "doc_b"]) == {
        "returns_total": 3,
        "cross_doc_leaks": 2,
    }
