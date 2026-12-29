"""Content-free JSON error envelopes and domain-to-HTTP status mapping."""

from __future__ import annotations

from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse, Response

from lexground.analyze.models import AnalysisError
from lexground.models import ErrorCode, ErrorDetail, ErrorResponse, IngestError
from lexground.retrieval_models import RetrievalError
from lexground.workflow_models import WorkflowError

_GENERIC_SERVER_MESSAGE = "An internal error occurred."

_STATUS_BY_CODE: dict[str, int] = {
    # Ingestion
    ErrorCode.ZERO_BYTE.value: 400,
    ErrorCode.UNSUPPORTED_TYPE.value: 415,
    ErrorCode.OVERSIZED_FILE.value: 413,
    ErrorCode.MALFORMED_PDF.value: 400,
    ErrorCode.PARSE_TIMEOUT.value: 503,
    ErrorCode.PARSE_WORKER_FAILED.value: 503,
    ErrorCode.PDF_OUTPUT_LIMIT.value: 400,
    ErrorCode.PDF_SANDBOX_UNAVAILABLE.value: 503,
    ErrorCode.PDF_SANDBOX_CLEANUP_FAILED.value: 503,
    ErrorCode.PDF_MEMORY_LIMIT.value: 503,
    ErrorCode.UNSUPPORTED_ENCRYPTED.value: 400,
    ErrorCode.TOO_MANY_PAGES.value: 400,
    ErrorCode.NO_EXTRACTABLE_TEXT.value: 400,
    ErrorCode.PATH_ESCAPE.value: 400,
    ErrorCode.FILE_NOT_FOUND.value: 400,
    ErrorCode.STORAGE_ERROR.value: 500,
    ErrorCode.INVALID_CONFIGURATION.value: 500,
    # Retrieval
    ErrorCode.INVALID_DOCUMENT_ID.value: 400,
    ErrorCode.DOCUMENT_NOT_FOUND.value: 404,
    ErrorCode.INVALID_QUERY.value: 400,
    ErrorCode.INVALID_TOP_K.value: 400,
    ErrorCode.INVALID_METHOD.value: 400,
    ErrorCode.EMBEDDING_MODEL_NOT_CONFIGURED.value: 503,
    ErrorCode.EMBEDDING_MODEL_NOT_INSTALLED.value: 503,
    ErrorCode.EMBEDDING_MODEL_NOT_SUPPORTED.value: 503,
    ErrorCode.EMBEDDING_UNAVAILABLE.value: 503,
    ErrorCode.EMBEDDING_TIMEOUT.value: 503,
    ErrorCode.EMBEDDING_PROVIDER_ERROR.value: 503,
    ErrorCode.EMBEDDING_REDIRECT_BLOCKED.value: 503,
    ErrorCode.EMBEDDING_INVALID_RESPONSE.value: 503,
    ErrorCode.EMBEDDING_DIMENSION_MISMATCH.value: 503,
    ErrorCode.EMBEDDING_TRUNCATED.value: 503,
    ErrorCode.INDEX_NOT_READY.value: 409,
    ErrorCode.INDEX_CONFIG_MISMATCH.value: 409,
    ErrorCode.INDEX_STALE.value: 409,
    ErrorCode.INDEX_CORRUPT.value: 500,
    ErrorCode.INDEX_INCOMPLETE.value: 409,
    ErrorCode.INDEX_INTERRUPTED.value: 409,
    ErrorCode.INDEX_LOCKED.value: 409,
    ErrorCode.INDEX_ERROR.value: 500,
    ErrorCode.RETRIEVAL_PROVENANCE_FAILURE.value: 500,
    ErrorCode.RETRIEVAL_SCOPE_VIOLATION.value: 500,
    # Analysis
    ErrorCode.INVALID_QUESTION.value: 400,
    ErrorCode.INVALID_ANALYSIS_OPTIONS.value: 400,
    ErrorCode.ANALYSIS_PROMPT_TOO_LARGE.value: 400,
    ErrorCode.GENERATION_MODEL_NOT_CONFIGURED.value: 503,
    ErrorCode.GENERATION_MODEL_NOT_INSTALLED.value: 503,
    ErrorCode.GENERATION_MODEL_NOT_SUPPORTED.value: 503,
    ErrorCode.GENERATION_CONTEXT_LIMIT.value: 503,
    ErrorCode.GENERATION_UNAVAILABLE.value: 503,
    ErrorCode.GENERATION_TIMEOUT.value: 503,
    ErrorCode.GENERATION_PROVIDER_ERROR.value: 503,
    ErrorCode.GENERATION_REDIRECT_BLOCKED.value: 503,
    ErrorCode.GENERATION_INVALID_RESPONSE.value: 503,
    ErrorCode.GENERATION_INCOMPLETE.value: 503,
    ErrorCode.GENERATION_FAILED.value: 503,
    ErrorCode.ANALYSIS_FAILED.value: 500,
    # Workflow
    "invalid_run_id": 400,
    "invalid_review": 400,
    "run_not_found": 404,
    "workflow_busy": 409,
    "run_conflict": 409,
    "draft_mismatch": 409,
    "not_reviewable": 409,
    "review_conflict": 409,
    "review_unavailable": 409,
    "approval_required": 409,
    "analysis_interrupted": 409,
    "draft_integrity": 500,
    "workflow_storage": 500,
    "workflow_checkpoint": 500,
}

