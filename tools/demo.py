"""Run the bundled synthetic-document demo through the local approval workflow."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEMO_PDF = Path("evals") / "datasets" / "corpus_v1" / "pdfs" / "nda_01.pdf"
DEFAULT_QUESTION = "What is the confidentiality period?"
DEFAULT_REVIEWER = "Local demo reviewer"
CLI_TIMEOUT_SECONDS = 330
Runner = Callable[[list[str], dict[str, str], Path], subprocess.CompletedProcess[str]]


class DemoError(Exception):
    """A content-free failure raised by the bundled demo flow."""


def _default_runner(
    args: list[str], env: dict[str, str], cwd: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "lexground", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=CLI_TIMEOUT_SECONDS,
        check=False,
    )


def _error_code(stderr: str) -> str | None:
    try:
        payload = json.loads(stderr.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if not isinstance(error, dict):
        return None
    code = error.get("code")
    return code if isinstance(code, str) else None


def _expect_success(result: subprocess.CompletedProcess[str], step: str) -> dict[str, Any]:
    if result.returncode != 0:
        code = _error_code(result.stderr)
        detail = f" ({code})" if code else ""
        raise DemoError(f"{step} failed{detail}.")
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise DemoError(f"{step} did not return JSON.") from exc
    if not isinstance(payload, dict):
        raise DemoError(f"{step} returned an unexpected result.")
    return payload


def _require_text(payload: dict[str, Any], field: str, step: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value:
        raise DemoError(f"{step} did not return {field}.")
    return value


def run_demo(
    root: Path,
    model: str,
    env: dict[str, str],
    *,
    question: str = DEFAULT_QUESTION,
    reviewer: str = DEFAULT_REVIEWER,
    runner: Runner = _default_runner,
) -> dict[str, object]:
    """Ingest, run, verify the approval gate, approve and finalize one draft."""
    if not root.is_dir():
        raise DemoError("The demo repository root was not found.")
    pdf = root / DEMO_PDF

    def call(args: list[str]) -> subprocess.CompletedProcess[str]:
        try:
            return runner(args, env, root)
        except (OSError, subprocess.SubprocessError) as exc:
            raise DemoError("A local demo command could not be started.") from exc

    print("1/5 ingest bundled synthetic NDA", file=sys.stderr)
    ingested = _expect_success(call(["ingest", str(pdf)]), "ingest")
    doc_id = _require_text(ingested, "doc_id", "ingest")

    print("2/5 analyze and seal a draft for review", file=sys.stderr)
    run = _expect_success(
        call(["run", doc_id, "--question", question, "--method", "lexical"]),
        "run",
    )
    if run.get("status") != "needs_review":
        raise DemoError("The demo draft was not ready for review.")
    run_id = _require_text(run, "run_id", "run")
    draft_sha256 = _require_text(run, "draft_sha256", "run")

    print("3/5 confirm finalization is blocked before approval", file=sys.stderr)
    blocked = call(["finalize", run_id])
    if blocked.returncode == 0 or _error_code(blocked.stderr) != "approval_required":
        raise DemoError("The pre-approval finalization gate did not hold.")

    print("4/5 record the explicit local approval", file=sys.stderr)
    approved = _expect_success(
        call(
            [
                "review",
                run_id,
                "--reviewer",
                reviewer,
                "--decision",
                "approve",
                "--draft-sha256",
                draft_sha256,
            ]
        ),
        "review",
    )
    if approved.get("status") != "approved":
        raise DemoError("The demo review was not recorded as approved.")

    print("5/5 finalize the approved report", file=sys.stderr)
    finalized = _expect_success(call(["finalize", run_id]), "finalize")
    if finalized.get("status") != "finalized":
        raise DemoError("The approved demo report was not finalized.")

    return {
        "status": "finalized",
        "model": model,
        "document": DEMO_PDF.as_posix(),
        "doc_id": doc_id,
        "run_id": run_id,
        "draft_sha256": draft_sha256,
        "pre_approval_finalize_blocked": True,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        default=None,
        help="Installed local generation model tag (or set LEXGROUND_GENERATION_MODEL).",
    )
    parser.add_argument("--question", default=DEFAULT_QUESTION)
    parser.add_argument("--reviewer", default=DEFAULT_REVIEWER)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Keep demo data in this directory instead of a temporary directory.",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    args = build_parser().parse_args(argv)
    model = args.model or os.environ.get("LEXGROUND_GENERATION_MODEL")
    if not model:
        print(
            '{"error":{"code":"invalid_configuration",'
            '"message":"Set LEXGROUND_GENERATION_MODEL or pass --model."}}',
            file=sys.stderr,
        )
        return 2

    def execute(data_dir: Path) -> dict[str, object]:
        env = os.environ.copy()
        env["LEXGROUND_DATA_DIR"] = str(data_dir)
        env["LEXGROUND_GENERATION_MODEL"] = model
        return run_demo(
            root,
            model,
            env,
            question=args.question,
            reviewer=args.reviewer,
        )

    try:
        if args.data_dir is not None:
            data_dir = args.data_dir
            if not data_dir.is_absolute():
                data_dir = Path.cwd() / data_dir
            summary = execute(data_dir)
        else:
            with tempfile.TemporaryDirectory(prefix="lexground-demo-") as temporary:
                summary = execute(Path(temporary))
    except (DemoError, OSError) as exc:
        message = str(exc) if isinstance(exc, DemoError) else "The bundled demo failed."
        print(
            json.dumps(
                {"error": {"code": "demo_failed", "message": message}},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
