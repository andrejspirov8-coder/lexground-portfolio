"""Offline tests for R6A workflow endpoints and managed background tasks."""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lexground.analyze.models import GenerationOptions
from lexground.analyze.provider import FakeFindingModel, GenerationCompletion
from lexground.api import create_app
from lexground.api.tasks import WorkflowTaskManager
from lexground.config import Settings
from lexground.service import LexGroundService
from tests.analysis_test_utils import draft_json, valid_claim
from tests.pdf_test_utils import make_pdf_bytes

pytestmark = pytest.mark.integration
BASE_URL = "http://127.0.0.1:8000"
CSRF = {"X-LexGround-CSRF": "1"}
QUESTION = "What notice is required for termination?"
CLAUSE = "Either party can terminate this agreement upon thirty days of written notice."
RUN_ID = "run_" + "a" * 32
OTHER_RUN_ID = "run_" + "b" * 32


@dataclass
class BlockingFindingModel(FakeFindingModel):
    """Fake provider whose generation blocks until a test releases it."""

    release: threading.Event | None = None

    def generate(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, object],
        options: GenerationOptions,
        timeout_seconds: float,
    ) -> GenerationCompletion:
        if self.release is not None:
            self.release.wait(timeout=5.0)
        return super().generate(
            system=system,
            user=user,
            schema=schema,
            options=options,
            timeout_seconds=timeout_seconds,
        )


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "data_dir": tmp_path / "data",
        "pdf_sandbox_mode": "process-only",
        "generation_model": "fake-model",
        "analysis_retrieval_method": "lexical",
        "generation_max_retries": 0,
        "chunk_max_chars": 500,
        "chunk_overlap_chars": 0,
    }
    values.update(overrides)
    return Settings(**values)


def _build_app(
    tmp_path: Path,
    *,
    page_text: str = CLAUSE,
    question: str = QUESTION,
    responses: list[Any] | None = None,
    release: threading.Event | None = None,
) -> tuple[FastAPI, dict[str, Any], str, str]:
    settings = _settings(tmp_path)
    state: dict[str, Any] = {"responses": list(responses or []), "calls": []}

    def generation_factory(current: Settings) -> FakeFindingModel:
        if release is not None:
            return BlockingFindingModel(
                model=current.generation_model or "fake-model",
                responses=state["responses"],
                calls=state["calls"],
                release=release,
            )
        return FakeFindingModel(
            model=current.generation_model or "fake-model",
            responses=state["responses"],
            calls=state["calls"],
        )

    service = LexGroundService(settings, generation_provider_factory=generation_factory)
    document = service.ingest_bytes(
        make_pdf_bytes([[page_text]]),
        original_filename="contract.pdf",
    )
    hit = service.retrieve(document.doc_id, question, method="lexical").hits[0]
    draft = draft_json(
        answer=CLAUSE,
        claims=[
            valid_claim(
                doc_id=document.doc_id,
                chunk_id=hit["chunk_id"] if isinstance(hit, dict) else hit.chunk_id,
                page_no=hit["page_no"] if isinstance(hit, dict) else hit.page_no,
                quote=CLAUSE,
                text=CLAUSE,
            )
        ],
    )
    return create_app(settings, service=service), state, document.doc_id, draft


