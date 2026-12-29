"""Offline tests for the bundled synthetic-document demo flow."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from tools import demo

DOC_ID = "doc_" + "a" * 64
RUN_ID = "run_" + "b" * 32
DRAFT = "c" * 64


def _completed(
    args: list[str], returncode: int = 0, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr=stderr)


def test_demo_runs_ingest_gate_review_and_finalize(tmp_path: Path) -> None:
    (tmp_path / "evals" / "datasets" / "corpus_v1" / "pdfs").mkdir(parents=True)
    (tmp_path / "evals" / "datasets" / "corpus_v1" / "pdfs" / "nda_01.pdf").write_bytes(
        b"%PDF-1.7\n"
    )
    calls: list[list[str]] = []

    def runner(args: list[str], env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
        assert cwd == tmp_path
        assert env["LEXGROUND_GENERATION_MODEL"] == "synthetic-model"
        calls.append(args)
        if args[0] == "ingest":
            return _completed(args, stdout=json.dumps({"doc_id": DOC_ID}))
        if args[0] == "run":
            return _completed(
                args,
                stdout=json.dumps(
                    {"status": "needs_review", "run_id": RUN_ID, "draft_sha256": DRAFT}
                ),
            )
        if args[0] == "finalize" and len(calls) == 3:
            error = json.dumps({"error": {"code": "approval_required"}})
            return _completed(args, returncode=1, stderr=error)
        if args[0] == "review":
            return _completed(args, stdout=json.dumps({"status": "approved"}))
        if args[0] == "finalize":
            return _completed(args, stdout=json.dumps({"status": "finalized"}))
        raise AssertionError(f"unexpected command: {args}")

    summary = demo.run_demo(
        tmp_path,
        "synthetic-model",
        {"LEXGROUND_GENERATION_MODEL": "synthetic-model"},
        runner=runner,
    )
    assert summary["status"] == "finalized"
    assert summary["doc_id"] == DOC_ID
    assert summary["pre_approval_finalize_blocked"] is True
    assert [call[0] for call in calls] == ["ingest", "run", "finalize", "review", "finalize"]
    assert calls[2] == ["finalize", RUN_ID]
    assert "--draft-sha256" in calls[3]
    assert calls[3][calls[3].index("--draft-sha256") + 1] == DRAFT


def test_demo_fails_if_pre_approval_finalize_succeeds(tmp_path: Path) -> None:
    (tmp_path / "evals" / "datasets" / "corpus_v1" / "pdfs").mkdir(parents=True)
    (tmp_path / "evals" / "datasets" / "corpus_v1" / "pdfs" / "nda_01.pdf").write_bytes(
        b"%PDF-1.7\n"
    )

    def runner(args: list[str], env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
        if args[0] == "ingest":
            return _completed(args, stdout=json.dumps({"doc_id": DOC_ID}))
        if args[0] == "run":
            return _completed(
                args,
                stdout=json.dumps(
                    {"status": "needs_review", "run_id": RUN_ID, "draft_sha256": DRAFT}
                ),
            )
        return _completed(args, stdout=json.dumps({"status": "finalized"}))

    with pytest.raises(demo.DemoError, match="gate"):
        demo.run_demo(tmp_path, "synthetic-model", {}, runner=runner)


def test_demo_requires_explicit_generation_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("LEXGROUND_GENERATION_MODEL", raising=False)
    assert demo.main([], root=tmp_path) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"]["code"] == "invalid_configuration"


def test_demo_main_prints_json_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: dict[str, object] = {}

    def fake_run_demo(
        root: Path,
        model: str,
        env: dict[str, str],
        *,
        question: str,
        reviewer: str,
    ) -> dict[str, object]:
        captured.update(
            {
                "root": root,
                "model": model,
                "data_dir": env["LEXGROUND_DATA_DIR"],
                "question": question,
                "reviewer": reviewer,
            }
        )
        return {
            "status": "finalized",
            "model": model,
            "run_id": RUN_ID,
            "pre_approval_finalize_blocked": True,
        }

    monkeypatch.setattr(demo, "run_demo", fake_run_demo)
    data_dir = tmp_path / "demo-data"
    assert (
        demo.main(
            ["--model", "synthetic-model", "--data-dir", str(data_dir)],
            root=tmp_path,
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "finalized"
    assert captured["model"] == "synthetic-model"
    assert captured["data_dir"] == str(data_dir)
    assert captured["reviewer"] == "Local demo reviewer"
