"""Offline R4 review and recovery acceptance tests."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest
from langgraph.checkpoint.serde.jsonplus import InvalidModuleError

from lexground.analyze.models import AnalysisResult
from lexground.analyze.provider import FakeFindingModel
from lexground.config import Settings
from lexground.service import LexGroundService
from lexground.workflow import ReviewInput, WorkflowError, WorkflowService
from lexground.workflow_models import RunView
from tests.analysis_test_utils import draft_json, valid_claim
from tests.pdf_test_utils import write_pdf

pytestmark = pytest.mark.integration
QUESTION = "What notice is required for termination?"
CLAUSE = "Either party can terminate this agreement upon thirty days of written notice."


def configured(
    tmp_path: Path, *, bad_quote: bool = False, tries_approval: bool = False
) -> tuple[WorkflowService, str, FakeFindingModel]:
    settings = Settings(
        data_dir=tmp_path / "store",
        generation_model="fake-model",
        analysis_retrieval_method="lexical",
        generation_max_retries=0,
    )
    service = LexGroundService(settings)
    document = service.ingest_file(write_pdf(tmp_path / "notice.pdf", [[CLAUSE]]))
    hit = service.retrieve(document.doc_id, QUESTION, method="lexical").hits[0]
    if tries_approval:
        response = '{"answer":"approved by the model","abstained":true,"approved":true}'
    else:
        response = draft_json(
            answer=CLAUSE,
            claims=[
                valid_claim(
                    doc_id=document.doc_id,
                    chunk_id=hit.chunk_id,
                    page_no=hit.page_no,
                    quote=CLAUSE
                    if not bad_quote
                    else ("Either party can terminate after ninety days of spoken notice."),
                    text=CLAUSE,
                )
            ],
        )
    provider = FakeFindingModel(model="fake-model", responses=[response])
    analyzed = LexGroundService(settings, generation_provider_factory=lambda _: provider)
    return WorkflowService(settings, analysis_service=analyzed), document.doc_id, provider


def test_restart_review_and_finalize(tmp_path: Path) -> None:
    workflow, doc_id, provider = configured(tmp_path)
    draft = asyncio.run(workflow.start(doc_id, QUESTION))
    assert draft.status == "needs_review"
    assert draft.analysis and draft.analysis.verified_citations[0].matched_text == CLAUSE
    assert draft.draft_sha256
    assert len(provider.calls) == 1

    # A new service has neither the original graph nor a configured model.
    restarted = WorkflowService(Settings(data_dir=tmp_path / "store"))
    assert restarted.status(draft.run_id) == draft
    with pytest.raises(WorkflowError, match="approved"):
        restarted.finalize(draft.run_id)
    decision = ReviewInput(
        reviewer="Local reviewer", decision="approve", draft_sha256=draft.draft_sha256
    )
    approved = asyncio.run(restarted.review(draft.run_id, decision))
    assert approved.status == "approved"
    assert approved.review and approved.review.draft_sha256 == draft.draft_sha256
    assert asyncio.run(restarted.review(draft.run_id, decision)) == approved

    final = restarted.finalize(draft.run_id)
    assert final.status == "finalized"
    assert final.analysis == draft.analysis
    assert final.draft_sha256 == draft.draft_sha256
    assert restarted.finalize(draft.run_id) == final
    assert len(provider.calls) == 1


def test_wrong_hash_rejection_and_append_only_audit(tmp_path: Path) -> None:
    workflow, doc_id, _ = configured(tmp_path)
    draft = asyncio.run(workflow.start(doc_id, QUESTION))
    assert draft.draft_sha256
    review = ReviewInput(
        reviewer="Local reviewer", decision="reject", draft_sha256=draft.draft_sha256
    )
    with pytest.raises(WorkflowError, match="fingerprint"):
        asyncio.run(
            workflow.review(draft.run_id, review.model_copy(update={"draft_sha256": "0" * 64}))
        )
    assert workflow.status(draft.run_id) == draft
    assert asyncio.run(workflow.review(draft.run_id, review)).status == "rejected"
    with pytest.raises(WorkflowError, match="approved"):
        workflow.finalize(draft.run_id)
    with pytest.raises(WorkflowError, match="decision"):
        asyncio.run(
            workflow.review(draft.run_id, review.model_copy(update={"decision": "approve"}))
        )
    with sqlite3.connect(tmp_path / "store" / "workflow" / "runs.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM review_decisions").fetchone() == (1,)
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM review_decisions")


def test_failed_citation_and_no_evidence_are_terminal(tmp_path: Path) -> None:
    workflow, doc_id, provider = configured(tmp_path, bad_quote=True)
    failed = asyncio.run(workflow.start(doc_id, QUESTION))
    assert failed.status == "failed"
    assert failed.analysis and failed.analysis.status == "verification_failed"
    assert failed.draft_sha256 is None
    assert len(provider.calls) == 1
    abstained = asyncio.run(workflow.start(doc_id, "zzxirrelevanttoken"))
    assert abstained.status == "abstained"
    assert abstained.draft_sha256 is None
    assert len(provider.calls) == 1
    for run in (failed, abstained):
        with pytest.raises(WorkflowError, match="approved"):
            workflow.finalize(run.run_id)


def test_changed_draft_cannot_be_finalized(tmp_path: Path) -> None:
    workflow, doc_id, _ = configured(tmp_path)
    draft = asyncio.run(workflow.start(doc_id, QUESTION))
    assert draft.draft_sha256 and draft.analysis
    asyncio.run(
        workflow.review(
            draft.run_id,
            ReviewInput(
                reviewer="Local reviewer",
                decision="approve",
                draft_sha256=draft.draft_sha256,
            ),
        )
    )
    # Keep the request and its citations intact. Change only the approved claim text.
    altered_text = "The notice period is fifteen days."
    altered_result = draft.analysis.model_copy(
        update={
            "answer": altered_text,
            "claims": [draft.analysis.claims[0].model_copy(update={"text": altered_text})],
        }
    )
    AnalysisResult.model_validate_json(altered_result.model_dump_json())
    with sqlite3.connect(tmp_path / "store" / "workflow" / "runs.sqlite3") as connection:
        connection.execute(
            "UPDATE runs SET analysis_json = ? WHERE run_id = ?",
            (altered_result.model_dump_json(), draft.run_id),
        )
    with pytest.raises(WorkflowError, match="fingerprint"):
        workflow.finalize(draft.run_id)


def test_workflow_cli_blocks_finalization_then_accepts_exact_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json

    from lexground import cli

    workflow, doc_id, _ = configured(tmp_path)
    monkeypatch.setattr("lexground.workflow.WorkflowService", lambda _: workflow)
    assert cli.main(["run", doc_id, "--question", QUESTION]) == 0
    run = json.loads(capsys.readouterr().out)
    run_id = run["run_id"]
    assert cli.main(["finalize", run_id]) == 1
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "approval_required"
    assert (
        cli.main(
            [
                "review",
                run_id,
                "--reviewer",
                "Test reviewer",
                "--decision",
                "approve",
                "--draft-sha256",
                run["draft_sha256"],
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "approved"
    assert cli.main(["finalize", run_id]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "finalized"


def test_repeated_start_reuses_run_and_refuses_a_different_request(tmp_path: Path) -> None:
    workflow, doc_id, provider = configured(tmp_path)
    draft = asyncio.run(workflow.start(doc_id, QUESTION))
    assert asyncio.run(workflow.start(doc_id, QUESTION, run_id=draft.run_id)) == draft
    with pytest.raises(WorkflowError, match="different request"):
        asyncio.run(workflow.start(doc_id, "A different question", run_id=draft.run_id))
    assert len(provider.calls) == 1


def test_recovery_never_reissues_an_interrupted_model_call(tmp_path: Path) -> None:
    workflow, doc_id, provider = configured(tmp_path)
    run_id = "run_" + 32 * "a"
    workflow.store.start(run_id, doc_id, QUESTION, "lexical")
    assert workflow.store.begin_analysis(run_id)
    result = asyncio.run(workflow.start(doc_id, QUESTION, run_id=run_id))
    assert result.status == "failed"
    assert result.error_code == "analysis_interrupted"
    assert provider.calls == []


def test_corrupt_run_metadata_has_content_free_cli_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json

    from lexground import cli

    workflow, doc_id, _ = configured(tmp_path)
    draft = asyncio.run(workflow.start(doc_id, QUESTION))
    with sqlite3.connect(tmp_path / "store" / "workflow" / "runs.sqlite3") as connection:
        connection.execute(
            "UPDATE runs SET created_at='untrusted data' WHERE run_id=?", (draft.run_id,)
        )
    monkeypatch.setattr("lexground.workflow.WorkflowService", lambda _: workflow)
    assert cli.main(["run-status", draft.run_id]) == 1
    error = capsys.readouterr().err
    assert "untrusted data" not in error
    assert json.loads(error)["error"]["code"] == "draft_integrity"


def test_whole_analysis_deadline_cannot_open_an_approval_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from lexground import workflow as module

    workflow, doc_id, provider = configured(tmp_path)
    monkeypatch.setattr(module, "ANALYSIS_DEADLINE_SECONDS", 0.01)
    analyze = workflow.analysis_service.analyze

    def slow_analyze(doc_id: str, question: str, *, method: str | None = None) -> AnalysisResult:
        time.sleep(0.06)
        return analyze(doc_id, question, method=method)

    monkeypatch.setattr(workflow.analysis_service, "analyze", slow_analyze)
    result = asyncio.run(workflow.start(doc_id, QUESTION))
    assert result.status == "failed"
    assert result.error_code == "analysis_deadline"
    assert workflow.status(result.run_id) == result
    assert len(provider.calls) == 1


@pytest.mark.parametrize("decoder_error", [ValueError, NotImplementedError, InvalidModuleError])
def test_malformed_checkpoint_is_a_content_free_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    decoder_error: type[Exception],
) -> None:
    from typing import Any

    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    workflow, doc_id, _ = configured(tmp_path)
    draft = asyncio.run(workflow.start(doc_id, QUESTION))
    assert draft.draft_sha256

    async def unreadable(self: AsyncSqliteSaver, config: dict[str, Any]) -> None:
        raise decoder_error("untrusted checkpoint value")

    monkeypatch.setattr(AsyncSqliteSaver, "aget_tuple", unreadable)
    with pytest.raises(WorkflowError, match="checkpoint operation failed") as caught:
        asyncio.run(
            workflow.review(
                draft.run_id,
                ReviewInput(
                    reviewer="Reviewer",
                    decision="approve",
                    draft_sha256=draft.draft_sha256,
                ),
            )
        )
    assert caught.value.code == "workflow_checkpoint"
    assert "untrusted checkpoint value" not in str(caught.value)
    assert workflow.status(draft.run_id).review is None


def test_replay_after_decision_is_saved_before_graph_checkpoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workflow, doc_id, _ = configured(tmp_path)
    draft = asyncio.run(workflow.start(doc_id, QUESTION))
    assert draft.draft_sha256
    request = ReviewInput(reviewer="Reviewer", decision="approve", draft_sha256=draft.draft_sha256)
    original = workflow.store.review

    def stop_after_write(run_id: str, decision: ReviewInput) -> RunView:
        original(run_id, decision)
        raise WorkflowError("simulated_restart", "Process stopped after the durable decision.")

    monkeypatch.setattr(workflow.store, "review", stop_after_write)
    with pytest.raises(WorkflowError, match="after the durable decision"):
        asyncio.run(workflow.review(draft.run_id, request))
    restarted = WorkflowService(Settings(data_dir=tmp_path / "store"))
    first = restarted.status(draft.run_id)
    assert first.review is not None
    assert asyncio.run(restarted.review(draft.run_id, request)) == first
    assert restarted.finalize(draft.run_id).review == first.review
    with sqlite3.connect(tmp_path / "store" / "workflow" / "runs.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM review_decisions").fetchone() == (1,)


def test_graph_disables_hosted_tracing_in_analysis_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from langsmith.utils import tracing_is_enabled

    workflow, doc_id, _ = configured(tmp_path)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    analyze = workflow.analysis_service.analyze
    observed: list[bool | str] = []

    def check_context(doc_id: str, question: str, *, method: str | None = None) -> AnalysisResult:
        observed.append(tracing_is_enabled())
        return analyze(doc_id, question, method=method)

    monkeypatch.setattr(workflow.analysis_service, "analyze", check_context)
    assert asyncio.run(workflow.start(doc_id, QUESTION)).status == "needs_review"
    assert observed == [False]


def test_model_cannot_record_a_review_decision(tmp_path: Path) -> None:
    workflow, doc_id, _ = configured(tmp_path, tries_approval=True)
    run = asyncio.run(workflow.start(doc_id, QUESTION))
    assert run.status == "failed"
    assert run.analysis and run.analysis.status == "generation_failed"
    assert run.draft_sha256 is None and run.review is None
    with pytest.raises(WorkflowError, match="approved"):
        workflow.finalize(run.run_id)
