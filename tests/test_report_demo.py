"""Offline tests for the checked-in reproducible demo report tooling."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from tools import demo, report_demo
from tools.eval_analysis import source_fingerprint

from lexground.models import DocumentMetadata, IngestedDocument, Page, ParserInfo
from lexground.workflow_models import RunView

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = report_demo.DEFAULT_OUTPUT
REPORT_SHA256 = "4803c9d6e34105f255702977f15fc7535d3161e0a69fe553fa5ae51fbccdcea1"
R7_PUBLIC_REPORT_SHA256 = "ae803aa7ac4f6ffb17a147ccb58da8b98381559f1e5db76758094f5fd16eb19b"
PDF_SHA256 = "1aa4349aeb4394fa6761f43fce091888ef0c50cbbf94fcc492c267e633041b06"
MODEL_DIGEST = "f38aa0c53da5f8c49d08c43a99df24ff53167fe68e24664a7777288e7656fdfe"
RUN_ID = "run_3e56c96248de4b6799292d9d602b6d52"


def _report() -> dict[str, Any]:
    payload = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _completed(
    args: list[str], stdout: str = "", stderr: str = "", returncode: int = 0
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr=stderr)


def test_public_historical_demo_is_frozen() -> None:
    original = REPORT_PATH.with_name("r7_demo.json")
    assert _sha256(original) == R7_PUBLIC_REPORT_SHA256
    report_demo.validate_report(json.loads(original.read_bytes()))


def test_checked_in_demo_report_is_frozen_and_valid() -> None:
    assert _sha256(REPORT_PATH) == REPORT_SHA256
    report = _report()
    assert report_demo.report_errors(report, root=ROOT) == []
    report_demo.validate_report(report, root=ROOT)
    assert report["source_fingerprint"] == source_fingerprint()

    assert report["schema_version"] == "lexground.demo_report.v1"
    assert report["report"] == "v0_1_1_demo"
    assert report["git"]["commit"].startswith("ce452d5")
    assert report["git"]["dirty"] is True
    assert report["environment"]["method"] == "lexical"
    assert report["environment"]["pdf_sandbox_mode"] == "required"
    assert report["environment"]["docker_sandbox_runtime_observed"] is True
    assert any("Docker" in item for item in report["limitations"])
    assert report["model"]["requested"] == "gpt-oss:20b"
    assert report["model"]["observed"] == "gpt-oss:20b"
    assert report["model"]["digest"] == MODEL_DIGEST
    assert report["workflow"]["run_id"] == RUN_ID
    assert report["workflow"]["statuses"] == {
        "initial": "needs_review",
        "after_review": "approved",
        "final": "finalized",
    }
    assert report["workflow"]["pre_approval_finalize"]["exit_code"] == 1
    assert report["workflow"]["pre_approval_finalize"]["error"]["code"] == "approval_required"
    assert report["workflow"]["review"]["reviewer"] == "Local demo reviewer"
    assert report["workflow"]["review"]["decision"] == "approve"
    assert report["result"]["analysis_status"] == "answered"
    assert report["result"]["claim_count"] == 1
    assert report["result"]["rejected_claim_count"] == 0
    assert report["result"]["verification"]["total_citations"] == 1
    assert report["result"]["verification"]["verified_citations"] == 1
    assert len(report["result"]["citations"]) == 1
    citation = report["result"]["citations"][0]
    assert citation["verified"] is True
    assert citation["page_no"] == 5
    assert citation["status"] == "normalized_match"

    inputs = report["inputs"]
    assert inputs["uv_lock_sha256"] == _sha256(ROOT / "uv.lock")
    assert inputs["pyproject_sha256"] == _sha256(ROOT / "pyproject.toml")
    assert inputs["web_pnpm_lock_sha256"] == _sha256(ROOT / "web" / "pnpm-lock.yaml")
    assert inputs["web_package_sha256"] == _sha256(ROOT / "web" / "package.json")
    assert inputs["web_workspace_sha256"] == _sha256(ROOT / "web" / "pnpm-workspace.yaml")
    assert inputs["corpus_manifest"]["sha256"] == _sha256(
        ROOT / "evals" / "datasets" / "corpus_v1" / "manifest.json"
    )
    assert inputs["document"]["sha256"] == PDF_SHA256
    assert inputs["document"]["sha256"] == _sha256(ROOT / demo.DEMO_PDF)
    assert inputs["document"]["doc_id"] == f"doc_{PDF_SHA256}"


def test_demo_report_rejects_tampering_and_unsafe_claims() -> None:
    base = _report()

    wrong_doc = copy.deepcopy(base)
    wrong_doc["inputs"]["document"]["sha256"] = "0" * 64
    errors = report_demo.report_errors(wrong_doc)
    assert any("doc_id" in error or "sha256" in error for error in errors)

    wrong_gate = copy.deepcopy(base)
    wrong_gate["workflow"]["pre_approval_finalize"]["error"]["code"] = "invalid_run_id"
    assert report_demo.report_errors(wrong_gate) != []

    wrong_reviewer = copy.deepcopy(base)
    wrong_reviewer["workflow"]["review"]["decision"] = "reject"
    assert report_demo.report_errors(wrong_reviewer) != []

    wrong_status = copy.deepcopy(base)
    wrong_status["workflow"]["finalized_run"]["status"] = "approved"
    assert report_demo.report_errors(wrong_status) != []

    wrong_model = copy.deepcopy(base)
    wrong_model["model"]["digest"] = "f" * 64
    assert report_demo.report_errors(wrong_model) != []

    wrong_answer = copy.deepcopy(base)
    wrong_answer["result"]["answer"] = "A fabricated answer."
    assert report_demo.report_errors(wrong_answer) != []

    verified_claim = copy.deepcopy(base)
    verified_claim["result"]["citations"][0]["verified"] = False
    assert report_demo.report_errors(verified_claim) != []

    historical = json.loads(REPORT_PATH.with_name("r7_demo.json").read_bytes())
    docker_claim = copy.deepcopy(historical)
    docker_claim["environment"]["docker_sandbox_runtime_observed"] = True
    assert report_demo.report_errors(docker_claim) != []

    required_unobserved = copy.deepcopy(base)
    required_unobserved["environment"]["pdf_sandbox_mode"] = "required"
    required_unobserved["environment"]["docker_sandbox_runtime_observed"] = False
    errors = report_demo.report_errors(required_unobserved)
    assert any("required mode must record Docker" in error for error in errors)

    missing_process_only_limit = copy.deepcopy(historical)
    missing_process_only_limit["limitations"] = ["Model outputs are not deterministic."]
    errors = report_demo.report_errors(missing_process_only_limit)
    assert any("process-only limitations" in error for error in errors)

    wrong_required_limit = copy.deepcopy(historical)
    wrong_required_limit["environment"]["pdf_sandbox_mode"] = "required"
    wrong_required_limit["environment"]["docker_sandbox_runtime_observed"] = True
    errors = report_demo.report_errors(wrong_required_limit)
    assert any("required-mode limitations" in error for error in errors)

    wrong_hash = copy.deepcopy(base)
    wrong_hash["inputs"]["uv_lock_sha256"] = "0" * 64
    errors = report_demo.report_errors(wrong_hash, root=ROOT)
    assert any("current input hash differs" in error for error in errors)
    with pytest.raises(report_demo.DemoReportError):
        report_demo.validate_report(wrong_hash, root=ROOT)


def _fake_ingest_document() -> IngestedDocument:
    pdf = (ROOT / demo.DEMO_PDF).read_bytes()
    sha256 = hashlib.sha256(pdf).hexdigest()
    text = "Synthetic sample text for offline demo report tests."
    return IngestedDocument(
        doc_id=f"doc_{sha256}",
        sha256=sha256,
        page_count=1,
        parser=ParserInfo(name="pypdfium2", version="test"),
        metadata=DocumentMetadata(
            original_filename="nda_01.pdf",
            file_size_bytes=len(pdf),
        ),
        pages=[Page(page_no=1, text=text, char_start=0, char_end=len(text))],
        text=text,
        ingested_at=datetime(2026, 12, 26, tzinfo=UTC),
    )


def _workflow_payloads() -> tuple[IngestedDocument, RunView, RunView, RunView]:
    report = _report()
    finalized = RunView.model_validate(report["workflow"]["finalized_run"])
    finalized_json = finalized.model_dump(mode="json")
    initial = RunView.model_validate(
        {
            **finalized_json,
            "status": "needs_review",
            "review": None,
            "finalized_at": None,
        }
    )
    reviewed = RunView.model_validate(
        {
            **finalized_json,
            "status": "approved",
            "finalized_at": None,
        }
    )
    return _fake_ingest_document(), initial, reviewed, finalized


def _fake_runner(
    ingest: IngestedDocument, initial: RunView, reviewed: RunView, finalized: RunView
) -> demo.Runner:
    calls: list[list[str]] = []

    def runner(args: list[str], env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
        assert env["LEXGROUND_GENERATION_MODEL"] == "gpt-oss:20b"
        assert cwd == ROOT
        calls.append(args)
        if args[0] == "ingest":
            return _completed(args, stdout=ingest.model_dump_json())
        if args[0] == "run":
            return _completed(args, stdout=initial.model_dump_json())
        if args[0] == "finalize" and len(calls) == 3:
            error = json.dumps(
                {
                    "error": {
                        "code": "approval_required",
                        "message": "Only an approved draft can be finalized.",
                    }
                }
            )
            return _completed(args, returncode=1, stderr=error)
        if args[0] == "review":
            return _completed(args, stdout=reviewed.model_dump_json())
        if args[0] == "finalize":
            return _completed(args, stdout=finalized.model_dump_json())
        raise AssertionError(f"unexpected command: {args}")

    return runner


def test_capture_and_build_report_offline_without_model_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ingest, initial, reviewed, finalized = _workflow_payloads()
    git_state = {
        "commit": "9690144feb94131a1cd89b78172fae68cc37c2a7",
        "branch": "main",
        "dirty": True,
    }
    monkeypatch.setattr(report_demo, "_git_state", lambda root: dict(git_state))
    capture = report_demo.capture_demo(
        ROOT,
        "gpt-oss:20b",
        {"LEXGROUND_GENERATION_MODEL": "gpt-oss:20b"},
        runner=_fake_runner(ingest, initial, reviewed, finalized),
    )
    assert capture.initial_run.status == "needs_review"
    assert capture.reviewed_run.status == "approved"
    assert capture.finalized_run.status == "finalized"
    assert capture.blocked_exit_code == 1
    assert capture.blocked_error.error.code == "approval_required"

    built = report_demo.build_report(
        capture,
        root=ROOT,
        model="gpt-oss:20b",
        question=demo.DEFAULT_QUESTION,
        reviewer=demo.DEFAULT_REVIEWER,
        command="python -m tools.report_demo --model gpt-oss:20b",
        sandbox_mode="process-only",
        docker_sandbox_runtime_observed=False,
        generated_at=datetime(2026, 12, 26, 15, 0, tzinfo=UTC),
    )
    assert report_demo.report_errors(built, root=ROOT) == []
    assert built["generated_at"] == "2026-12-26T15:00:00+00:00"
    assert built["git"] == git_state
    assert built["workflow"]["run_id"] == RUN_ID

    with pytest.raises(report_demo.DemoReportError, match="Docker"):
        report_demo.build_report(
            capture,
            root=ROOT,
            model="gpt-oss:20b",
            question=demo.DEFAULT_QUESTION,
            reviewer=demo.DEFAULT_REVIEWER,
            command="python -m tools.report_demo --model gpt-oss:20b",
            sandbox_mode="process-only",
            docker_sandbox_runtime_observed=True,
            generated_at=datetime(2026, 12, 26, 15, 0, tzinfo=UTC),
        )


def test_git_state_fails_closed_without_git_metadata(tmp_path: Path) -> None:
    with pytest.raises(report_demo.DemoReportError, match="Git metadata"):
        report_demo._git_state(tmp_path)


def test_capture_demo_rejects_bad_gate_and_incomplete_payloads() -> None:
    ingest, initial, reviewed, finalized = _workflow_payloads()

    def wrong_exit_runner(
        args: list[str], env: dict[str, str], cwd: Path
    ) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[0] == "ingest":
            return _completed(args, stdout=ingest.model_dump_json())
        if args[0] == "run":
            return _completed(args, stdout=initial.model_dump_json())
        if args[0] == "finalize" and len(calls) == 3:
            error = json.dumps({"error": {"code": "approval_required", "message": "Blocked."}})
            return _completed(args, returncode=2, stderr=error)
        if args[0] == "review":
            return _completed(args, stdout=reviewed.model_dump_json())
        return _completed(args, stdout=finalized.model_dump_json())

    calls: list[list[str]] = []
    with pytest.raises(report_demo.DemoReportError, match="exit code 1"):
        report_demo.capture_demo(
            ROOT,
            "gpt-3",
            {"LEXGROUND_GENERATION_MODEL": "gpt-3"},
            runner=wrong_exit_runner,
        )

    incomplete = RunView.model_validate(
        {**finalized.model_dump(mode="json"), "analysis": None, "review": None}
    )

    def incomplete_runner(
        args: list[str], env: dict[str, str], cwd: Path
    ) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[0] == "ingest":
            return _completed(args, stdout=ingest.model_dump_json())
        if args[0] == "run":
            return _completed(args, stdout=initial.model_dump_json())
        if args[0] == "finalize" and len(calls) == 3:
            error = json.dumps({"error": {"code": "approval_required", "message": "Blocked."}})
            return _completed(args, returncode=1, stderr=error)
        if args[0] == "review":
            return _completed(args, stdout=reviewed.model_dump_json())
        return _completed(args, stdout=incomplete.model_dump_json())

    calls.clear()
    with pytest.raises(report_demo.DemoReportError, match="analysis"):
        report_demo.capture_demo(
            ROOT,
            "gpt-oss:20b",
            {"LEXGROUND_GENERATION_MODEL": "gpt-oss:20b"},
            runner=incomplete_runner,
        )


def test_demo_report_main_requires_model_and_writes_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("LEXGROUND_GENERATION_MODEL", raising=False)
    assert report_demo.main([], root=tmp_path) == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"]["code"] == "invalid_configuration"

    captured: dict[str, object] = {}

    def fake_run_report(
        root: Path,
        model: str,
        env: dict[str, str],
        *,
        output: Path,
        question: str,
        reviewer: str,
        command: str,
    ) -> tuple[dict[str, Any], str]:
        captured.update(
            {
                "root": root,
                "model": model,
                "data_dir": env["LEXGROUND_DATA_DIR"],
                "output": output,
                "question": question,
                "reviewer": reviewer,
                "command": command,
            }
        )
        return (
            {
                "workflow": {"run_id": RUN_ID},
                "result": {"verification": {"verified_citations": 1}},
            },
            "a" * 64,
        )

    monkeypatch.setattr(report_demo, "run_report", fake_run_report)
    data_dir = tmp_path / "report-data"
    output = tmp_path / "report.json"
    assert (
        report_demo.main(
            [
                "--model",
                "gpt-oss:20b",
                "--data-dir",
                str(data_dir),
                "--output",
                str(output),
            ],
            root=tmp_path,
        )
        == 0
    )
    summary = json.loads(capsys.readouterr().out)
    assert summary["status"] == "passed"
    assert summary["run_id"] == RUN_ID
    assert summary["verified_citations"] == 1
    assert summary["report_sha256"] == "a" * 64
    assert captured["data_dir"] == str(data_dir)
    assert captured["model"] == "gpt-oss:20b"
    assert captured["output"] == output
    assert "--model gpt-oss:20b" in str(captured["command"])


def test_write_report_is_atomic_and_round_trips(tmp_path: Path) -> None:
    report = _report()
    output = tmp_path / "nested" / "demo.json"
    digest = report_demo.write_report(report, output)
    assert digest == hashlib.sha256(output.read_bytes()).hexdigest()
    assert json.loads(output.read_text(encoding="utf-8")) == report
    assert not output.with_name(output.name + ".tmp").exists()
