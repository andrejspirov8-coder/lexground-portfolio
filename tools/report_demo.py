"""Generate a checked-in reproducible demo report through the local approval flow."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from lexground.analyze.models import AnalysisStatus, sha256_json
from lexground.models import ErrorResponse, IngestedDocument
from lexground.retrieval_models import sha256_text
from lexground.workflow_models import RunView
from tools import demo
from tools.eval_analysis import source_fingerprint

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "evals" / "reports" / "demo" / "v0_1_1.json"
SCHEMA_VERSION = "lexground.demo_report.v1"
REPORT_NAME = "v0_1_1_demo"
SHA256_PATTERN = 64
CORPUS_MANIFEST = Path("evals") / "datasets" / "corpus_v1" / "manifest.json"
WEB_LOCKFILE = Path("web") / "pnpm-lock.yaml"
WEB_PACKAGE = Path("web") / "package.json"
WEB_WORKSPACE = Path("web") / "pnpm-workspace.yaml"


class DemoReportError(Exception):
    """A content-free failure raised while generating or validating a demo report."""


@dataclass(frozen=True)
class DemoCapture:
    """Validated command outputs captured from one bundled demo run."""

    summary: dict[str, object]
    ingest: IngestedDocument
    initial_run: RunView
    blocked_exit_code: int
    blocked_error: ErrorResponse
    reviewed_run: RunView
    finalized_run: RunView


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _default_runner(
    args: list[str], env: dict[str, str], cwd: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "lexground", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=demo.CLI_TIMEOUT_SECONDS,
        check=False,
    )


def _payload_model(model_type: type[Any], text: str, step: str) -> Any:
    try:
        return model_type.model_validate_json(text)
    except ValidationError as exc:
        raise DemoReportError(f"{step} returned an invalid payload.") from exc


def _blocked_error(result: subprocess.CompletedProcess[str]) -> ErrorResponse:
    lines = result.stderr.strip().splitlines()
    if not lines or result.returncode != 1:
        raise DemoReportError("Pre-approval finalize did not fail with exit code 1.")
    try:
        raw = json.loads(lines[-1])
    except ValueError as exc:
        raise DemoReportError("Pre-approval finalize error was not valid JSON.") from exc
    try:
        return ErrorResponse.model_validate(raw)
    except ValidationError as exc:
        raise DemoReportError("Pre-approval finalize returned an invalid error.") from exc


def capture_demo(
    root: Path,
    model: str,
    env: dict[str, str],
    *,
    question: str = demo.DEFAULT_QUESTION,
    reviewer: str = demo.DEFAULT_REVIEWER,
    runner: demo.Runner = _default_runner,
) -> DemoCapture:
    """Run the bundled demo with a recording runner and validate every capture."""
    records: list[tuple[list[str], subprocess.CompletedProcess[str]]] = []

    def recording_runner(
        args: list[str], call_env: dict[str, str], cwd: Path
    ) -> subprocess.CompletedProcess[str]:
        result = runner(args, call_env, cwd)
        records.append((list(args), result))
        return result

    summary = demo.run_demo(
        root,
        model,
        env,
        question=question,
        reviewer=reviewer,
        runner=recording_runner,
    )
    expected = ["ingest", "run", "finalize", "review", "finalize"]
    if len(records) != len(expected) or [item[0][0] for item in records] != expected:
        raise DemoReportError("Bundled demo did not execute the expected approval flow.")
    ingest_result = records[0][1]
    run_result = records[1][1]
    blocked_result = records[2][1]
    review_result = records[3][1]
    finalize_result = records[4][1]
    ingest = _payload_model(IngestedDocument, ingest_result.stdout, "ingest")
    initial_run = _payload_model(RunView, run_result.stdout, "run")
    blocked = _blocked_error(blocked_result)
    reviewed_run = _payload_model(RunView, review_result.stdout, "review")
    finalized_run = _payload_model(RunView, finalize_result.stdout, "finalize")
    if finalized_run.analysis is None:
        raise DemoReportError("The finalized demo run did not include an analysis.")
    if finalized_run.review is None:
        raise DemoReportError("The finalized demo run did not include a review record.")
    return DemoCapture(
        summary=summary,
        ingest=ingest,
        initial_run=initial_run,
        blocked_exit_code=blocked_result.returncode,
        blocked_error=blocked,
        reviewed_run=reviewed_run,
        finalized_run=finalized_run,
    )


def _git_state(root: Path) -> dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        ).stdout.strip()
        branch = subprocess.run(
            ["git", "-C", str(root), "branch", "--show-current"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise DemoReportError("Git metadata could not be read for the demo report.") from exc
    return {"commit": commit, "branch": branch, "dirty": bool(status)}


def _sandbox_environment(env: dict[str, str]) -> tuple[str, bool, list[str]]:
    mode = env.get("LEXGROUND_PDF_SANDBOX_MODE", "required").strip()
    if mode not in {"required", "process-only"}:
        raise DemoReportError("The PDF sandbox mode is not supported for a demo report.")
    # Required mode only succeeds when the Docker sandbox runs; process-only
    # mode never claims Docker runtime observation.
    observed = mode == "required"
    limitations = [
        "Single local synthetic-document demonstration run; not a benchmark or legal advice.",
        "Model outputs are not deterministic; rerunning may produce a different draft, "
        "run ID and timestamps.",
    ]
    if observed:
        limitations.append("Generated with the default required Docker PDF sandbox mode.")
    else:
        limitations.append(
            "Generated with LEXGROUND_PDF_SANDBOX_MODE=process-only on trusted synthetic data; "
            "the default Docker sandbox runtime was not observed in this report."
        )
    return mode, observed, limitations


def build_report(
    capture: DemoCapture,
    *,
    root: Path,
    model: str,
    question: str,
    reviewer: str,
    command: str,
    sandbox_mode: str,
    docker_sandbox_runtime_observed: bool,
    generated_at: datetime,
) -> dict[str, Any]:
    """Assemble one report payload from a validated demo capture."""
    pdf_path = root / demo.DEMO_PDF
    if not pdf_path.is_file():
        raise DemoReportError("The bundled synthetic demo PDF is missing.")
    pdf_sha256 = _sha256_file(pdf_path)
    if capture.ingest.sha256 != pdf_sha256:
        raise DemoReportError("The ingested demo document does not match the bundled PDF.")
    if capture.ingest.doc_id != f"doc_{pdf_sha256}":
        raise DemoReportError("The ingested demo document ID does not match the bundled PDF.")
    finalized = capture.finalized_run
    analysis = finalized.analysis
    review = finalized.review
    if analysis is None or review is None:
        raise DemoReportError("The finalized demo run is incomplete.")
    generation = analysis.generation
    if generation.model is None or generation.model_digest is None:
        raise DemoReportError("The demo generation did not record a model identity and digest.")
    if generation.status != "succeeded":
        raise DemoReportError("The demo generation did not succeed.")
    _mode, expected_observed, limitations = _sandbox_environment(
        {"LEXGROUND_PDF_SANDBOX_MODE": sandbox_mode}
    )
    if docker_sandbox_runtime_observed != expected_observed:
        raise DemoReportError("Docker sandbox runtime observation does not match the mode.")

    result = analysis
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "report": REPORT_NAME,
        "generated_at": generated_at.astimezone(UTC).isoformat(),
        "command": command,
        "platform": {
            "system": platform.system(),
            "machine": platform.machine(),
            "release": platform.release(),
            "python": platform.python_version(),
        },
        "git": _git_state(root),
        "source_fingerprint": source_fingerprint(),
        "inputs": {
            "document": {
                "path": demo.DEMO_PDF.as_posix(),
                "sha256": pdf_sha256,
                "size_bytes": pdf_path.stat().st_size,
                "doc_id": capture.ingest.doc_id,
                "page_count": capture.ingest.page_count,
                "parser": capture.ingest.parser.model_dump(mode="json"),
                "metadata": capture.ingest.metadata.model_dump(mode="json"),
            },
            "corpus_manifest": {
                "path": CORPUS_MANIFEST.as_posix(),
                "sha256": _sha256_file(root / CORPUS_MANIFEST),
            },
            "uv_lock_sha256": _sha256_file(root / "uv.lock"),
            "pyproject_sha256": _sha256_file(root / "pyproject.toml"),
            "web_pnpm_lock_sha256": _sha256_file(root / WEB_LOCKFILE),
            "web_package_sha256": _sha256_file(root / WEB_PACKAGE),
            "web_workspace_sha256": _sha256_file(root / WEB_WORKSPACE),
        },
        "environment": {
            "method": "lexical",
            "question": question,
            "reviewer": reviewer,
            "requested_model": model,
            "pdf_sandbox_mode": sandbox_mode,
            "docker_sandbox_runtime_observed": docker_sandbox_runtime_observed,
            "reproduce_command": (
                f"LEXGROUND_PDF_SANDBOX_MODE={shlex.quote(sandbox_mode)} "
                "uv run --offline python -m tools.report_demo "
                f"--model {shlex.quote(model)} "
                f"--question {shlex.quote(question)} "
                f"--reviewer {shlex.quote(reviewer)} "
                "--output <new-report-path>"
            ),
        },
        "model": {
            "requested": model,
            "observed": generation.model,
            "digest": generation.model_digest,
            "digest_kind": generation.model_digest_kind,
            "server_version": generation.server_version,
            "context_length": generation.context_length,
            "capabilities": generation.capabilities,
            "options": generation.options.model_dump(mode="json"),
            "prompt_version": generation.prompt_version,
            "prompt_sha256": generation.prompt_sha256,
            "schema_sha256": generation.schema_sha256,
        },
        "workflow": {
            "doc_id": finalized.doc_id,
            "run_id": finalized.run_id,
            "method": finalized.method,
            "question": question,
            "question_sha256": finalized.question_sha256,
            "reviewer": reviewer,
            "draft_sha256": finalized.draft_sha256,
            "statuses": {
                "initial": capture.initial_run.status,
                "after_review": capture.reviewed_run.status,
                "final": finalized.status,
            },
            "pre_approval_finalize": {
                "exit_code": capture.blocked_exit_code,
                "error": capture.blocked_error.error.model_dump(mode="json"),
            },
            "review": review.model_dump(mode="json"),
            "created_at": finalized.created_at.isoformat(),
            "finalized_at": (
                finalized.finalized_at.isoformat() if finalized.finalized_at is not None else None
            ),
            "finalized_run": finalized.model_dump(mode="json"),
        },
        "result": {
            "analysis_status": result.status.value,
            "answer": result.answer,
            "claim_count": len(result.claims),
            "rejected_claim_count": len(result.rejected_claims),
            "verification": result.verification.model_dump(mode="json"),
            "citations": [
                citation.model_dump(mode="json") for citation in result.verified_citations
            ],
        },
        "bundle_demo_summary": capture.summary,
        "limitations": limitations,
    }
    errors = report_errors(report, root=root)
    if errors:
        raise DemoReportError(f"Generated report failed validation: {errors[0]}")
    return report


def _valid_sha(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == SHA256_PATTERN
        and all(character in "0123456789abcdef" for character in value)
    )


def _mapping(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def report_errors(report: dict[str, Any], *, root: Path | None = None) -> list[str]:
    """Return content-free invariant findings for one demo report payload."""
    errors: list[str] = []
    if report.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version is not supported")
    if report.get("report") not in (REPORT_NAME, "r7_demo"):
        errors.append("report name is not supported")
    generated_at = report.get("generated_at")
    if not isinstance(generated_at, str):
        errors.append("generated_at is missing")
    else:
        try:
            parsed_generated_at = datetime.fromisoformat(generated_at)
        except ValueError:
            errors.append("generated_at is not a timestamp")
        else:
            if parsed_generated_at.tzinfo is None:
                errors.append("generated_at must include a timezone")
    if not isinstance(report.get("command"), str) or not report["command"]:
        errors.append("command is missing")

    platform_info = _mapping(report.get("platform"))
    for field in ("system", "machine", "python"):
        if not isinstance(platform_info.get(field), str) or not platform_info[field]:
            errors.append(f"platform.{field} is missing")

    git = _mapping(report.get("git"))
    if not isinstance(git.get("commit"), str) or len(git["commit"]) < 7:
        errors.append("git.commit is missing")
    if not isinstance(git.get("dirty"), bool):
        errors.append("git.dirty is missing")

    fingerprint = _mapping(report.get("source_fingerprint"))
    files = _mapping(fingerprint.get("files"))
    if not files or fingerprint.get("algorithm") != "sha256_canonical_json_path_hash_map":
        errors.append("source_fingerprint is incomplete")
    elif not _valid_sha(fingerprint.get("sha256")):
        errors.append("source_fingerprint hash is invalid")
    elif sha256_json(files) != fingerprint.get("sha256"):
        errors.append("source_fingerprint hash does not match its manifest")
    else:
        for required_file in (
            "pyproject.toml",
            "tools/demo.py",
            "tools/report_demo.py",
            "uv.lock",
        ):
            if not _valid_sha(files.get(required_file)):
                errors.append(f"source_fingerprint is missing {required_file}")

    inputs = _mapping(report.get("inputs"))
    document = _mapping(inputs.get("document"))
    if document.get("path") != demo.DEMO_PDF.as_posix():
        errors.append("inputs.document.path does not match the bundled demo")
    if not _valid_sha(document.get("sha256")):
        errors.append("inputs.document.sha256 is invalid")
    if document.get("doc_id") != f"doc_{document.get('sha256')}":
        errors.append("inputs.document.doc_id does not match its PDF hash")
    manifest = _mapping(inputs.get("corpus_manifest"))
    if manifest.get("path") != CORPUS_MANIFEST.as_posix():
        errors.append("inputs.corpus_manifest.path is invalid")
    if not _valid_sha(manifest.get("sha256")):
        errors.append("inputs.corpus_manifest.sha256 is invalid")
    for field in (
        "uv_lock_sha256",
        "pyproject_sha256",
        "web_pnpm_lock_sha256",
        "web_package_sha256",
        "web_workspace_sha256",
    ):
        if not _valid_sha(inputs.get(field)):
            errors.append(f"inputs.{field} is invalid")

    expected_hashes: dict[str, str] = {
        "inputs.document.sha256": str(document.get("sha256")),
        "inputs.corpus_manifest.sha256": str(manifest.get("sha256")),
        "inputs.uv_lock_sha256": str(inputs.get("uv_lock_sha256")),
        "inputs.pyproject_sha256": str(inputs.get("pyproject_sha256")),
        "inputs.web_pnpm_lock_sha256": str(inputs.get("web_pnpm_lock_sha256")),
        "inputs.web_package_sha256": str(inputs.get("web_package_sha256")),
        "inputs.web_workspace_sha256": str(inputs.get("web_workspace_sha256")),
    }
    if root is not None:
        current_paths = {
            "inputs.document.sha256": root / demo.DEMO_PDF,
            "inputs.corpus_manifest.sha256": root / CORPUS_MANIFEST,
            "inputs.uv_lock_sha256": root / "uv.lock",
            "inputs.pyproject_sha256": root / "pyproject.toml",
            "inputs.web_pnpm_lock_sha256": root / WEB_LOCKFILE,
            "inputs.web_package_sha256": root / WEB_PACKAGE,
            "inputs.web_workspace_sha256": root / WEB_WORKSPACE,
        }
        for field, path in current_paths.items():
            if not path.is_file():
                errors.append(f"current input is missing: {path.relative_to(root).as_posix()}")
            elif _sha256_file(path) != expected_hashes[field]:
                errors.append(f"current input hash differs from report: {path.name}")

    environment = _mapping(report.get("environment"))
    if environment.get("method") != "lexical":
        errors.append("environment.method must be lexical")
    for field in ("question", "reviewer", "requested_model"):
        if not isinstance(environment.get(field), str) or not environment[field]:
            errors.append(f"environment.{field} is missing")
    sandbox_mode = environment.get("pdf_sandbox_mode")
    if sandbox_mode not in {"required", "process-only"}:
        errors.append("environment.pdf_sandbox_mode is invalid")
    docker_observed = environment.get("docker_sandbox_runtime_observed")
    if not isinstance(docker_observed, bool):
        errors.append("environment.docker_sandbox_runtime_observed is invalid")
    elif sandbox_mode == "process-only" and docker_observed:
        errors.append("process-only mode cannot claim Docker sandbox runtime observation")
    elif sandbox_mode == "required" and not docker_observed:
        errors.append("required mode must record Docker sandbox runtime observation")
    reproduce_command = environment.get("reproduce_command")
    if not isinstance(reproduce_command, str) or "tools.report_demo" not in reproduce_command:
        errors.append("environment.reproduce_command is invalid")

    model = _mapping(report.get("model"))
    requested_model = environment.get("requested_model")
    if model.get("requested") != requested_model:
        errors.append("model.requested does not match environment.requested_model")
    observed_model = model.get("observed")
    if not isinstance(observed_model, str) or not observed_model:
        errors.append("model.observed is missing")
    digest = model.get("digest")
    if not _valid_sha(digest):
        errors.append("model.digest is invalid")
    for field in ("prompt_version", "prompt_sha256", "schema_sha256", "server_version"):
        if not isinstance(model.get(field), str) or not model[field]:
            errors.append(f"model.{field} is missing")
    if "options" not in model or not isinstance(model.get("options"), dict):
        errors.append("model.options is missing")

    workflow = _mapping(report.get("workflow"))
    run_id = workflow.get("run_id")
    if not isinstance(run_id, str) or not run_id.startswith("run_"):
        errors.append("workflow.run_id is invalid")
    if workflow.get("doc_id") != document.get("doc_id"):
        errors.append("workflow.doc_id does not match the input document")
    if workflow.get("method") != "lexical":
        errors.append("workflow.method must be lexical")
    if workflow.get("question") != environment.get("question"):
        errors.append("workflow.question does not match environment.question")
    if workflow.get("reviewer") != environment.get("reviewer"):
        errors.append("workflow.reviewer does not match environment.reviewer")
    question = workflow.get("question")
    if not isinstance(question, str) or workflow.get("question_sha256") != sha256_text(question):
        errors.append("workflow.question_sha256 does not match the question")
    draft_sha256 = workflow.get("draft_sha256")
    if not _valid_sha(draft_sha256):
        errors.append("workflow.draft_sha256 is invalid")
    statuses = _mapping(workflow.get("statuses"))
    if statuses != {
        "initial": "needs_review",
        "after_review": "approved",
        "final": "finalized",
    }:
        errors.append("workflow.statuses do not show the approval transition")
    gate = _mapping(workflow.get("pre_approval_finalize"))
    gate_error = _mapping(gate.get("error"))
    if gate.get("exit_code") != 1:
        errors.append("workflow.pre_approval_finalize.exit_code must be 1")
    if gate_error.get("code") != "approval_required":
        errors.append("workflow.pre_approval_finalize.error.code must be approval_required")
    if not isinstance(gate_error.get("message"), str) or not gate_error["message"]:
        errors.append("workflow.pre_approval_finalize.error.message is missing")
    if not isinstance(workflow.get("created_at"), str) or not workflow["created_at"]:
        errors.append("workflow.created_at is invalid")
    if not isinstance(workflow.get("finalized_at"), str) or not workflow["finalized_at"]:
        errors.append("workflow.finalized_at is invalid")

    try:
        finalized = RunView.model_validate(workflow.get("finalized_run"))
    except (ValidationError, TypeError):
        errors.append("workflow.finalized_run is invalid")
        return errors
    if finalized.status != "finalized" or finalized.error_code is not None:
        errors.append("workflow.finalized_run is not a clean finalized run")
    if finalized.run_id != run_id:
        errors.append("workflow.run_id does not match workflow.finalized_run.run_id")
    if finalized.doc_id != workflow.get("doc_id"):
        errors.append("workflow.doc_id does not match workflow.finalized_run.doc_id")
    if finalized.method != workflow.get("method"):
        errors.append("workflow.method does not match workflow.finalized_run.method")
    if finalized.draft_sha256 != draft_sha256:
        errors.append("workflow.draft_sha256 does not match workflow.finalized_run.draft_sha256")
    if finalized.question_sha256 != workflow.get("question_sha256"):
        errors.append("workflow.question_sha256 does not match workflow.finalized_run")
    if workflow.get("created_at") != finalized.created_at.isoformat():
        errors.append("workflow.created_at does not match workflow.finalized_run")
    if finalized.finalized_at is None:
        errors.append("workflow.finalized_run.finalized_at is missing")
    elif workflow.get("finalized_at") != finalized.finalized_at.isoformat():
        errors.append("workflow.finalized_at does not match workflow.finalized_run")
    review = finalized.review
    if review is None:
        errors.append("workflow.finalized_run.review is missing")
    else:
        if review.decision != "approve":
            errors.append("workflow review decision must be approve")
        if review.reviewer != workflow.get("reviewer"):
            errors.append("workflow.review.reviewer does not match workflow.reviewer")
        if review.draft_sha256 != draft_sha256:
            errors.append("workflow.review.draft_sha256 does not match workflow.draft_sha256")
        if workflow.get("review") != review.model_dump(mode="json"):
            errors.append("workflow.review does not match workflow.finalized_run.review")

    analysis = finalized.analysis
    if analysis is None:
        errors.append("workflow.finalized_run.analysis is missing")
        return errors
    if analysis.status is not AnalysisStatus.ANSWERED:
        errors.append("demo analysis must be answered with verified citations")
    if analysis.generation.status != "succeeded":
        errors.append("demo generation must have succeeded")
    if analysis.generation.model != model.get("observed"):
        errors.append("model.observed does not match finalized generation metadata")
    if analysis.generation.model_digest != digest:
        errors.append("model.digest does not match finalized generation metadata")
    if analysis.generation.server_version != model.get("server_version"):
        errors.append("model.server_version does not match finalized generation metadata")
    if analysis.generation.prompt_version != model.get("prompt_version"):
        errors.append("model.prompt_version does not match finalized generation metadata")
    if analysis.generation.prompt_sha256 != model.get("prompt_sha256"):
        errors.append("model.prompt_sha256 does not match finalized generation metadata")
    if analysis.generation.schema_sha256 != model.get("schema_sha256"):
        errors.append("model.schema_sha256 does not match finalized generation metadata")
    if analysis.generation.options.model_dump(mode="json") != model.get("options"):
        errors.append("model.options do not match finalized generation metadata")
    if analysis.doc_id != finalized.doc_id:
        errors.append("analysis.doc_id does not match workflow.finalized_run.doc_id")
    if analysis.question_sha256 != finalized.question_sha256:
        errors.append("analysis.question_sha256 does not match workflow.finalized_run")
    if analysis.verification.total_citations < 1:
        errors.append("demo verification must include at least one citation")
    if analysis.verification.verified_citations != analysis.verification.total_citations:
        errors.append("all demo citations must be deterministically verified")

    result = _mapping(report.get("result"))
    if result.get("analysis_status") != AnalysisStatus.ANSWERED.value:
        errors.append("result.analysis_status must be answered")
    if result.get("answer") != analysis.answer:
        errors.append("result.answer does not match finalized analysis")
    if result.get("claim_count") != len(analysis.claims):
        errors.append("result.claim_count does not match finalized analysis")
    if result.get("rejected_claim_count") != len(analysis.rejected_claims):
        errors.append("result.rejected_claim_count does not match finalized analysis")
    if result.get("verification") != analysis.verification.model_dump(mode="json"):
        errors.append("result.verification does not match finalized analysis")
    expected_citations = [
        citation.model_dump(mode="json") for citation in analysis.verified_citations
    ]
    if result.get("citations") != expected_citations:
        errors.append("result.citations does not match finalized analysis")
    verification_dump = [item.model_dump(mode="json") for item in analysis.verification_results]
    if expected_citations != verification_dump:
        errors.append("verified citations do not match verification results")

    summary = _mapping(report.get("bundle_demo_summary"))
    if summary.get("status") != "finalized":
        errors.append("bundle_demo_summary.status must be finalized")
    if summary.get("model") != requested_model:
        errors.append("bundle_demo_summary.model does not match requested model")
    if summary.get("doc_id") != document.get("doc_id"):
        errors.append("bundle_demo_summary.doc_id does not match the document")
    if summary.get("run_id") != run_id:
        errors.append("bundle_demo_summary.run_id does not match workflow.run_id")
    if summary.get("draft_sha256") != draft_sha256:
        errors.append("bundle_demo_summary.draft_sha256 does not match workflow.draft_sha256")
    if summary.get("pre_approval_finalize_blocked") is not True:
        errors.append("bundle_demo_summary did not confirm the approval gate")
    if summary.get("document") != demo.DEMO_PDF.as_posix():
        errors.append("bundle_demo_summary.document does not match the bundled demo")

    limitations = report.get("limitations")
    if (
        not isinstance(limitations, list)
        or not limitations
        or not all(isinstance(item, str) and item for item in limitations)
    ):
        errors.append("limitations must be a non-empty list of strings")
    elif sandbox_mode == "process-only" and not any(
        "Docker" in item and "not observed" in item for item in limitations
    ):
        errors.append("process-only limitations must state the Docker runtime was not observed")
    elif sandbox_mode == "required" and not any(
        "required Docker PDF sandbox mode" in item for item in limitations
    ):
        errors.append("required-mode limitations must state the required Docker PDF sandbox mode")

    # Guard against non-finite floats in JSON payloads.
    try:
        serialized = json.dumps(report, allow_nan=False)
    except (TypeError, ValueError):
        errors.append("report contains non-JSON values")
    else:
        if not serialized:
            errors.append("report is empty")
    return errors


def validate_report(report: dict[str, Any], *, root: Path | None = None) -> None:
    """Raise a content-free error when a report fails any invariant."""
    errors = report_errors(report, root=root)
    if errors:
        raise DemoReportError(f"Demo report failed validation: {errors[0]}")


def write_report(report: dict[str, Any], output: Path) -> str:
    """Write a report atomically and return the SHA-256 of the written bytes."""
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    temporary = output.with_name(output.name + ".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(output)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def run_report(
    root: Path,
    model: str,
    env: dict[str, str],
    *,
    output: Path,
    question: str = demo.DEFAULT_QUESTION,
    reviewer: str = demo.DEFAULT_REVIEWER,
    command: str,
    runner: demo.Runner = _default_runner,
) -> tuple[dict[str, Any], str]:
    """Run the demo, build/validate the report and write it atomically."""
    if not root.is_dir():
        raise DemoReportError("The repository root was not found.")
    sandbox_mode = env.get("LEXGROUND_PDF_SANDBOX_MODE", "required").strip()
    _mode, docker_observed, _limitations = _sandbox_environment(
        {"LEXGROUND_PDF_SANDBOX_MODE": sandbox_mode}
    )
    capture = capture_demo(
        root,
        model,
        env,
        question=question,
        reviewer=reviewer,
        runner=runner,
    )
    report = build_report(
        capture,
        root=root,
        model=model,
        question=question,
        reviewer=reviewer,
        command=command,
        sandbox_mode=sandbox_mode,
        docker_sandbox_runtime_observed=docker_observed,
        generated_at=datetime.now(UTC),
    )
    report_sha256 = write_report(report, output)
    return report, report_sha256


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        default=None,
        help="Installed local generation model tag (or set LEXGROUND_GENERATION_MODEL).",
    )
    parser.add_argument("--question", default=demo.DEFAULT_QUESTION)
    parser.add_argument("--reviewer", default=demo.DEFAULT_REVIEWER)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Keep demo data in this directory instead of a temporary directory.",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(arguments)
    model = args.model or os.environ.get("LEXGROUND_GENERATION_MODEL")
    if not model:
        print(
            '{"error":{"code":"invalid_configuration",'
            '"message":"Set LEXGROUND_GENERATION_MODEL or pass --model."}}',
            file=sys.stderr,
        )
        return 2
    output = args.output if args.output.is_absolute() else Path.cwd() / args.output
    command = f"python -m tools.report_demo {shlex.join(arguments)}"

    def execute(data_dir: Path) -> tuple[dict[str, Any], str]:
        env = os.environ.copy()
        env["LEXGROUND_DATA_DIR"] = str(data_dir)
        env["LEXGROUND_GENERATION_MODEL"] = model
        return run_report(
            root,
            model,
            env,
            output=output,
            question=args.question,
            reviewer=args.reviewer,
            command=command,
        )

    try:
        if args.data_dir is not None:
            data_dir = args.data_dir if args.data_dir.is_absolute() else Path.cwd() / args.data_dir
            report, report_sha256 = execute(data_dir)
        else:
            with tempfile.TemporaryDirectory(prefix="lexground-demo-report-") as temporary:
                report, report_sha256 = execute(Path(temporary))
    except (DemoReportError, demo.DemoError, OSError) as exc:
        message = (
            str(exc)
            if isinstance(exc, DemoReportError | demo.DemoError)
            else ("The demo report could not be generated.")
        )
        print(
            json.dumps(
                {"error": {"code": "demo_report_failed", "message": message}},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 1
    try:
        output_name = output.relative_to(root).as_posix()
    except ValueError:
        output_name = str(output)
    result = _mapping(report.get("result"))
    verification = _mapping(result.get("verification"))
    summary = {
        "status": "passed",
        "report": REPORT_NAME,
        "output": output_name,
        "report_sha256": report_sha256,
        "run_id": _mapping(report.get("workflow")).get("run_id"),
        "model": model,
        "verified_citations": verification.get("verified_citations"),
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