def _wait_status(
    client: TestClient,
    run_id: str,
    expected: set[str],
    *,
    timeout: float = 5.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/workflows/{run_id}")
        assert response.status_code == 200
        payload: dict[str, Any] = response.json()
        last = payload
        if payload["status"] in expected:
            return payload
        time.sleep(0.005)
    raise AssertionError(f"run did not reach {expected}; last={last}")


def _wait_active_clear(app: FastAPI, *, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if app.state.tasks.active_run_id is None:
            return
        time.sleep(0.005)
    raise AssertionError("background workflow task did not finish")


def test_workflow_202_poll_review_finalize(tmp_path: Path) -> None:
    app, state, doc_id, draft = _build_app(tmp_path)
    state["responses"].append(draft)
    with TestClient(app, base_url=BASE_URL) as client:
        created = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={
                "doc_id": doc_id,
                "question": QUESTION,
                "method": "lexical",
                "run_id": RUN_ID,
            },
        )
        assert created.status_code == 202
        created_body = created.json()
        assert created_body["run_id"] == RUN_ID
        assert created_body["status"] == "queued"
        assert created_body["analysis"] is None
        assert created_body["draft_sha256"] is None

        needs_review = _wait_status(client, RUN_ID, {"needs_review"})
        assert needs_review["analysis"]["status"] == "answered"
        draft_sha = needs_review["draft_sha256"]
        assert draft_sha

        finalize_early = client.post(
            f"/api/v1/workflows/{RUN_ID}/finalize",
            headers=CSRF,
        )
        assert finalize_early.status_code == 409
        assert finalize_early.json()["error"]["code"] == "approval_required"

        mismatch = client.post(
            f"/api/v1/workflows/{RUN_ID}/review",
            headers=CSRF,
            json={
                "reviewer": "Reviewer One",
                "decision": "approve",
                "draft_sha256": "0" * 64,
            },
        )
        assert mismatch.status_code == 409
        assert mismatch.json()["error"]["code"] == "draft_mismatch"

        malformed = client.post(
            f"/api/v1/workflows/{RUN_ID}/review",
            headers=CSRF,
            json={
                "reviewer": "Reviewer One",
                "decision": "maybe",
                "draft_sha256": draft_sha,
            },
        )
        assert malformed.status_code == 400
        assert malformed.json()["error"]["code"] == "invalid_review"

        approved = client.post(
            f"/api/v1/workflows/{RUN_ID}/review",
            headers=CSRF,
            json={
                "reviewer": "Reviewer One",
                "decision": "approve",
                "draft_sha256": draft_sha,
            },
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"
        assert approved.json()["review"]["reviewer"] == "Reviewer One"

        conflict = client.post(
            f"/api/v1/workflows/{RUN_ID}/review",
            headers=CSRF,
            json={
                "reviewer": "Reviewer Two",
                "decision": "reject",
                "draft_sha256": draft_sha,
            },
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "review_conflict"

        finalized = client.post(f"/api/v1/workflows/{RUN_ID}/finalize", headers=CSRF)
        assert finalized.status_code == 200
        assert finalized.json()["status"] == "finalized"
        assert finalized.json()["finalized_at"] is not None
        again = client.post(f"/api/v1/workflows/{RUN_ID}/finalize", headers=CSRF)
        assert again.status_code == 200
        assert again.json()["status"] == "finalized"
    assert len(state["calls"]) == 1
    assert app.state.tasks.active_run_id is None


def test_workflow_reject_and_abstained_failed_terminal_runs(tmp_path: Path) -> None:
    app, state, doc_id, draft = _build_app(tmp_path)
    state["responses"].append(draft)
    with TestClient(app, base_url=BASE_URL) as client:
        created = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={"doc_id": doc_id, "question": QUESTION, "method": "lexical", "run_id": RUN_ID},
        )
        assert created.status_code == 202
        needs_review = _wait_status(client, RUN_ID, {"needs_review"})
        rejected = client.post(
            f"/api/v1/workflows/{RUN_ID}/review",
            headers=CSRF,
            json={
                "reviewer": "Reviewer One",
                "decision": "reject",
                "draft_sha256": needs_review["draft_sha256"],
            },
        )
        assert rejected.status_code == 200
        assert rejected.json()["status"] == "rejected"
        finalize_rejected = client.post(
            f"/api/v1/workflows/{RUN_ID}/finalize",
            headers=CSRF,
        )
        assert finalize_rejected.status_code == 409
        assert finalize_rejected.json()["error"]["code"] == "approval_required"
        review_rejected = client.post(
            f"/api/v1/workflows/{RUN_ID}/review",
            headers=CSRF,
            json={
                "reviewer": "Reviewer Two",
                "decision": "approve",
                "draft_sha256": needs_review["draft_sha256"],
            },
        )
        assert review_rejected.status_code == 409
        assert review_rejected.json()["error"]["code"] == "review_conflict"

    abstained_app, abstained_state, abstained_doc, _ = _build_app(
        tmp_path / "abstained",
        page_text="alpha beta gamma synthetic agreement.",
        question="alpha synthetic",
    )
    abstained_state["responses"].clear()
    with TestClient(abstained_app, base_url=BASE_URL) as client:
        created = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={
                "doc_id": abstained_doc,
                "question": "xylophone",
                "method": "lexical",
                "run_id": RUN_ID,
            },
        )
        assert created.status_code == 202
        abstained = _wait_status(client, RUN_ID, {"abstained", "needs_review"})
        assert abstained["status"] == "abstained"
        review = client.post(
            f"/api/v1/workflows/{RUN_ID}/review",
            headers=CSRF,
            json={"reviewer": "Reviewer One", "decision": "approve", "draft_sha256": "0" * 64},
        )
        assert review.status_code == 409
        assert review.json()["error"]["code"] == "not_reviewable"

    failed_app, failed_state, failed_doc, _ = _build_app(
        tmp_path / "failed",
        question=QUESTION,
        responses=["not-json"],
    )
    failed_state["responses"][:] = ["not-json"]
    with TestClient(failed_app, base_url=BASE_URL) as client:
        created = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={
                "doc_id": failed_doc,
                "question": QUESTION,
                "method": "lexical",
                "run_id": RUN_ID,
            },
        )
        assert created.status_code == 202
        failed = _wait_status(client, RUN_ID, {"failed"})
        assert failed["error_code"] == "generation_invalid_response"
        review = client.post(
            f"/api/v1/workflows/{RUN_ID}/review",
            headers=CSRF,
            json={"reviewer": "Reviewer One", "decision": "approve", "draft_sha256": "0" * 64},
        )
        assert review.status_code == 409
        assert review.json()["error"]["code"] == "not_reviewable"


