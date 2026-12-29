"""Command-line interface for LexGround."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from typing import Literal, cast

from pydantic import ValidationError

from lexground import __version__
from lexground.analyze.models import AnalysisError, AnalysisStatus
from lexground.config import Settings
from lexground.models import ErrorCode, ErrorDetail, ErrorResponse, IngestError
from lexground.pdf_sandbox import check_sandbox
from lexground.retrieval_models import RetrievalError
from lexground.service import LexGroundService


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog="lexground",
        description="LexGround CLI (synthetic legal document intelligence).",
    )
    parser.add_argument("--version", action="version", version=f"lexground {__version__}")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser(
        "config-check",
        help="Validate LEXGROUND_* environment configuration and exit.",
    )
    subparsers.add_parser("pdf-sandbox-check", help="Check the configured local PDF sandbox.")
    ingest_parser = subparsers.add_parser(
        "ingest",
        help="Ingest synthetic text-based PDF(s) and emit structured JSON.",
    )
    ingest_parser.add_argument(
        "pdfs",
        nargs="+",
        help="Path(s) to synthetic text-based PDF files.",
    )
    index_parser = subparsers.add_parser(
        "index",
        help="Build the local semantic vector index for one ingested document.",
    )
    index_parser.add_argument(
        "doc_id",
        help="Stable document identifier (doc_<sha256>).",
    )
    index_parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Explicitly reset the shared vector collection and index metadata before indexing.",
    )
    status_parser = subparsers.add_parser(
        "index-status",
        help="Emit structured JSON index lifecycle status for one document.",
    )
    status_parser.add_argument(
        "doc_id",
        help="Stable document identifier (doc_<sha256>).",
    )
    retrieve_parser = subparsers.add_parser(
        "retrieve",
        help="Retrieve ranked, source-grounded chunks from one explicit document.",
    )
    retrieve_parser.add_argument(
        "doc_id",
        help="Stable document identifier (doc_<sha256>).",
    )
    retrieve_parser.add_argument(
        "--query",
        required=True,
        help="Query text.",
    )
    retrieve_parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Maximum number of hits to return (default: 5).",
    )
    retrieve_parser.add_argument(
        "--method",
        default="semantic",
        help="Retrieval method: semantic (default) or lexical (SQLite FTS5 BM25).",
    )
    analyze_parser = subparsers.add_parser(
        "analyze",
        help="Run bounded, source-grounded analysis over one explicit document.",
    )
    analyze_parser.add_argument(
        "doc_id",
        help="Stable document identifier (doc_<sha256>).",
    )
    analyze_parser.add_argument(
        "--question",
        required=True,
        help="Question to answer strictly from verified evidence passages.",
    )
    analyze_parser.add_argument("--top-k", type=int, default=None, help="Retrieval top-k (1-50).")
    analyze_parser.add_argument(
        "--method",
        default=None,
        help="Retrieval method: semantic or lexical (default from configuration).",
    )
    analyze_parser.add_argument(
        "--max-context-chars",
        type=int,
        default=None,
        help="Evidence context character budget.",
    )
    analyze_parser.add_argument(
        "--max-prompt-chars",
        type=int,
        default=None,
        help="Rendered prompt character budget.",
    )
    analyze_parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="Generation temperature (best-effort, not determinism).",
    )
    analyze_parser.add_argument("--seed", type=int, default=None, help="Generation seed.")
    analyze_parser.add_argument(
        "--max-predict",
        type=int,
        default=None,
        help="Maximum generated tokens.",
    )
    analyze_parser.add_argument(
        "--num-ctx",
        type=int,
        default=None,
        help="Requested model context window.",
    )
    analyze_parser.add_argument(
        "--max-retries",
        type=int,
        default=None,
        help="Bounded retries for transient generation failures (0-3).",
    )
    analyze_parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=None,
        help="Per-attempt generation timeout in seconds.",
    )
    run_parser = subparsers.add_parser("run", help="Start a single-document review workflow.")
    run_parser.add_argument("doc_id")
    run_parser.add_argument("--question", required=True)
    run_parser.add_argument("--method", choices=("semantic", "lexical"))
    run_parser.add_argument("--run-id", help="Optional run_<uuid hex> for safe command retries.")
    recovery_parser = subparsers.add_parser("run-status", help="Inspect a saved workflow run.")
    recovery_parser.add_argument("run_id")
    review_parser = subparsers.add_parser("review", help="Approve or reject an exact saved draft.")
    review_parser.add_argument("run_id")
    review_parser.add_argument("--reviewer", required=True)
    review_parser.add_argument("--decision", required=True, choices=("approve", "reject"))
    review_parser.add_argument("--draft-sha256", required=True)
    finalize_parser = subparsers.add_parser("finalize", help="Emit the approved report JSON.")
    finalize_parser.add_argument("run_id")
    serve_parser = subparsers.add_parser(
        "serve",
        help="Serve the loopback-only HTTP API (default 127.0.0.1:8000).",
    )
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Loopback bind host: 127.0.0.1 (default), localhost or ::1.",
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="TCP port (1-65535, default 8000).",
    )
    return parser


def _emit_structured_error(code: ErrorCode | str, message: str) -> None:
    response = ErrorResponse(error=ErrorDetail(code=str(code), message=message))
    print(response.model_dump_json(), file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the LexGround CLI and return a process exit code.

    Exit codes: 0 on success, 1 when an ingestion, indexing, retrieval or
    analysis operation fails (runtime errors as single-line structured JSON on
    stderr; generation/verification failure results on stdout with exit 1), and
    2 for invalid configuration or argparse usage errors. Successful operation
    JSON is written to stdout; ``config-check`` keeps its plain-text diagnostic.
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "config-check":
        try:
            settings = Settings()
        except ValidationError as exc:
            fields = ", ".join(str(error["loc"][0]) for error in exc.errors() if error["loc"])
            print(f"invalid configuration: {fields or 'settings'}", file=sys.stderr)
            return 2
        print(
            "configuration ok: "
            f"environment={settings.environment} "
            f"data_dir={settings.data_dir} "
            f"ollama_host={settings.ollama_host} "
            f"max_pdf_bytes={settings.max_pdf_bytes} "
            f"max_pdf_pages={settings.max_pdf_pages}"
        )
        return 0

    if args.command in {"ingest", "pdf-sandbox-check"}:
        try:
            settings = Settings()
        except ValidationError:
            error = IngestError(
                ErrorCode.INVALID_CONFIGURATION,
                "Invalid LexGround configuration.",
            )
            print(error.to_response().model_dump_json(), file=sys.stderr)
            return 2
        if args.command == "pdf-sandbox-check":
            try:
                sandbox_status = check_sandbox(settings)
            except IngestError as exc:
                print(exc.to_response().model_dump_json(), file=sys.stderr)
                return 1
            print(json.dumps(sandbox_status))
            return 0 if sandbox_status["sandbox_ready"] else 1
        service = LexGroundService(settings)
        pdf_paths = cast(list[str], args.pdfs)
        exit_code = 0
        for pdf_path in pdf_paths:
            try:
                document = service.ingest_file(pdf_path)
            except IngestError as exc:
                print(exc.to_response().model_dump_json(), file=sys.stderr)
                exit_code = 1
            else:
                print(document.model_dump_json())
        return exit_code

    if args.command in {"index", "index-status", "retrieve"}:
        try:
            settings = Settings()
        except ValidationError:
            _emit_structured_error(
                ErrorCode.INVALID_CONFIGURATION,
                "Invalid LexGround configuration.",
            )
            return 2
        service = LexGroundService(settings)
        try:
            if args.command == "index":
                status = service.index_document(args.doc_id, rebuild=cast(bool, args.rebuild))
                print(status.model_dump_json())
            elif args.command == "index-status":
                status = service.get_index_status(args.doc_id)
                print(status.model_dump_json())
            else:
                payload = service.retrieve(
                    args.doc_id,
                    cast(str, args.query),
                    top_k=cast(int, args.top_k),
                    method=cast(str, args.method),
                )
                print(payload.model_dump_json())
        except RetrievalError as exc:
            _emit_structured_error(exc.code, exc.message)
            return 1
        except IngestError as exc:
            print(exc.to_response().model_dump_json(), file=sys.stderr)
            return 1
        return 0

    if args.command == "analyze":
        try:
            settings = Settings()
        except ValidationError:
            _emit_structured_error(
                ErrorCode.INVALID_CONFIGURATION,
                "Invalid LexGround configuration.",
            )
            return 2
        service = LexGroundService(settings)
        try:
            result = service.analyze(
                cast(str, args.doc_id),
                cast(str, args.question),
                top_k=cast(int | None, args.top_k),
                method=cast(str | None, args.method),
                max_context_chars=cast(int | None, args.max_context_chars),
                max_prompt_chars=cast(int | None, args.max_prompt_chars),
                temperature=cast(float | None, args.temperature),
                seed=cast(int | None, args.seed),
                max_predict=cast(int | None, args.max_predict),
                num_ctx=cast(int | None, args.num_ctx),
                max_retries=cast(int | None, args.max_retries),
                timeout_seconds=cast(float | None, args.timeout_seconds),
            )
        except (AnalysisError, IngestError) as exc:
            _emit_structured_error(exc.code, exc.message)
            return 1
        print(result.model_dump_json())
        if result.status in {AnalysisStatus.GENERATION_FAILED, AnalysisStatus.VERIFICATION_FAILED}:
            return 1
        return 0

    if args.command in {"run", "run-status", "review", "finalize"}:
        return _run_workflow(args)

    if args.command == "serve":
        return _run_serve(args)

    parser.print_help()
    return 0


_SERVE_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _run_serve(args: argparse.Namespace) -> int:
    host = cast(str, args.host)
    port = cast(int, args.port)
    if host not in _SERVE_HOSTS:
        _emit_structured_error(
            ErrorCode.INVALID_CONFIGURATION,
            "Serve host must be one of the loopback hosts 127.0.0.1, localhost or ::1.",
        )
        return 2
    if not 1 <= port <= 65535:
        _emit_structured_error(
            ErrorCode.INVALID_CONFIGURATION,
            "Serve port must be between 1 and 65535.",
        )
        return 2
    try:
        settings = Settings()
    except ValidationError:
        _emit_structured_error(ErrorCode.INVALID_CONFIGURATION, "Invalid LexGround configuration.")
        return 2
    import uvicorn

    from lexground.api import create_app

    uvicorn.run(create_app(settings), host=host, port=port)
    return 0


def _run_workflow(args: argparse.Namespace) -> int:
    from lexground.workflow import ReviewInput, WorkflowError, WorkflowService

    try:
        workflow = WorkflowService(Settings())
    except ValidationError:
        _emit_structured_error(ErrorCode.INVALID_CONFIGURATION, "Invalid LexGround configuration.")
        return 2
    try:
        if args.command == "run":
            result = asyncio.run(
                workflow.start(
                    args.doc_id,
                    args.question,
                    method=cast(Literal["semantic", "lexical"] | None, args.method),
                    run_id=args.run_id,
                )
            )
        elif args.command == "run-status":
            result = workflow.status(args.run_id)
        elif args.command == "review":
            try:
                decision = ReviewInput(
                    reviewer=args.reviewer,
                    decision=args.decision,
                    draft_sha256=args.draft_sha256,
                )
            except ValidationError:
                _emit_structured_error(
                    "invalid_review", "Invalid reviewer, decision or draft fingerprint."
                )
                return 2
            result = asyncio.run(workflow.review(args.run_id, decision))
        else:
            result = workflow.finalize(args.run_id)
    except WorkflowError as exc:
        _emit_structured_error(exc.code, exc.message)
        return 1
    print(result.model_dump_json())
    return int(args.command == "run" and result.status == "failed")
