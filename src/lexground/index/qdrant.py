"""Qdrant local embedded adapter for the minimal ``VectorIndex`` interface.

The adapter uses Qdrant's path-based embedded mode (no server or Docker). It
keeps document scoping in the server-side filter, validates collection
dimensions/distance before every operation and maps storage, lock and payload
failures to structured, content-free errors.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from qdrant_client import QdrantClient, models

from lexground.index.vector_index import (
    DISTANCE_NAME,
    VectorPoint,
    VectorQueryHit,
)
from lexground.models import ErrorCode
from lexground.retrieval_models import RetrievalError


class QdrantLocalVectorIndex:
    """Path-backed Qdrant collection implementing ``VectorIndex``."""

    def __init__(self, *, path: Path, collection_name: str) -> None:
        self._path = path
        self._collection_name = collection_name
        self._closed = False
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise RetrievalError(
                ErrorCode.PATH_ESCAPE,
                "Vector index path is not a safe directory.",
            )
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._client: QdrantClient | None = QdrantClient(path=str(path))
        except Exception as exc:  # qdrant local mode raises several exception types
            raise _map_open_error(exc) from exc
        self._harden_permissions()

    def __enter__(self) -> QdrantLocalVectorIndex:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _require_client(self) -> QdrantClient:
        if self._closed or self._client is None:
            raise RetrievalError(ErrorCode.INDEX_ERROR, "Vector index is closed.")
        return self._client

    def _map_error(
        self,
        exc: Exception,
        *,
        default: ErrorCode = ErrorCode.INDEX_ERROR,
    ) -> RetrievalError:
        message = str(exc).lower()
        if "already accessed" in message or "lock" in message:
            return RetrievalError(
                ErrorCode.INDEX_LOCKED,
                "Vector index is locked by another process.",
            )
        if "not found" in message or "does not exist" in message:
            return RetrievalError(
                ErrorCode.INDEX_INCOMPLETE,
                "Vector index collection is missing or incomplete.",
            )
        if isinstance(exc, (json.JSONDecodeError, sqlite3.DatabaseError, KeyError, ValueError)):
            return RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Vector index storage is invalid or corrupt.",
            )
        return RetrievalError(default, "Vector index operation failed.")

    def _collection_params(self) -> tuple[int, str]:
        client = self._require_client()
        info = client.get_collection(self._collection_name)
        vectors = info.config.params.vectors
        if isinstance(vectors, models.VectorParams):
            size = int(vectors.size)
            distance = vectors.distance.value
            return size, distance
        raise RetrievalError(
            ErrorCode.INDEX_CORRUPT,
            "Vector index uses unsupported named or multi-vector configuration.",
        )

    def collection_exists(self) -> bool:
        client = self._require_client()
        try:
            return bool(client.collection_exists(self._collection_name))
        except Exception as exc:
            raise self._map_error(exc) from exc

    def collection_dimensions(self) -> int | None:
        if not self.collection_exists():
            return None
        try:
            size, distance = self._collection_params()
        except RetrievalError:
            raise
        except Exception as exc:
            raise self._map_error(exc) from exc
        if distance != DISTANCE_NAME:
            raise RetrievalError(
                ErrorCode.INDEX_CONFIG_MISMATCH,
                "Vector index distance metric is incompatible with cosine retrieval.",
            )
        return size

    def ensure_collection(self, dimensions: int) -> None:
        if isinstance(dimensions, bool) or not isinstance(dimensions, int) or dimensions <= 0:
            raise RetrievalError(
                ErrorCode.INDEX_CONFIG_MISMATCH,
                "Vector index dimensions must be a positive integer.",
            )
        client = self._require_client()
        if self.collection_exists():
            size, distance = self._collection_params()
            if size != dimensions or distance != DISTANCE_NAME:
                raise RetrievalError(
                    ErrorCode.INDEX_CONFIG_MISMATCH,
                    "Vector index collection dimension or distance is incompatible.",
                )
            return
        try:
            client.create_collection(
                collection_name=self._collection_name,
                vectors_config=models.VectorParams(
                    size=dimensions,
                    distance=models.Distance.COSINE,
                ),
            )
        except Exception as exc:
            raise self._map_error(exc) from exc
        self._harden_permissions()

    def delete_collection(self) -> None:
        client = self._require_client()
        try:
            if client.collection_exists(self._collection_name):
                client.delete_collection(self._collection_name)
        except Exception as exc:
            raise self._map_error(exc) from exc

    def count_all(self) -> int:
        if not self.collection_exists():
            return 0
        client = self._require_client()
        try:
            result = client.count(collection_name=self._collection_name, exact=True)
            return int(result.count)
        except Exception as exc:
            raise self._map_error(exc) from exc

    def count_document(self, doc_id: str) -> int:
        if not self.collection_exists():
            raise RetrievalError(
                ErrorCode.INDEX_INCOMPLETE,
                "Vector index collection is missing or incomplete.",
            )
        client = self._require_client()
        try:
            result = client.count(
                collection_name=self._collection_name,
                count_filter=_document_filter(doc_id),
                exact=True,
            )
            return int(result.count)
        except Exception as exc:
            raise self._map_error(exc) from exc

    def delete_document(self, doc_id: str) -> None:
        if not self.collection_exists():
            return
        client = self._require_client()
        try:
            client.delete(
                collection_name=self._collection_name,
                points_selector=models.FilterSelector(filter=_document_filter(doc_id)),
                wait=True,
            )
        except Exception as exc:
            raise self._map_error(exc) from exc

    def document_point_ids(self, doc_id: str) -> set[str]:
        if not self.collection_exists():
            raise RetrievalError(
                ErrorCode.INDEX_INCOMPLETE,
                "Vector index collection is missing or incomplete.",
            )
        client = self._require_client()
        ids: set[str] = set()
        offset: Any = None
        try:
            while True:
                records, next_offset = client.scroll(
                    collection_name=self._collection_name,
                    scroll_filter=_document_filter(doc_id),
                    limit=256,
                    offset=offset,
                    with_payload=False,
                    with_vectors=False,
                )
                for record in records:
                    record_id = str(record.id)
                    if record_id in ids:
                        raise RetrievalError(
                            ErrorCode.INDEX_CORRUPT,
                            "Vector index contains duplicate point identifiers.",
                        )
                    ids.add(record_id)
                if next_offset is None:
                    break
                offset = next_offset
        except RetrievalError:
            raise
        except Exception as exc:
            raise self._map_error(exc) from exc
        return ids

    def upsert_document(self, doc_id: str, points: list[VectorPoint]) -> None:
        if not points:
            return
        size, _distance = self._collection_params()
        seen: set[str] = set()
        qdrant_points: list[models.PointStruct] = []
        for point in points:
            if point.point_id in seen:
                raise RetrievalError(
                    ErrorCode.INDEX_ERROR,
                    "Vector point identifiers must be unique within a document.",
                )
            seen.add(point.point_id)
            try:
                uuid.UUID(point.point_id)
            except (ValueError, AttributeError, TypeError) as exc:
                raise RetrievalError(
                    ErrorCode.INDEX_ERROR,
                    "Vector point identifier is not a valid UUID.",
                ) from exc
            if point.payload.get("doc_id") != doc_id:
                raise RetrievalError(
                    ErrorCode.INDEX_ERROR,
                    "Vector point payload does not match the target document.",
                )
            if len(point.vector) != size:
                raise RetrievalError(
                    ErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                    "Vector point dimension does not match the collection dimension.",
                )
            vector = _validated_vector(point.vector)
            qdrant_points.append(
                models.PointStruct(
                    id=point.point_id,
                    vector=vector,
                    payload=dict(point.payload),
                )
            )
        client = self._require_client()
        try:
            client.upsert(
                collection_name=self._collection_name,
                points=qdrant_points,
                wait=True,
            )
        except Exception as exc:
            raise self._map_error(exc) from exc

    def query(self, vector: list[float], doc_id: str, top_k: int) -> list[VectorQueryHit]:
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k <= 0:
            raise RetrievalError(ErrorCode.INVALID_TOP_K, "top-k must be a positive integer.")
        if not self.collection_exists():
            raise RetrievalError(
                ErrorCode.INDEX_INCOMPLETE,
                "Vector index collection is missing or incomplete.",
            )
        size, _distance = self._collection_params()
        if len(vector) != size:
            raise RetrievalError(
                ErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                "Query vector dimension does not match the collection dimension.",
            )
        query_vector = _validated_vector(vector)
        client = self._require_client()
        try:
            response = client.query_points(
                collection_name=self._collection_name,
                query=query_vector,
                query_filter=_document_filter(doc_id),
                limit=top_k,
                with_payload=True,
                with_vectors=False,
            )
        except Exception as exc:
            raise self._map_error(exc) from exc
        if len(response.points) > top_k:
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Vector index returned more points than requested.",
            )
        hits: list[VectorQueryHit] = []
        for point in response.points:
            score = float(point.score)
            if not math.isfinite(score):
                raise RetrievalError(
                    ErrorCode.INDEX_CORRUPT,
                    "Vector index returned a non-finite similarity score.",
                )
            payload = point.payload if isinstance(point.payload, dict) else {}
            hits.append(
                VectorQueryHit(
                    point_id=str(point.id),
                    score=score,
                    payload=dict(payload),
                )
            )
        return hits

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        client = self._client
        self._client = None
        if client is not None:
            with contextlib.suppress(Exception):
                client.close()
        self._harden_permissions()

    def _harden_permissions(self) -> None:
        """Best-effort restrictive permissions for the embedded index files."""
        try:
            if not self._path.exists() or self._path.is_symlink():
                return
            os.chmod(self._path, 0o700)
            for child in self._path.rglob("*"):
                if child.is_symlink():
                    continue
                try:
                    if child.is_dir():
                        os.chmod(child, 0o700)
                    else:
                        os.chmod(child, 0o600)
                except OSError:
                    continue
        except OSError:
            return


def _document_filter(doc_id: str) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(
                key="doc_id",
                match=models.MatchValue(value=doc_id),
            )
        ]
    )


def _validated_vector(vector: tuple[float, ...] | list[float]) -> list[float]:
    values: list[float] = []
    for value in vector:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Vector contains a non-numeric value.",
            )
        number = float(value)
        if not math.isfinite(number):
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Vector contains a non-finite value.",
            )
        values.append(number)
    if not values:
        raise RetrievalError(
            ErrorCode.EMBEDDING_INVALID_RESPONSE,
            "Vector must not be empty.",
        )
    return values


def _map_open_error(exc: Exception) -> RetrievalError:
    message = str(exc).lower()
    if "already accessed" in message or "lock" in message:
        return RetrievalError(
            ErrorCode.INDEX_LOCKED,
            "Vector index is locked by another process.",
        )
    if isinstance(exc, (json.JSONDecodeError, sqlite3.DatabaseError, KeyError)):
        return RetrievalError(
            ErrorCode.INDEX_CORRUPT,
            "Vector index storage is invalid or corrupt.",
        )
    return RetrievalError(ErrorCode.INDEX_ERROR, "Vector index could not be opened.")
