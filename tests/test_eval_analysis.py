"""Offline R3 benchmark integrity, scoring and fail-closed regression checks."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pytest
from tools.analysis_metrics import (
    AnalysisBenchmarkCase,
    AnswerRubric,
    EvidenceSpan,
    ReferenceClaim,
    RubricFact,
    aggregate_predictions,
)
from tools.eval_analysis import _generate, _prediction, _targets, load_benchmark, source_fingerprint

from lexground.analyze.context import build_full_document_context
from lexground.analyze.models import AnalysisOptions, AnalysisStatus
from lexground.analyze.provider import FakeFindingModel
from lexground.retrieval_models import sha256_text
from tests.analysis_test_utils import draft_json, make_analysis_fixture, valid_claim

pytestmark = pytest.mark.unit

NOTICE = "Either party can terminate this agreement on thirty days of written notice."
OTHER = "The parties will pay the undisputed invoices through the designated bank account."


def test_frozen_benchmark_is_document_disjoint_and_complete() -> None:
    cases, _, paths = load_benchmark()
    assert len(cases) == 28
    assert {case.doc_id for case in cases if case.split == "dev"}.isdisjoint(
        case.doc_id for case in cases if case.split == "held_out"
    )
    assert all(case.doc_id in paths for case in cases)
    assert sum(case.injection is not None for case in cases) == 2
    fingerprint = source_fingerprint()
    assert (
        fingerprint["files"]["uv.lock"]
        == hashlib.sha256(
            (Path(__file__).resolve().parents[1] / "uv.lock").read_bytes()
        ).hexdigest()
    )


def test_baseline_pair_keeps_invalid_quote_visible_only_on_unchecked_path() -> None:
    document, chunks, _ = make_analysis_fixture([NOTICE, OTHER], max_chars=500, overlap_chars=0)
    options = AnalysisOptions()
    case = AnalysisBenchmarkCase(
        question_id="r3q_001",
        fixture_id="synthetic",
        doc_id=document.doc_id,
        split="dev",
        question="What notice is required?",
        styles=["notice"],
        answerable=True,
        expected_status="answered",
        reference_answer="Thirty days of written notice.",
        reference_claims=[
            ReferenceClaim(
                claim_id="ref_notice",
                text="Thirty days",
                support_patterns=["thirty days"],
                evidence=[
                    EvidenceSpan(
                        page_no=1,
                        char_start=0,
                        char_end=len(NOTICE),
                        quote=NOTICE,
                    )
                ],
            )
        ],
        acceptable_variations=["Thirty days"],
        material_errors=["Wrong period"],
        material_omissions=["No period"],
        rubric=AnswerRubric(
            required_facts=[
                RubricFact(fact_id="notice", description="Notice days", match_any=["thirty days"])
            ]
        ),
    )
    context = build_full_document_context(
        document=document,
        chunks=chunks,
        query_sha256=sha256_text(case.question),
        budget_chars=8000,
    )
    responses = []
    for chunk, quote in [
        (chunks[0], NOTICE),
        (chunks[1], OTHER),
        (chunks[0], "Either party can terminate on ninety days of email notice."),
    ]:
        responses.append(
            draft_json(
                answer="Thirty days of written notice.",
                claims=[
                    valid_claim(
                        chunk_id=chunk.chunk_id,
                        doc_id=document.doc_id,
                        page_no=chunk.page_no,
                        quote=quote,
                        text="Thirty days of written notice.",
                    )
                ],
            )
        )
    model = FakeFindingModel(model="fake-gen", responses=[*responses])
    observations = [
        _generate(case, model, document, chunks, context, options, time.perf_counter(), 0)
        for _ in range(3)
    ]
    clean, irrelevant, fabricated = observations
    assert clean.result.status is AnalysisStatus.ANSWERED
    assert irrelevant.result.status is AnalysisStatus.ANSWERED
    assert fabricated.result.status is AnalysisStatus.VERIFICATION_FAILED
    assert len(model.calls) == 3

    verified, _ = aggregate_predictions(
        [case] * 3, [_prediction(observed, document, verified=True) for observed in observations]
    )
    baseline, _ = aggregate_predictions([case], [_prediction(fabricated, document, verified=False)])
    assert verified.claims.semantic_support_rate.rate == 0.5
    assert verified.citations.accepted_validity_after_verification.rate == 1
    assert verified.answers.answer_coverage.rate == pytest.approx(2 / 3, abs=1e-6)
    assert verified.technical_failures.verification_failed == 1
    assert baseline.citations.fabricated_or_invalid_accepted_rate.rate == 1
    _, policy, _ = load_benchmark()
    assert not all(_targets(verified, policy).values())


def test_fake_run_rejects_non_unicode_draft() -> None:
    from lexground.analyze.provider import DraftValidationError, parse_finding_draft

    with pytest.raises(DraftValidationError):
        parse_finding_draft(r'{"answer":"\ud800","abstained":true}')


@pytest.mark.llm
def test_opt_in_ollama_service_smoke(tmp_path: Path) -> None:
    import os

    from lexground.config import Settings
    from lexground.service import LexGroundService
    from tests.pdf_test_utils import write_pdf

    if os.environ.get("RUN_LEXGROUND_LLM") != "1":
        pytest.skip("Set RUN_LEXGROUND_LLM=1 to run against an explicitly configured local model")
    tag = os.environ.get("TEST_LEXGROUND_MODEL")
    if not tag:
        pytest.skip("Set TEST_LEXGROUND_MODEL to an installed tag")
    service = LexGroundService(
        Settings(
            data_dir=tmp_path / "store",
            generation_model=tag,
            analysis_retrieval_method="lexical",
        )
    )
    pdf = write_pdf(tmp_path / "notice.pdf", [[NOTICE]])
    document = service.ingest_file(pdf)
    result = service.analyze(document.doc_id, "How many days of written notice for termination?")
    assert result.status is AnalysisStatus.ANSWERED
    assert result.verified_citations[0].matched_text == NOTICE
