"""R2 retrieval models, configuration fingerprints and structured errors.

The retrieval boundary treats document text and vector payloads as untrusted
data. These models enforce the page/document offset invariants, deterministic
configuration fingerprints and the externally visible retrieval response shape.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from lexground.models import ErrorCode, ErrorDetail, ErrorResponse

type ChunkerVersion = Literal["page-window-v1"]
CHUNKER_ALGORITHM_VERSION: ChunkerVersion = "page-window-v1"
MAX_TOP_K = 50
MAX_QUERY_CHARS = 2000
MAX_QUERY_TERMS = 64
DOC_ID_PATTERN = r"^doc_[0-9a-f]{64}$"
CHUNK_ID_PATTERN = r"^chunk_[0-9a-f]{64}$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"

_DOC_ID_RE = re.compile(DOC_ID_PATTERN)
_CHUNK_ID_RE = re.compile(CHUNK_ID_PATTERN)
_SHA256_RE = re.compile(SHA256_PATTERN)


def sha256_text(text: str) -> str:
    """Return the lowercase hex SHA-256 digest of UTF-8 ``text``."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(data: object) -> str:
    """Serialize configuration data deterministically for fingerprinting."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint_json(data: object) -> str:
    """Return a SHA-256 fingerprint over deterministic canonical JSON."""
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


class RetrievalError(Exception):
    """Structured error raised by R2 retrieval code; safe for CLI JSON output.

    ``security_event`` is set when the failure is a scope or provenance
    violation that must be recorded in the append-only security event table.
    Error messages never include document text, query text, payloads or paths.
    """

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        security_event: str | None = None,
        security_detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.security_event = security_event
        self.security_detail = security_detail

    def to_response(self) -> ErrorResponse:
        return ErrorResponse(error=ErrorDetail(code=self.code.value, message=self.message))


def validate_document_id(doc_id: str) -> str:
    """Validate the stable document identifier shape or fail closed."""
    if not isinstance(doc_id, str) or not _DOC_ID_RE.fullmatch(doc_id):
        raise RetrievalError(
            ErrorCode.INVALID_DOCUMENT_ID,
            "Document identifier must be a stable doc_<sha256> identifier.",
        )
    return doc_id


def validate_query(query: str) -> str:
    """Normalize a retrieval query and enforce a bounded, non-empty query."""
    if not isinstance(query, str):
        raise RetrievalError(ErrorCode.INVALID_QUERY, "Query must be non-empty text.")
    normalized = query.strip()
    if not normalized:
        raise RetrievalError(ErrorCode.INVALID_QUERY, "Query must be non-empty text.")
    if len(normalized) > MAX_QUERY_CHARS:
        raise RetrievalError(
            ErrorCode.INVALID_QUERY,
            f"Query exceeds the configured limit of {MAX_QUERY_CHARS} characters.",
        )
    return normalized


def validate_top_k(top_k: int) -> int:
    """Enforce the bounded top-k retrieval window."""
    if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= MAX_TOP_K:
        raise RetrievalError(
            ErrorCode.INVALID_TOP_K,
            f"top-k must be an integer between 1 and {MAX_TOP_K}.",
        )
    return top_k


def validate_retrieval_method(method: str) -> Literal["semantic", "lexical"]:
    """Restrict retrieval to the two implemented, separately reported methods."""
    if method == "semantic":
        return "semantic"
    if method == "lexical":
        return "lexical"
    raise RetrievalError(
        ErrorCode.INVALID_METHOD,
        "Retrieval method must be 'semantic' or 'lexical'.",
    )


class ChunkingConfig(BaseModel):
    """Versioned page-bounded chunking configuration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    algorithm_version: ChunkerVersion = CHUNKER_ALGORITHM_VERSION
    max_chars: int = Field(default=500, ge=1, le=4000)
    overlap_chars: int = Field(default=80, ge=0)

    @model_validator(mode="after")
    def _validate_overlap(self) -> ChunkingConfig:
        if self.overlap_chars >= self.max_chars:
            raise ValueError("chunk overlap must be smaller than the chunk size")
        return self

    @property
    def config_fingerprint(self) -> str:
        """Deterministic fingerprint of the chunker version and parameters."""
        return fingerprint_json(
            {
                "algorithm_version": self.algorithm_version,
                "max_chars": self.max_chars,
                "overlap_chars": self.overlap_chars,
            }
        )


