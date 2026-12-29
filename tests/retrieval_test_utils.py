"""Shared offline fixtures for R2 retrieval tests.

The fake embedding provider produces deterministic vectors without any network
call. Tests that exercise real Qdrant use the embedded local-mode adapter; the
optional wrapper index lets tests simulate a filter-bypass or corrupted index
response without claims about live model performance.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from lexground.chunking import chunk_document
from lexground.config import Settings
from lexground.index.vector_index import VectorIndex, VectorPoint, VectorQueryHit
from lexground.models import (
    DocumentMetadata,
    ErrorCode,
    IngestedDocument,
    Page,
    ParserInfo,
)
from lexground.retrieval_models import (
    Chunk,
    ChunkingConfig,
    EmbeddingIdentity,
    RetrievalError,
)


@dataclass
class FakeEmbeddingProvider:
    """Deterministic keyword-count embedder implementing ``EmbeddingProvider``."""

    model: str = "fake-embed"
    digest: str = "a" * 64
    dimensions: int = 4
    vector_map: dict[str, list[float]] = field(default_factory=dict)
    fail_on_substring: str | None = None
    embed_calls: list[list[str]] = field(default_factory=list)
    closed: bool = False

    @property
    def model_name(self) -> str:
        return self.model

    def identity(self) -> EmbeddingIdentity:
        return EmbeddingIdentity(
            model=self.model,
            model_digest=self.digest,
            dimensions=self.dimensions,
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if self.closed:
            raise RetrievalError(
                ErrorCode.EMBEDDING_UNAVAILABLE,
                "Fake embedding provider is closed.",
            )
        batch = list(texts)
        self.embed_calls.append(batch)
        if self.fail_on_substring is not None and any(
            self.fail_on_substring in item for item in batch
        ):
            raise RetrievalError(
                ErrorCode.EMBEDDING_UNAVAILABLE,
                "Fake embedding provider failed.",
            )
        vectors: list[list[float]] = []
        for text in batch:
            if text in self.vector_map:
                vectors.append([float(value) for value in self.vector_map[text]])
            else:
                vectors.append(self._feature_vector(text))
        return vectors

    def _feature_vector(self, text: str) -> list[float]:
        words = ("alpha", "beta", "gamma", "delta")
        lowered = text.lower()
        values = [0.0] * self.dimensions
        for index, word in enumerate(words[: self.dimensions]):
            values[index] = float(lowered.count(word))
        if not any(values):
            return [0.25] * self.dimensions
        return values

    def close(self) -> None:
        self.closed = True


@dataclass
class IndexWrapper:
    """Delegating wrapper used to simulate misbehaving vector index responses."""

    inner: VectorIndex
    force_query_doc_id: str | None = None
    query_hits_override: list[VectorQueryHit] | None = None
    point_ids_override: set[str] | None = None
    count_override: int | None = None
    queried_doc_ids: list[tuple[str, int]] = field(default_factory=list)

    def collection_exists(self) -> bool:
        return self.inner.collection_exists()

    def collection_dimensions(self) -> int | None:
        return self.inner.collection_dimensions()

    def ensure_collection(self, dimensions: int) -> None:
        self.inner.ensure_collection(dimensions)

    def delete_collection(self) -> None:
        self.inner.delete_collection()

    def count_all(self) -> int:
        return self.inner.count_all()

    def count_document(self, doc_id: str) -> int:
        if self.count_override is not None:
            return self.count_override
        return self.inner.count_document(doc_id)

    def delete_document(self, doc_id: str) -> None:
        self.inner.delete_document(doc_id)

    def document_point_ids(self, doc_id: str) -> set[str]:
        if self.point_ids_override is not None:
            return set(self.point_ids_override)
        return self.inner.document_point_ids(doc_id)

    def upsert_document(self, doc_id: str, points: list[VectorPoint]) -> None:
        self.inner.upsert_document(doc_id, points)

    def query(self, vector: list[float], doc_id: str, top_k: int) -> list[VectorQueryHit]:
        self.queried_doc_ids.append((doc_id, top_k))
        if self.query_hits_override is not None:
            return list(self.query_hits_override)
        target_doc_id = self.force_query_doc_id or doc_id
        return self.inner.query(vector, target_doc_id, top_k)

    def close(self) -> None:
        self.inner.close()


def make_settings(data_dir: Any, **overrides: Any) -> Settings:
    """Build test settings with an explicit fake embedding model by default."""
    values: dict[str, Any] = {
        "environment": "test",
        "data_dir": data_dir,
        "embedding_model": "fake-embed",
    }
    values.update(overrides)
    return Settings(**values)


def make_document(page_texts: list[str], *, doc_byte: int = 0) -> IngestedDocument:
    """Construct a schema-valid in-memory document with exact page spans."""
    text = "\n".join(page_texts)
    pages: list[Page] = []
    offset = 0
    for page_no, page_text in enumerate(page_texts, start=1):
        pages.append(
            Page(
                page_no=page_no,
                text=page_text,
                char_start=offset,
                char_end=offset + len(page_text),
            )
        )
        offset += len(page_text) + 1
    sha = f"{doc_byte % 16**64:064x}"
    return IngestedDocument(
        doc_id=f"doc_{sha}",
        sha256=sha,
        page_count=len(pages),
        parser=ParserInfo(name="pypdfium2", version="test", pdfium_version="test"),
        metadata=DocumentMetadata(original_filename="synthetic.pdf", file_size_bytes=1),
        pages=pages,
        text=text,
        ingested_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def make_chunks(
    page_texts: list[str],
    *,
    max_chars: int = 50,
    overlap_chars: int = 5,
    doc_byte: int = 0,
) -> tuple[IngestedDocument, list[Chunk], ChunkingConfig]:
    document = make_document(page_texts, doc_byte=doc_byte)
    config = ChunkingConfig(max_chars=max_chars, overlap_chars=overlap_chars)
    return document, chunk_document(document, config), config


def fixed_clock(start: datetime | None = None) -> Any:
    """Return a deterministic advancing UTC clock for service tests."""
    state = {"now": start or datetime(2026, 1, 1, tzinfo=UTC)}

    def _clock() -> datetime:
        current = state["now"]
        state["now"] = current + timedelta(microseconds=1)
        return current

    return _clock
