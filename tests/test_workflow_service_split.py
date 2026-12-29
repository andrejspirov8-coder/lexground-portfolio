"""Offline tests for the R6A workflow create/process split."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from lexground.analyze.provider import FakeFindingModel
from lexground.config import Settings
from lexground.service import LexGroundService
from lexground.workflow import WorkflowError, WorkflowService
from tests.analysis_test_utils import draft_json, valid_claim
from tests.pdf_test_utils import write_pdf

pytestmark = pytest.mark.integration
QUESTION = "What notice is required for termination?"
CLAUSE = "Either party can terminate this agreement upon thirty days of written notice."


def _configured(tmp_path: Path) -> tuple[WorkflowService, str, FakeFindingModel]:
    settings = Settings(
        environment="test",
        data_dir=tmp_path / "store",
        pdf_sandbox_mode="process-only",
        generation_model="fake-model",
        analysis_retrieval_method="lexical",
        generation_max_retries=0,
    )
    base = LexGroundService(settings)
    document = base.ingest_file(write_pdf(tmp_path / "notice.pdf", [[CLAUSE]]))
    hit = base.retrieve(document.doc_id, QUESTION, method="lexical").hits[0]
    response = draft_json(
        answer=CLAUSE,
        claims=[
            valid_claim(
                doc_id=document.doc_id,
                chunk_id=hit.chunk_id,
                page_no=hit.page_no,
                quote=CLAUSE,
                text=CLAUSE,
            )
        ],
    )
    provider = FakeFindingModel(model="fake-model", responses=[response])
    analyzed = LexGroundService(settings, generation_provider_factory=lambda _: provider)
    return WorkflowService(settings, analysis_service=analyzed), document.doc_id, provider


def test_create_or_resume_persists_without_calling_model(tmp_path: Path) -> None:
    workflow, doc_id, provider = _configured(tmp_path)
    run_id = "run_" + 32 * "b"
    created = asyncio.run(
        workflow.create_or_resume(doc_id, QUESTION, method="lexical", run_id=run_id)
    )
    assert created.status == "queued"
    assert created.run_id == run_id
    assert provider.calls == []
    assert workflow.status(run_id).status == "queued"

    repeated = asyncio.run(
        workflow.create_or_resume(doc_id, QUESTION, method="lexical", run_id=run_id)
    )
    assert repeated.run_id == run_id
    assert provider.calls == []

    with pytest.raises(WorkflowError) as conflict:
        asyncio.run(
            workflow.create_or_resume(
                doc_id,
                "A different question",
                method="lexical",
                run_id=run_id,
            )
        )
    assert conflict.value.code == "run_conflict"

    processed = asyncio.run(workflow.process(run_id))
    assert processed.status == "needs_review"
    assert len(provider.calls) == 1


def test_process_existing_terminal_run_is_stable(tmp_path: Path) -> None:
    workflow, doc_id, _ = _configured(tmp_path)
    run = asyncio.run(workflow.start(doc_id, QUESTION, method="lexical"))
    assert run.status == "needs_review"
    created = asyncio.run(
        workflow.create_or_resume(doc_id, QUESTION, method="lexical", run_id=run.run_id)
    )
    assert created == run
    assert asyncio.run(workflow.process(run.run_id)) == run