class Chunk(BaseModel):
    """One deterministic, page-bounded chunk with full source provenance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str = Field(pattern=CHUNK_ID_PATTERN)
    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    ordinal: int = Field(ge=0)
    page_no: int = Field(ge=1)
    page_char_start: int = Field(ge=0)
    page_char_end: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    text: str = Field(min_length=1)
    sha256: str = Field(pattern=SHA256_PATTERN)
    chunker_version: ChunkerVersion = CHUNKER_ALGORITHM_VERSION
    chunk_config_fingerprint: str = Field(pattern=SHA256_PATTERN)

    @model_validator(mode="after")
    def _validate_chunk_invariants(self) -> Chunk:
        if self.page_char_end <= self.page_char_start:
            raise ValueError("chunk page span must be non-empty")
        if self.char_end <= self.char_start:
            raise ValueError("chunk document span must be non-empty")
        if self.page_char_end - self.page_char_start != len(self.text):
            raise ValueError("chunk page span length must equal the chunk text length")
        if self.char_end - self.char_start != len(self.text):
            raise ValueError("chunk document span length must equal the chunk text length")
        if self.sha256 != sha256_text(self.text):
            raise ValueError("chunk hash does not match the chunk text")
        return self


class EmbeddingIdentity(BaseModel):
    """Observed local embedding model identity (tag, digest and dimension)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str = Field(min_length=1)
    model_digest: str = Field(pattern=SHA256_PATTERN)
    dimensions: int = Field(gt=0)

    @field_validator("model")
    @classmethod
    def _validate_model_tag(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped or stripped != value or any(ch.isspace() for ch in value):
            raise ValueError("embedding model tag must be a single non-empty token")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("embedding model tag contains control characters")
        lowered = value.lower()
        if lowered.endswith((":cloud", "-cloud")):
            raise ValueError("cloud embedding models are not permitted")
        return value


class EmbeddingConfig(BaseModel):
    """Frozen embedding configuration recorded with an index.

    Prefixes are part of the fingerprint because they change the vector space.
    ``truncate`` is fixed to ``False``: an over-context input must fail rather
    than be silently truncated by the provider.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: Literal["ollama"] = "ollama"
    model: str = Field(min_length=1)
    model_digest: str = Field(pattern=SHA256_PATTERN)
    dimensions: int = Field(gt=0)
    document_prefix: str = Field(default="", max_length=128)
    query_prefix: str = Field(default="", max_length=128)
    truncate: Literal[False] = False

    @field_validator("document_prefix", "query_prefix")
    @classmethod
    def _validate_prefix(cls, value: str) -> str:
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("embedding prefixes must not contain control characters")
        return value

    @property
    def config_fingerprint(self) -> str:
        """Deterministic fingerprint of the effective embedding configuration."""
        return fingerprint_json(self.model_dump(mode="json"))

    @classmethod
    def from_identity(
        cls,
        identity: EmbeddingIdentity,
        *,
        document_prefix: str,
        query_prefix: str,
    ) -> EmbeddingConfig:
        return cls(
            model=identity.model,
            model_digest=identity.model_digest,
            dimensions=identity.dimensions,
            document_prefix=document_prefix,
            query_prefix=query_prefix,
        )


class IndexState(StrEnum):
    """Explicit document index lifecycle states."""

    PENDING = "pending"
    INDEXING = "indexing"
    READY = "ready"
    FAILED = "failed"


class DocumentIndexRecord(BaseModel):
    """Persisted per-document index lifecycle and configuration record."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    state: IndexState
    chunk_count: int = Field(ge=0)
    embedding_model: str | None = None
    model_digest: str | None = Field(default=None, pattern=SHA256_PATTERN)
    dimensions: int | None = Field(default=None, gt=0)
    embedding_config_fingerprint: str | None = Field(default=None, pattern=SHA256_PATTERN)
    chunker_version: str | None = None
    chunk_config_fingerprint: str | None = Field(default=None, pattern=SHA256_PATTERN)
    last_error_code: str | None = None
    updated_at: datetime
    indexed_at: datetime | None = None


class VectorIndexMeta(BaseModel):
    """Shared configuration for the single local Qdrant collection."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    collection_name: str = Field(min_length=1)
    distance: Literal["Cosine"] = "Cosine"
    dimensions: int = Field(gt=0)
    embedding_model: str = Field(min_length=1)
    model_digest: str = Field(pattern=SHA256_PATTERN)
    document_prefix: str = ""
    query_prefix: str = ""
    embedding_config_fingerprint: str = Field(pattern=SHA256_PATTERN)
    chunker_version: ChunkerVersion = CHUNKER_ALGORITHM_VERSION
    chunk_max_chars: int = Field(gt=0)
    chunk_overlap_chars: int = Field(ge=0)
    chunk_config_fingerprint: str = Field(pattern=SHA256_PATTERN)
    created_at: datetime
    updated_at: datetime

    @classmethod
    def create(
        cls,
        *,
        collection_name: str,
        embedding: EmbeddingConfig,
        chunking: ChunkingConfig,
        now: datetime,
    ) -> VectorIndexMeta:
        return cls(
            collection_name=collection_name,
            dimensions=embedding.dimensions,
            embedding_model=embedding.model,
            model_digest=embedding.model_digest,
            document_prefix=embedding.document_prefix,
            query_prefix=embedding.query_prefix,
            embedding_config_fingerprint=embedding.config_fingerprint,
            chunker_version=chunking.algorithm_version,
            chunk_max_chars=chunking.max_chars,
            chunk_overlap_chars=chunking.overlap_chars,
            chunk_config_fingerprint=chunking.config_fingerprint,
            created_at=now,
            updated_at=now,
        )

    def embedding_config(self) -> EmbeddingConfig:
        """Reconstruct the embedding configuration for compatibility checks."""
        config = EmbeddingConfig(
            model=self.embedding_model,
            model_digest=self.model_digest,
            dimensions=self.dimensions,
            document_prefix=self.document_prefix,
            query_prefix=self.query_prefix,
        )
        if config.config_fingerprint != self.embedding_config_fingerprint:
            raise ValueError("stored embedding configuration fingerprint is inconsistent")
        return config

    def chunking_config(self) -> ChunkingConfig:
        """Reconstruct the chunking configuration for compatibility checks."""
        config = ChunkingConfig(
            algorithm_version=self.chunker_version,
            max_chars=self.chunk_max_chars,
            overlap_chars=self.chunk_overlap_chars,
        )
        if config.config_fingerprint != self.chunk_config_fingerprint:
            raise ValueError("stored chunk configuration fingerprint is inconsistent")
        return config


class SecurityEvent(BaseModel):
    """Append-only record of a retrieval isolation/provenance failure.

    Events deliberately store only stable codes and the requested document id;
    they never contain document text, query text, payloads or paths.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: int = Field(ge=1)
    occurred_at: datetime
    event_type: str = Field(min_length=1)
    doc_id: str | None = None
    detail_code: str = Field(min_length=1)


class IndexStatus(BaseModel):
    """CLI/service index status for one document."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    state: IndexState
    ready: bool
    chunk_count: int = Field(ge=0)
    point_count: int | None = Field(default=None, ge=0)
    embedding_model: str | None = None
    model_digest: str | None = Field(default=None, pattern=SHA256_PATTERN)
    dimensions: int | None = Field(default=None, gt=0)
    chunker_version: str | None = None
    chunk_config_fingerprint: str | None = Field(default=None, pattern=SHA256_PATTERN)
    embedding_config_fingerprint: str | None = Field(default=None, pattern=SHA256_PATTERN)
    last_error_code: str | None = None
    updated_at: datetime | None = None


class RetrievalHit(BaseModel):
    """One validated, document-scoped retrieval hit with source provenance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rank: int = Field(ge=1)
    score: float
    chunk_id: str = Field(pattern=CHUNK_ID_PATTERN)
    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    page_no: int = Field(ge=1)
    page_char_start: int = Field(ge=0)
    page_char_end: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    sha256: str = Field(pattern=SHA256_PATTERN)
    text: str = Field(min_length=1)

    @field_validator("score")
    @classmethod
    def _validate_score(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("retrieval score must be finite")
        return value

    @model_validator(mode="after")
    def _validate_span_lengths(self) -> RetrievalHit:
        if self.page_char_end - self.page_char_start != len(self.text):
            raise ValueError("hit page span length must equal the hit text length")
        if self.char_end - self.char_start != len(self.text):
            raise ValueError("hit document span length must equal the hit text length")
        if self.sha256 != sha256_text(self.text):
            raise ValueError("hit hash does not match the hit text")
        return self


class RetrievalResponse(BaseModel):
    """Structured retrieval result. Scores are similarities, not probabilities."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str = Field(pattern=DOC_ID_PATTERN)
    method: Literal["semantic", "lexical"]
    top_k: int = Field(ge=1, le=MAX_TOP_K)
    query_sha256: str = Field(pattern=SHA256_PATTERN)
    score_kind: Literal["cosine_similarity", "bm25_negated"]
    embedding_model: str | None = None
    model_digest: str | None = Field(default=None, pattern=SHA256_PATTERN)
    hits: list[RetrievalHit]

    @model_validator(mode="after")
    def _validate_hits(self) -> RetrievalResponse:
        if len(self.hits) > self.top_k:
            raise ValueError("retrieval returned more hits than the requested top-k")
        seen_chunks: set[str] = set()
        for expected_rank, hit in enumerate(self.hits, start=1):
            if hit.rank != expected_rank:
                raise ValueError("retrieval hits must be ranked sequentially from 1")
            if hit.doc_id != self.doc_id:
                raise ValueError("retrieval hit escaped the requested document")
            if hit.chunk_id in seen_chunks:
                raise ValueError("retrieval response contains duplicate chunks")
            seen_chunks.add(hit.chunk_id)
        return self
