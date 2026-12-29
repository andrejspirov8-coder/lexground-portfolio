"""Automate the clean-install walkthrough in a fresh copy of the package."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from tools.verify_package_contents import copy_package, verify_repository

ROOT = Path(__file__).resolve().parents[1]
IMAGE_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
DOC_PATTERN = re.compile(r"^doc_[0-9a-f]{64}$")
PRESERVED_ENV = frozenset(
    {
        "LEXGROUND_PDF_DOCKER_SOCKET",
        "LEXGROUND_OLLAMA_HOST",
        "LEXGROUND_GENERATION_PROVIDER",
        "LEXGROUND_OMLX_HOST",
        "LEXGROUND_OMLX_MODEL_SHA256",
    }
)


@dataclass(frozen=True)
class CleanInstallOptions:
    model: str | None = None
    skip_tests: bool = False
    skip_docker: bool = False
    offline_sync: bool = False
    verbose: bool = False


class CleanInstallError(Exception):
    """A content-free clean-install phase failure."""

    def __init__(self, phase: str, message: str) -> None:
        super().__init__(message)
        self.phase = phase
        self.message = message


class CommandRunner(Protocol):
    def __call__(
        self,
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        capture_output: bool,
        text: bool,
        timeout: float,
        check: bool,
    ) -> subprocess.CompletedProcess[str]: ...


def _default_runner(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    capture_output: bool,
    text: bool,
    timeout: float,
    check: bool,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        capture_output=capture_output,
        text=text,
        timeout=timeout,
        check=check,
    )


def clean_environment(
    base: Mapping[str, str],
    clean_root: Path,
    *,
    process_only: bool,
    model: str | None,
) -> dict[str, str]:
    """Build an isolated environment for the temporary clean copy."""
    env = {
        key: value
        for key, value in base.items()
        if not key.upper().startswith("LEXGROUND_") or key in PRESERVED_ENV
    }
    env.pop("UV_PROJECT_ENVIRONMENT", None)
    env.pop("VIRTUAL_ENV", None)
    env["UV_PROJECT_ENVIRONMENT"] = str(clean_root / ".venv")
    env["LEXGROUND_DATA_DIR"] = str(clean_root / ".venv" / "clean-install-data")
    if process_only:
        env["LEXGROUND_PDF_SANDBOX_MODE"] = "process-only"
    else:
        env["LEXGROUND_PDF_SANDBOX_MODE"] = "required"
    if model is not None:
        env["LEXGROUND_GENERATION_MODEL"] = model
    return env


def _run(
    runner: CommandRunner,
    phase: str,
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: float,
    verbose: bool,
) -> subprocess.CompletedProcess[str]:
    if verbose:
        print(f"$ {' '.join(args)} (cwd={cwd})", file=sys.stderr)
    try:
        result = runner(
            args,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise CleanInstallError(phase, "Command could not be started or timed out.") from exc
    if verbose:
        if result.stdout:
            print(result.stdout, file=sys.stderr, end="")
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="")
    if result.returncode != 0:
        raise CleanInstallError(phase, f"Command exited with status {result.returncode}.")
    return result


def _json_output(result: subprocess.CompletedProcess[str], phase: str) -> dict[str, Any]:
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise CleanInstallError(phase, "Command did not return JSON.") from exc
    if not isinstance(payload, dict):
        raise CleanInstallError(phase, "Command returned an unexpected JSON shape.")
    return payload


def run_clean_install(
    root: Path,
    options: CleanInstallOptions,
    *,
    runner: CommandRunner = _default_runner,
) -> dict[str, Any]:
    """Copy intended files and verify setup, sandbox, ingest, demo and tests."""
    package = verify_repository(root)
    if package["status"] != "passed":
        raise CleanInstallError("package", "Package content verification failed.")
    with tempfile.TemporaryDirectory(prefix="lexground-clean-install-") as temporary:
        clean = Path(temporary)
        paths = copy_package(root, clean)
        env = clean_environment(
            os.environ,
            clean,
            process_only=options.skip_docker,
            model=options.model,
        )
        phases: dict[str, Any] = {}

        sync_args = ["uv", "sync", "--locked", "--no-progress"]
        if options.offline_sync:
            sync_args.append("--offline")
        try:
            _run(
                runner,
                "sync",
                sync_args,
                cwd=clean,
                env=env,
                timeout=300,
                verbose=options.verbose,
            )
            used_offline_fallback = options.offline_sync
        except CleanInstallError:
            if options.offline_sync:
                raise
            _run(
                runner,
                "sync",
                [*sync_args, "--offline"],
                cwd=clean,
                env=env,
                timeout=300,
                verbose=options.verbose,
            )
            used_offline_fallback = True
        phases["sync"] = {
            "status": "passed",
            "used_offline": used_offline_fallback,
        }

        launcher = clean / "lexground"
        if not launcher.is_file():
            raise CleanInstallError("package", "Launcher is missing from the package copy.")

        checked = _run(
            runner,
            "config_check",
            [str(launcher), "config-check"],
            cwd=clean,
            env=env,
            timeout=60,
            verbose=options.verbose,
        )
        if not checked.stdout.startswith("configuration ok:"):
            raise CleanInstallError("config_check", "Configuration check did not report success.")
        phases["config_check"] = {"status": "passed"}

        if options.skip_docker:
            phases["sandbox"] = {"status": "skipped"}
        else:
            sandbox_result = _run(
                runner,
                "sandbox",
                [str(launcher), "pdf-sandbox-check"],
                cwd=clean,
                env=env,
                timeout=420,
                verbose=options.verbose,
            )
            sandbox = _json_output(sandbox_result, "sandbox")
            if (
                sandbox.get("mode") != "required"
                or sandbox.get("sandbox_ready") is not True
                or sandbox.get("backend") != "docker"
                or not isinstance(sandbox.get("image_id"), str)
                or IMAGE_PATTERN.fullmatch(sandbox["image_id"]) is None
            ):
                raise CleanInstallError("sandbox", "PDF sandbox preflight did not pass.")
            phases["sandbox"] = {
                "status": "passed",
                "image_id": sandbox["image_id"],
                "image_architecture": sandbox.get("image_architecture"),
            }

        ingested_result = _run(
            runner,
            "ingest",
            [str(launcher), "ingest", "evals/datasets/corpus_v1/pdfs/nda_01.pdf"],
            cwd=clean,
            env=env,
            timeout=120,
            verbose=options.verbose,
        )
        ingested = _json_output(ingested_result, "ingest")
        doc_id = ingested.get("doc_id")
        if (
            not isinstance(doc_id, str)
            or DOC_PATTERN.fullmatch(doc_id) is None
            or ingested.get("page_count") != 6
        ):
            raise CleanInstallError(
                "ingest", "Bundled ingestion did not return the expected document."
            )
        phases["ingest"] = {"status": "passed", "doc_id": doc_id, "page_count": 6}

        if options.model is None:
            phases["demo"] = {"status": "not_run", "reason": "no_model"}
        else:
            demo_result = _run(
                runner,
                "demo",
                [str(launcher), "demo", "--model", options.model],
                cwd=clean,
                env=env,
                timeout=420,
                verbose=options.verbose,
            )
            demo = _json_output(demo_result, "demo")
            if (
                demo.get("status") != "finalized"
                or demo.get("pre_approval_finalize_blocked") is not True
            ):
                raise CleanInstallError("demo", "Bundled demo did not pass the approval workflow.")
            phases["demo"] = {"status": "passed", "run_id": demo.get("run_id")}

        if options.skip_tests:
            phases["tests"] = {"status": "skipped"}
        else:
            python = clean / ".venv" / "bin" / "python"
            tests = _run(
                runner,
                "tests",
                [
                    str(python),
                    "-m",
                    "pytest",
                    "-q",
                    "-m",
                    "not llm and not e2e and not slow",
                ],
                cwd=clean,
                env=env,
                timeout=420,
                verbose=options.verbose,
            )
            phases["tests"] = {
                "status": "passed",
                "summary": tests.stdout.strip().splitlines()[-1] if tests.stdout.strip() else "",
            }

        shutil.rmtree(clean / ".venv" / "clean-install-data", ignore_errors=True)
        return {
            "status": "passed",
            "file_count": len(paths),
            "pdf_count": package["pdf_count"],
            "datasets": package["datasets"],
            "model": options.model,
            "phases": phases,
        }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        default=None,
        help="Installed local generation model for the bundled demo phase.",
    )
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--skip-docker", action="store_true")
    parser.add_argument("--offline-sync", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    options = CleanInstallOptions(
        model=args.model,
        skip_tests=args.skip_tests,
        skip_docker=args.skip_docker,
        offline_sync=args.offline_sync,
        verbose=args.verbose,
    )
    try:
        report = run_clean_install(ROOT, options)
    except CleanInstallError as exc:
        print(
            json.dumps(
                {"status": "failed", "phase": exc.phase, "message": exc.message},
                sort_keys=True,
            )
        )
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
