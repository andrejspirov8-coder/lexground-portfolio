"""Typed ingestion models and stable structured error codes for R1."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ErrorCode(StrEnum):
    """Stable machine-readable error codes for ingestion and CLI boundaries."""

    ZERO_BYTE = "zero_byte"
    UNSUPPORTED_TYPE = "unsupported_type"
    OVERSIZED_FILE = "oversized_file"
    MALFORMED_PDF = "malformed_pdf"
    PARSE_TIMEOUT = "parse_timeout"
    PARSE_WORKER_FAILED = "parse_worker_failed"
    PDF_OUTPUT_LIMIT = "pdf_output_limit"
    PDF_SANDBOX_UNAVAILABLE = "pdf_sandbox_unavailable"
    PDF_SANDBOX_CLEANUP_FAILED = "pdf_sandbox_cleanup_failed"
    PDF_MEMORY_LIMIT = "pdf_memory_limit"
    UNSUPPORTED_ENCRYPTED = "unsupported_encrypted"
    TOO_MANY_PAGES = "too_many_pages"
    NO_EXTRACTABLE_TEXT = "no_extractable_text"
    PATH_ESCAPE = "path_escape"
    FILE_NOT_FOUND = "file_not_found"
    STORAGE_ERROR = "storage_error"
    INVALID_CONFIGURATION = "invalid_configuration"
    INVALID_DOCUMENT_ID = "invalid_document_id"
    DOCUMENT_NOT_FOUND = "document_not_found"
    INVALID_QUERY = "invalid_query"
    INVALID_TOP_K = "invalid_top_k"
    INVALID_METHOD = "invalid_method"
    EMBEDDING_MODEL_NOT_CONFIGURED = "embedding_model_not_configured"
    EMBEDDING_MODEL_NOT_INSTALLED = "embedding_model_not_installed"
    EMBEDDING_MODEL_NOT_SUPPORTED = "embedding_model_not_supported"
    EMBEDDING_UNAVAILABLE = "embedding_unavailable"
    EMBEDDING_TIMEOUT = "embedding_timeout"
    EMBEDDING_PROVIDER_ERROR = "embedding_provider_error"
    EMBEDDING_REDIRECT_BLOCKED = "embedding_redirect_blocked"
    EMBEDDING_INVALID_RESPONSE = "embedding_invalid_response"
    EMBEDDING_DIMENSION_MISMATCH = "embedding_dimension_mismatch"
    EMBEDDING_TRUNCATED = "embedding_truncated"
    INDEX_NOT_READY = "index_not_ready"
    INDEX_CONFIG_MISMATCH = "index_config_mismatch"
    INDEX_STALE = "index_stale"
    INDEX_CORRUPT = "index_corrupt"
    INDEX_INCOMPLETE = "index_incomplete"
    INDEX_INTERRUPTED = "index_interrupted"
    INDEX_LOCKED = "index_locked"
    INDEX_ERROR = "index_error"
    RETRIEVAL_PROVENANCE_FAILURE = "retrieval_provenance_failure"
    RETRIEVAL_SCOPE_VIOLATION = "retrieval_scope_violation"
    INVALID_QUESTION = "invalid_question"
    INVALID_ANALYSIS_OPTIONS = "invalid_analysis_options"
    ANALYSIS_PROMPT_TOO_LARGE = "analysis_prompt_too_large"
    GENERATION_MODEL_NOT_CONFIGURED = "generation_model_not_configured"
    GENERATION_MODEL_NOT_INSTALLED = "generation_model_not_installed"
    GENERATION_MODEL_NOT_SUPPORTED = "generation_model_not_supported"
    GENERATION_CONTEXT_LIMIT = "generation_context_limit"
    GENERATION_UNAVAILABLE = "generation_unavailable"
    GENERATION_TIMEOUT = "generation_timeout"
    GENERATION_PROVIDER_ERROR = "generation_provider_error"
    GENERATION_REDIRECT_BLOCKED = "generation_redirect_blocked"
    GENERATION_INVALID_RESPONSE = "generation_invalid_response"
    GENERATION_INCOMPLETE = "generation_incomplete"
    GENERATION_FAILED = "generation_failed"
    ANALYSIS_FAILED = "analysis_failed"


class IngestError(Exception):
    """Structured error raised by ingestion code; safe for CLI JSON output."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_response(self) -> ErrorResponse:
        return ErrorResponse(error=ErrorDetail(code=self.code.value, message=self.message))


class ErrorDetail(BaseModel):
    """Machine-readable error detail with no paths or document content."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ErrorResponse(BaseModel):
    """Structured CLI error envelope emitted on stderr."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


class ParserInfo(BaseModel):
    """Parser identity and versions persisted with each ingested document."""

    model_config = ConfigDict(extra="forbid")

    name: Literal["pypdfium2"]
    version: str = Field(min_length=1)
    pdfium_version: str | None = None


class DocumentMetadata(BaseModel):
    """Typed PDF metadata plus non-sensitive provenance metadata."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    author: str | None = None
    subject: str | None = None
    keywords: str | None = None
    creator: str | None = None
    producer: str | None = None
    creation_date: str | None = None
    modification_date: str | None = None
    original_filename: str = Field(min_length=1)
    file_size_bytes: int = Field(ge=0)


class Page(BaseModel):
    """One extracted page with 1-based numbering and document-text offsets."""

    model_config = ConfigDict(extra="forbid")

    page_no: int = Field(ge=1)
    text: str
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)


class DocumentSummary(BaseModel):
    """Content-free persisted document metadata for list views."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str = Field(pattern=r"^doc_[0-9a-f]{64}$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    page_count: int = Field(ge=1)
    parser: ParserInfo
    metadata: DocumentMetadata
    ingested_at: datetime


class IngestedDocument(BaseModel):
    """Deterministic ingestion result persisted in SQLite and emitted as JSON.

    Offset convention: ``text`` is the normalized page texts joined by a single
    newline; each page's ``char_start``/``char_end`` are end-exclusive Python
    string indices into ``text`` such that ``text[char_start:char_end]`` equals
    that page's ``text``.
    """

    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(pattern=r"^doc_[0-9a-f]{64}$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    page_count: int = Field(ge=1)
    parser: ParserInfo
    metadata: DocumentMetadata
    pages: list[Page] = Field(min_length=1)
    text: str
    ingested_at: datetime

    @model_validator(mode="after")
    def _validate_page_invariants(self) -> IngestedDocument:
        if self.page_count != len(self.pages):
            raise ValueError("page_count must equal the number of pages")
        for expected_page_no, page in enumerate(self.pages, start=1):
            if page.page_no != expected_page_no:
                raise ValueError("pages must be numbered sequentially from 1")
            if page.char_start > page.char_end:
                raise ValueError("page char_start must not exceed char_end")
            if page.char_end > len(self.text):
                raise ValueError("page offsets exceed the document text length")
            if self.text[page.char_start : page.char_end] != page.text:
                raise ValueError("page offsets do not match the document text")
        if self.text != "\n".join(page.text for page in self.pages):
            raise ValueError("document text must be page texts joined by newline")
        return self
