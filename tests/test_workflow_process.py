"""Cross-process acceptance for workflow interruption, locking and audit replay."""

from __future__ import annotations

import json
import os
import selectors
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from tests.test_workflow import QUESTION, configured

pytestmark = pytest.mark.integration
_BOOT = """
import asyncio
import sys
from pathlib import Path
from lexground.analyze.provider import FakeFindingModel
from lexground.config import Settings
from lexground.service import LexGroundService
from lexground.workflow import ReviewInput, WorkflowService
settings = Settings(data_dir=Path(sys.argv[1]), generation_model='fixture')
"""

_DURING_ANALYSIS = (
    _BOOT
    + """
class WaitingModel(FakeFindingModel):
    def generate(self, **kwargs):
        print('model entered', flush=True)
        sys.stdin.buffer.read(1)
        raise AssertionError('This test process should be stopped by the parent')

fake = WaitingModel(model='fixture', responses=[])
analysis = LexGroundService(settings, generation_provider_factory=lambda _: fake)
workflow = WorkflowService(settings, analysis_service=analysis)
asyncio.run(workflow.start(sys.argv[2], sys.argv[3], method='lexical', run_id=sys.argv[4]))
"""
)

_AFTER_DECISION = (
    _BOOT
    + """
workflow = WorkflowService(settings)
original = workflow.store.review

def wait_after_review(run_id, decision):
    original(run_id, decision)
    print('decision committed', flush=True)
    sys.stdin.buffer.read(1)
    raise AssertionError('This test process should be stopped by the parent')

workflow.store.review = wait_after_review
asyncio.run(workflow.review(sys.argv[2], ReviewInput(
    reviewer='Test reviewer',
    decision='approve',
    draft_sha256=sys.argv[3],
)))
"""
)


def _cli(store: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", "-m", "lexground", *args],
        env={"PATH": os.defpath, "LEXGROUND_DATA_DIR": str(store)},
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def _result(store: Path, *args: str, expected: int = 0) -> dict[str, Any]:
    command = _cli(store, *args)
    assert command.returncode == expected, command.stderr
    value: dict[str, Any] = json.loads(command.stdout or command.stderr)
    return value


@contextmanager
def _at_barrier(source: str, marker: bytes, store: Path, *args: str) -> Iterator[None]:
    with subprocess.Popen(
        [sys.executable, "-I", "-u", "-c", source, str(store), *args],
        env={"PATH": os.defpath},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            assert child.stdout is not None
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                assert selector.select(20), "Child process did not reach its test barrier"
                assert child.stdout.readline().strip() == marker
            yield
        finally:
            child.kill()
            child.wait(timeout=5)


def test_killed_analysis_can_be_recovered_without_calling_the_model_again(tmp_path: Path) -> None:
    _, doc_id, _ = configured(tmp_path)
    store = tmp_path / "store"
    run_id = "run_" + 32 * "a"
    with _at_barrier(_DURING_ANALYSIS, b"model entered", store, doc_id, QUESTION, run_id):
        assert _result(store, "run-status", run_id)["status"] == "analyzing"

    recovered = _result(
        store,
        "run",
        doc_id,
        "--question",
        QUESTION,
        "--method",
        "lexical",
        "--run-id",
        run_id,
        expected=1,
    )
    assert recovered["status"] == "failed"
    assert recovered["error_code"] == "analysis_interrupted"
    assert recovered["analysis"] is None
    assert _result(store, "finalize", run_id, expected=1)["error"]["code"] == "approval_required"


def test_competing_review_and_crash_after_decision_preserve_the_approval(tmp_path: Path) -> None:
    import asyncio

    workflow, doc_id, _ = configured(tmp_path)
    draft = asyncio.run(workflow.start(doc_id, QUESTION))
    assert draft.draft_sha256
    store = tmp_path / "store"
    approval = (
        "review",
        draft.run_id,
        "--reviewer",
        "Test reviewer",
        "--draft-sha256",
        draft.draft_sha256,
        "--decision",
        "approve",
    )
    rejection = (
        "review",
        draft.run_id,
        "--reviewer",
        "Other reviewer",
        "--draft-sha256",
        draft.draft_sha256,
        "--decision",
        "reject",
    )
    with _at_barrier(
        _AFTER_DECISION, b"decision committed", store, draft.run_id, draft.draft_sha256
    ):
        assert _result(store, *rejection, expected=1)["error"]["code"] == "workflow_busy"
        saved = _result(store, "run-status", draft.run_id)
        assert saved["status"] == "approved"

    assert _result(store, *approval) == saved
    assert _result(store, *rejection, expected=1)["error"]["code"] == "review_conflict"
    final = _result(store, "finalize", draft.run_id)
    assert final["status"] == "finalized"
    assert final["review"] == saved["review"]
    assert final["draft_sha256"] == draft.draft_sha256
    with sqlite3.connect(store / "workflow" / "runs.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM review_decisions").fetchone() == (1,)
