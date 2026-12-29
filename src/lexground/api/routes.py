"""Local HTTP API routes delegating to existing LexGround services."""

from __future__ import annotations

from functools import partial
from typing import cast

from fastapi import APIRouter, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.responses import JSONResponse, Response

from lexground import __version__
from lexground.analyze.models import AnalysisResult, validate_question
from lexground.api.errors import ApiError
from lexground.api.models import (
    AnalyzeRequest,
    HealthResponse,
    IndexRequest,
    RetrieveRequest,
    ReviewRequest,
    WorkflowCreateRequest,
)
from lexground.api.tasks import WorkflowTaskManager
from lexground.config import Settings
from lexground.models import (
    DocumentSummary,
    ErrorCode,
    IngestedDocument,
    IngestError,
)
from lexground.pdf_sandbox import check_sandbox
from lexground.retrieval_models import (
    IndexStatus,
    RetrievalError,
    RetrievalResponse,
    sha256_text,
    validate_document_id,
    validate_retrieval_method,
)
from lexground.service import LexGroundService
from lexground.workflow import WorkflowService
from lexground.workflow_models import (
    Method,
    ReviewInput,
    RunView,
    WorkflowError,
    validate_run_id,
)

API_PREFIX = "/api/v1"
UPLOAD_CHUNK_BYTES = 1024 * 1024
UPLOAD_FIELD = "file"
FORM_PART_MAX_BYTES = 64 * 1024

router = APIRouter(prefix=API_PREFIX)


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _service(request: Request) -> LexGroundService:
    return cast(LexGroundService, request.app.state.service)


def _workflow(request: Request) -> WorkflowService:
    return cast(WorkflowService, request.app.state.workflow)


def _tasks(request: Request) -> WorkflowTaskManager:
    return cast(WorkflowTaskManager, request.app.state.tasks)