_HTTP_STATUS_ERRORS: dict[int, tuple[str, str]] = {
    400: ("bad_request", "Invalid request."),
    403: ("forbidden", "Request is not allowed."),
    404: ("not_found", "Resource was not found."),
    405: ("method_not_allowed", "Method is not allowed."),
    413: ("payload_too_large", "Request body exceeds the configured limit."),
    415: ("unsupported_media_type", "Unsupported request media type."),
    503: ("service_unavailable", "Service is unavailable."),
}


class ApiError(Exception):
    """Protocol-level API error with an explicit status and content-free payload."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Render one content-free JSON error envelope."""
    payload = ErrorResponse(error=ErrorDetail(code=code, message=message))
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=dict(headers) if headers else None,
    )


def _domain_error_response(code: str, message: str) -> JSONResponse:
    status_code = _STATUS_BY_CODE.get(code, 500)
    if status_code == 500:
        safe_code = code if code in _STATUS_BY_CODE else "internal_error"
        return error_response(status_code, safe_code, _GENERIC_SERVER_MESSAGE)
    return error_response(status_code, code, message)


async def _handle_api_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ApiError)
    if exc.status_code >= 500:
        return error_response(exc.status_code, "internal_error", _GENERIC_SERVER_MESSAGE)
    return error_response(exc.status_code, exc.code, exc.message)


async def _handle_ingest_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, IngestError)
    return _domain_error_response(exc.code.value, exc.message)


async def _handle_retrieval_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RetrievalError)
    return _domain_error_response(exc.code.value, exc.message)


async def _handle_analysis_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, AnalysisError)
    return _domain_error_response(exc.code.value, exc.message)


async def _handle_workflow_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, WorkflowError)
    return _domain_error_response(exc.code, exc.message)


async def _handle_http_exception(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code >= 500:
        return error_response(exc.status_code, "internal_error", _GENERIC_SERVER_MESSAGE)
    code, message = _HTTP_STATUS_ERRORS.get(
        exc.status_code,
        ("request_error", "Request failed."),
    )
    headers = dict(exc.headers) if exc.headers else None
    return error_response(exc.status_code, code, message, headers=headers)


async def _handle_request_validation(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    return error_response(422, "validation_error", "Request validation failed.")


async def _handle_unexpected(request: Request, exc: Exception) -> Response:
    return error_response(500, "internal_error", _GENERIC_SERVER_MESSAGE)


def install_exception_handlers(app: FastAPI) -> None:
    """Attach all API error handlers with content-free envelopes."""
    app.add_exception_handler(ApiError, _handle_api_error)
    app.add_exception_handler(IngestError, _handle_ingest_error)
    app.add_exception_handler(RetrievalError, _handle_retrieval_error)
    app.add_exception_handler(AnalysisError, _handle_analysis_error)
    app.add_exception_handler(WorkflowError, _handle_workflow_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(RequestValidationError, _handle_request_validation)
    app.add_exception_handler(Exception, _handle_unexpected)


__all__ = ["ApiError", "error_response", "install_exception_handlers"]
