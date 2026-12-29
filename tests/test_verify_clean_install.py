"""Tests for the automated clean-install walkthrough."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from tools import verify_clean_install as clean

IMAGE_ID = "sha256:" + "a" * 64
DOC_ID = "doc_" + "b" * 64


def _completed(
    args: list[str], returncode: int = 0, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr=stderr)


def test_clean_environment_isolates_runtime_settings(tmp_path: Path) -> None:
    base = {
        "PATH": "/usr/bin",
        "LEXGROUND_DATA_DIR": "/host/data",
        "LEXGROUND_PDF_SANDBOX_IMAGE_ID": IMAGE_ID,
        "LEXGROUND_PDF_DOCKER_SOCKET": "/tmp/docker.sock",
        "LEXGROUND_GENERATION_MODEL": "host-model",
        "UV_PROJECT_ENVIRONMENT": "/host/.venv",
    }
    env = clean.clean_environment(
        base,
        tmp_path,
        process_only=False,
        model="demo-model",
    )
    assert env["PATH"] == "/usr/bin"
    assert env["LEXGROUND_PDF_DOCKER_SOCKET"] == "/tmp/docker.sock"
    assert "LEXGROUND_PDF_SANDBOX_IMAGE_ID" not in env
    assert "UV_PROJECT_ENVIRONMENT" in env
    assert env["UV_PROJECT_ENVIRONMENT"] == str(tmp_path / ".venv")
    assert env["LEXGROUND_DATA_DIR"] == str(tmp_path / ".venv" / "clean-install-data")
    assert env["LEXGROUND_PDF_SANDBOX_MODE"] == "required"
    assert env["LEXGROUND_GENERATION_MODEL"] == "demo-model"


def test_clean_install_walkthrough_runs_every_phase(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        clean,
        "verify_repository",
        lambda root: {
            "status": "passed",
            "file_count": 152,
            "pdf_count": 21,
            "datasets": {
                name: {"files": 1, "pdfs": 1, "byte_identical": True}
                for name in ("corpus_v1", "golden", "analysis_v1")
            },
        },
    )

    def fake_copy(root: Path, destination: Path) -> list[str]:
        target = destination / "lexground"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("#!/bin/sh\n", encoding="utf-8")
        return ["lexground"]

    monkeypatch.setattr(clean, "copy_package", fake_copy)
    calls: list[list[str]] = []

    def runner(
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        capture_output: bool,
        text: bool,
        timeout: float,
        check: bool,
    ) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[:2] == ["uv", "sync"]:
            return _completed(args)
        if args[-1] == "config-check":
            return _completed(args, stdout="configuration ok: environment=development\n")
        if args[-1] == "pdf-sandbox-check":
            return _completed(
                args,
                stdout=json.dumps(
                    {
                        "mode": "required",
                        "sandbox_ready": True,
                        "backend": "docker",
                        "image_id": IMAGE_ID,
                        "image_architecture": "amd64",
                    }
                ),
            )
        if args[1] == "ingest":
            return _completed(
                args,
                stdout=json.dumps({"doc_id": DOC_ID, "page_count": 6}),
            )
        if args[1] == "demo":
            return _completed(
                args,
                stdout=json.dumps(
                    {
                        "status": "finalized",
                        "run_id": "run_" + "c" * 32,
                        "pre_approval_finalize_blocked": True,
                    }
                ),
            )
        if args[1:3] == ["-m", "pytest"]:
            return _completed(args, stdout="337 passed, 2 deselected in 1.00s\n")
        raise AssertionError(f"unexpected clean-install command: {args}")

    source_root = Path(__file__).resolve().parents[1]
    report = clean.run_clean_install(
        source_root,
        clean.CleanInstallOptions(model="synthetic-model"),
        runner=runner,
    )
    assert report["status"] == "passed"
    assert report["phases"]["sandbox"]["image_id"] == IMAGE_ID
    assert report["phases"]["ingest"]["doc_id"] == DOC_ID
    assert report["phases"]["demo"]["status"] == "passed"
    assert report["phases"]["tests"]["status"] == "passed"
    assert len(calls) == 6


def test_clean_install_reports_failed_phase(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        clean,
        "verify_repository",
        lambda root: {"status": "passed", "file_count": 1, "pdf_count": 0, "datasets": {}},
    )

    def fake_copy(root: Path, destination: Path) -> list[str]:
        target = destination / "lexground"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("#!/bin/sh\n", encoding="utf-8")
        return ["lexground"]

    monkeypatch.setattr(clean, "copy_package", fake_copy)

    def runner(
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        capture_output: bool,
        text: bool,
        timeout: float,
        check: bool,
    ) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["uv", "sync"]:
            return _completed(args)
        if args[-1] == "config-check":
            return _completed(args, stdout="configuration ok: environment=development\n")
        return _completed(args, stdout=json.dumps({"mode": "required", "sandbox_ready": False}))

    source_root = Path(__file__).resolve().parents[1]
    with pytest.raises(clean.CleanInstallError) as failed:
        clean.run_clean_install(
            source_root,
            clean.CleanInstallOptions(),
            runner=runner,
        )
    assert failed.value.phase == "sandbox"
