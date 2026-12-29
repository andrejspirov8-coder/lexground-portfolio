"""Minimal vector index interface used by R2 retrieval.

The interface deliberately exposes only the operations LexGround needs:
collection compatibility, document-scoped upsert/delete/query, counts and close.
Qdrant-specific types stay inside the adapter so the service can be tested with a
small fake index and a second vector store is not required.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from lexground.models import ErrorCode
from lexground.retrieval_models import RetrievalError

COLLECTION_NAME = "lexground_chunks"
DISTANCE_NAME = "Cosine"
_POINT_NAMESPACE = uuid.NAMESPACE_URL


@dataclass(frozen=True)
class VectorPoint:
    """One deterministic vector point with minimal provenance payload."""

    point_id: str
    vector: tuple[float, ...]
    payload: dict[str, object]


@dataclass(frozen=True)
class VectorQueryHit:
    """One raw scored point returned by the vector index."""

    point_id: str
    score: float
    payload: dict[str, object]


def point_id_for_chunk(chunk_id: str) -> str:
    """Return the deterministic Qdrant-compatible UUID for a chunk identifier."""
    if not chunk_id.startswith("chunk_") or len(chunk_id) != 70:
        raise RetrievalError(
            ErrorCode.INDEX_ERROR,
            "Cannot derive a point identifier from an invalid chunk identifier.",
        )
    return str(uuid.uuid5(_POINT_NAMESPACE, f"lexground:{chunk_id}"))


class VectorIndex(Protocol):
    """Minimal document-scoped vector index contract."""

    def collection_exists(self) -> bool: ...

    def collection_dimensions(self) -> int | None: ...

    def ensure_collection(self, dimensions: int) -> None: ...

    def delete_collection(self) -> None: ...

    def count_all(self) -> int: ...

    def count_document(self, doc_id: str) -> int: ...

    def delete_document(self, doc_id: str) -> None: ...

    def document_point_ids(self, doc_id: str) -> set[str]: ...

    def upsert_document(self, doc_id: str, points: list[VectorPoint]) -> None: ...

    def query(self, vector: list[float], doc_id: str, top_k: int) -> list[VectorQueryHit]: ...

    def close(self) -> None: ...


class VectorIndexFactory(Protocol):
    """Callable that opens a vector index at a validated local path."""

    def __call__(self, path: Path, collection_name: str) -> VectorIndex: ...