async def _read_upload_bounded(upload: UploadFile, *, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise IngestError(
                ErrorCode.OVERSIZED_FILE,
                f"Input PDF exceeds the configured size limit of {max_bytes} bytes.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Report API liveness and version without exposing configuration paths."""
    return HealthResponse(version=__version__)


@router.get("/sandbox")
async def sandbox(request: Request) -> Response:
    """Report the existing PDF sandbox readiness result."""
    result = await run_in_threadpool(check_sandbox, _settings(request))
    return JSONResponse(content=result)


@router.post("/documents", status_code=201, response_model=IngestedDocument)
async def upload_document(request: Request) -> IngestedDocument:
    """Accept one bounded multipart PDF upload and ingest it from memory."""
    settings = _settings(request)
    service = _service(request)
    async with request.form(
        max_files=1,
        max_fields=0,
        max_part_size=FORM_PART_MAX_BYTES,
    ) as form:
        if set(form.keys()) != {UPLOAD_FIELD}:
            raise ApiError(
                400,
                "invalid_upload",
                "Upload must include exactly one PDF file in the 'file' field.",
            )
        upload = form.get(UPLOAD_FIELD)
        if not isinstance(upload, UploadFile) or not upload.filename:
            raise ApiError(
                400,
                "invalid_upload",
                "Upload must include a PDF filename in the 'file' field.",
            )
        filename = upload.filename
        data = await _read_upload_bounded(upload, max_bytes=settings.max_pdf_bytes)
    return await run_in_threadpool(
        service.ingest_bytes,
        data,
        original_filename=filename,
    )


@router.get("/documents", response_model=list[DocumentSummary])
async def list_documents(request: Request) -> list[DocumentSummary]:
    """List content-free persisted document summaries in ingestion order."""
    return await run_in_threadpool(_service(request).list_documents)


@router.get("/documents/{doc_id}", response_model=IngestedDocument)
async def get_document(doc_id: str, request: Request) -> IngestedDocument:
    """Return one persisted document with page provenance."""
    validated = validate_document_id(doc_id)
    document = await run_in_threadpool(_service(request).get_document, validated)
    if document is None:
        raise RetrievalError(ErrorCode.DOCUMENT_NOT_FOUND, "Document was not found.")
    return document


@router.post("/documents/{doc_id}/index", response_model=IndexStatus)
async def index_document(
    doc_id: str,
    request: Request,
    payload: IndexRequest | None = None,
) -> IndexStatus:
    """Build or rebuild the document-scoped semantic index."""
    rebuild = payload.rebuild if payload is not None else False
    return await run_in_threadpool(
        _service(request).index_document,
        doc_id,
        rebuild=rebuild,
    )


@router.get("/documents/{doc_id}/index-status", response_model=IndexStatus)
async def index_status(doc_id: str, request: Request) -> IndexStatus:
    """Report the persisted index lifecycle status for one document."""
    return await run_in_threadpool(_service(request).get_index_status, doc_id)


@router.post("/documents/{doc_id}/retrieve", response_model=RetrievalResponse)
async def retrieve_document(
    doc_id: str,
    payload: RetrieveRequest,
    request: Request,
) -> RetrievalResponse:
    """Retrieve ranked, source-grounded chunks from one explicit document."""
    return await run_in_threadpool(
        _service(request).retrieve,
        doc_id,
        payload.query,
        top_k=payload.top_k,
        method=payload.method,
    )


@router.post("/documents/{doc_id}/analyze", response_model=AnalysisResult)
async def analyze_document(
    doc_id: str,
    payload: AnalyzeRequest,
    request: Request,
) -> AnalysisResult:
    """Run bounded source-grounded analysis; structured failures stay HTTP 200."""
    return await run_in_threadpool(
        _service(request).analyze,
        doc_id,
        payload.question,
        top_k=payload.top_k,
        method=payload.method,
        max_context_chars=payload.max_context_chars,
        max_prompt_chars=payload.max_prompt_chars,
        temperature=payload.temperature,
        seed=payload.seed,
        max_predict=payload.max_predict,
        num_ctx=payload.num_ctx,
        max_retries=payload.max_retries,
        timeout_seconds=payload.timeout_seconds,
    )


def _validated_workflow_request(
    payload: WorkflowCreateRequest,
    settings: Settings,
) -> tuple[str, str, Method, str | None]:
    validated_doc_id = validate_document_id(payload.doc_id)
    validated_question = validate_question(payload.question)
    validated_method: Method = (
        validate_retrieval_method(payload.method)
        if payload.method is not None
        else settings.analysis_retrieval_method
    )
    validated_run_id = validate_run_id(payload.run_id) if payload.run_id is not None else None
    return validated_doc_id, validated_question, validated_method, validated_run_id


@router.post("/workflows", status_code=202, response_model=RunView)
async def create_workflow(payload: WorkflowCreateRequest, request: Request) -> RunView:
    """Persist a queued run synchronously and process it in the background."""
    settings = _settings(request)
    workflow = _workflow(request)
    tasks = _tasks(request)
    doc_id, question, method, run_id = _validated_workflow_request(payload, settings)
    active_run_id = tasks.active_run_id
    if active_run_id is not None:
        if run_id is None or run_id != active_run_id:
            raise WorkflowError("workflow_busy", "Another workflow command is running.")
        run = await run_in_threadpool(workflow.status, run_id)
        expected = (doc_id, sha256_text(question), method)
        if (run.doc_id, run.question_sha256, run.method) != expected:
            raise WorkflowError("run_conflict", "This run ID already has a different request.")
        return run
    run = await workflow.create_or_resume(
        doc_id,
        question,
        method=method,
        run_id=run_id,
    )
    if run.status in {"queued", "analyzing"}:
        tasks.start(run.run_id, partial(workflow.process, run.run_id))
    return run


@router.get("/workflows/{run_id}", response_model=RunView)
async def get_workflow(run_id: str, request: Request) -> RunView:
    """Inspect one persisted workflow run for polling."""
    return await run_in_threadpool(_workflow(request).status, run_id)


@router.post("/workflows/{run_id}/review", response_model=RunView)
async def review_workflow(
    run_id: str,
    payload: ReviewRequest,
    request: Request,
) -> RunView:
    """Record an append-only, draft-hash-bound review decision."""
    try:
        decision = ReviewInput(
            reviewer=payload.reviewer,
            decision=payload.decision,  # type: ignore[arg-type]
            draft_sha256=payload.draft_sha256,
        )
    except ValidationError as exc:
        raise WorkflowError(
            "invalid_review",
            "Invalid reviewer, decision or draft fingerprint.",
        ) from exc
    validated_run_id = validate_run_id(run_id)
    await _tasks(request).wait_for(validated_run_id)
    return await _workflow(request).review(validated_run_id, decision)


@router.post("/workflows/{run_id}/finalize", response_model=RunView)
async def finalize_workflow(run_id: str, request: Request) -> RunView:
    """Finalize an approved draft synchronously."""
    validated_run_id = validate_run_id(run_id)
    await _tasks(request).wait_for(validated_run_id)
    return await run_in_threadpool(_workflow(request).finalize, validated_run_id)


__all__ = ["API_PREFIX", "router"]