def test_workflow_busy_idempotent_retry_and_conflict(tmp_path: Path) -> None:
    release = threading.Event()
    app, state, doc_id, draft = _build_app(tmp_path, release=release)
    state["responses"].append(draft)
    try:
        with TestClient(app, base_url=BASE_URL) as client:
            created = client.post(
                "/api/v1/workflows",
                headers=CSRF,
                json={
                    "doc_id": doc_id,
                    "question": QUESTION,
                    "method": "lexical",
                    "run_id": RUN_ID,
                },
            )
            assert created.status_code == 202
            assert created.json()["status"] == "queued"
            analyzing = _wait_status(client, RUN_ID, {"analyzing", "needs_review"})
            assert analyzing["status"] == "analyzing"

            busy_new = client.post(
                "/api/v1/workflows",
                headers=CSRF,
                json={"doc_id": doc_id, "question": QUESTION, "method": "lexical"},
            )
            assert busy_new.status_code == 409
            assert busy_new.json()["error"]["code"] == "workflow_busy"
            busy_other = client.post(
                "/api/v1/workflows",
                headers=CSRF,
                json={
                    "doc_id": doc_id,
                    "question": QUESTION,
                    "method": "lexical",
                    "run_id": OTHER_RUN_ID,
                },
            )
            assert busy_other.status_code == 409
            assert busy_other.json()["error"]["code"] == "workflow_busy"

            retry = client.post(
                "/api/v1/workflows",
                headers=CSRF,
                json={
                    "doc_id": doc_id,
                    "question": QUESTION,
                    "method": "lexical",
                    "run_id": RUN_ID,
                },
            )
            assert retry.status_code == 202
            assert retry.json()["run_id"] == RUN_ID
            assert retry.json()["status"] == "analyzing"

            conflict = client.post(
                "/api/v1/workflows",
                headers=CSRF,
                json={
                    "doc_id": doc_id,
                    "question": "A different question?",
                    "method": "lexical",
                    "run_id": RUN_ID,
                },
            )
            assert conflict.status_code == 409
            assert conflict.json()["error"]["code"] == "run_conflict"

            release.set()
            done = _wait_status(client, RUN_ID, {"needs_review"})
            assert done["status"] == "needs_review"
            assert len(state["calls"]) == 1

            terminal_retry = client.post(
                "/api/v1/workflows",
                headers=CSRF,
                json={
                    "doc_id": doc_id,
                    "question": QUESTION,
                    "method": "lexical",
                    "run_id": RUN_ID,
                },
            )
            assert terminal_retry.status_code == 202
            assert terminal_retry.json()["status"] == "needs_review"
            assert len(state["calls"]) == 1
            _wait_active_clear(app)
            assert app.state.tasks.active_run_id is None
    finally:
        release.set()


def test_workflow_cancellation_persists_interrupted_state(tmp_path: Path) -> None:
    release = threading.Event()
    app, state, doc_id, draft = _build_app(tmp_path, release=release)
    state["responses"].append(draft)
    timer = threading.Timer(0.05, release.set)
    try:
        with TestClient(app, base_url=BASE_URL) as client:
            created = client.post(
                "/api/v1/workflows",
                headers=CSRF,
                json={
                    "doc_id": doc_id,
                    "question": QUESTION,
                    "method": "lexical",
                    "run_id": RUN_ID,
                },
            )
            assert created.status_code == 202
            _wait_status(client, RUN_ID, {"analyzing"})
            timer.start()
    finally:
        release.set()
        timer.cancel()

    resumed_app = create_app(_settings(tmp_path), service=LexGroundService(_settings(tmp_path)))
    with TestClient(resumed_app, base_url=BASE_URL) as client:
        resumed = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={
                "doc_id": doc_id,
                "question": QUESTION,
                "method": "lexical",
                "run_id": RUN_ID,
            },
        )
        assert resumed.status_code == 202
        failed = _wait_status(client, RUN_ID, {"failed"})
        assert failed["error_code"] == "analysis_interrupted"
        no_model = client.get(f"/api/v1/workflows/{RUN_ID}")
        assert no_model.status_code == 200


def test_workflow_task_logs_escaped_exception_content_free(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def failing_factory() -> Any:
        raise RuntimeError("SECRET_DOCUMENT_TEXT_SHOULD_NOT_BE_LOGGED")

    async def run_task() -> None:
        manager = WorkflowTaskManager()
        manager.start(RUN_ID, failing_factory)
        await manager.wait_for(RUN_ID, timeout=2.0)
        await manager.shutdown()

    with caplog.at_level("WARNING", logger="lexground.api.tasks"):
        asyncio.run(run_task())
    assert f"run_id={RUN_ID}" in caplog.text
    assert "error_type=RuntimeError" in caplog.text
    assert "SECRET_DOCUMENT_TEXT_SHOULD_NOT_BE_LOGGED" not in caplog.text


def test_workflow_endpoint_validation_errors(tmp_path: Path) -> None:
    app, _, doc_id, _ = _build_app(tmp_path)
    missing_run = "run_" + "c" * 32
    with TestClient(app, base_url=BASE_URL) as client:
        bad_doc = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={"doc_id": "bad", "question": QUESTION, "method": "lexical"},
        )
        bad_question = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={"doc_id": doc_id, "question": "  ", "method": "lexical"},
        )
        bad_method = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={"doc_id": doc_id, "question": QUESTION, "method": "fuzzy"},
        )
        bad_run_id = client.post(
            "/api/v1/workflows",
            headers=CSRF,
            json={
                "doc_id": doc_id,
                "question": QUESTION,
                "method": "lexical",
                "run_id": "bad-run",
            },
        )
        missing = client.get(f"/api/v1/workflows/{missing_run}")
        invalid_id = client.get("/api/v1/workflows/not-a-run")
        review_extra = client.post(
            f"/api/v1/workflows/{missing_run}/review",
            headers=CSRF,
            json={
                "reviewer": "Reviewer One",
                "decision": "approve",
                "draft_sha256": "0" * 64,
                "secret_marker": "SHOULD_NOT_LEAK",
            },
        )
    assert bad_doc.status_code == 400
    assert bad_doc.json()["error"]["code"] == "invalid_document_id"
    assert bad_question.status_code == 400
    assert bad_question.json()["error"]["code"] == "invalid_question"
    assert bad_method.status_code == 400
    assert bad_method.json()["error"]["code"] == "invalid_method"
    assert bad_run_id.status_code == 400
    assert bad_run_id.json()["error"]["code"] == "invalid_run_id"
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "run_not_found"
    assert invalid_id.status_code == 400
    assert invalid_id.json()["error"]["code"] == "invalid_run_id"
    assert review_extra.status_code == 422
    assert review_extra.json()["error"]["code"] == "validation_error"
    assert "SHOULD_NOT_LEAK" not in review_extra.text
