"""Offline integration tests for the real embedded Qdrant local adapter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lexground.index.qdrant import QdrantLocalVectorIndex
from lexground.index.vector_index import (
    VectorPoint,
    point_id_for_chunk,
)
from lexground.models import ErrorCode
from lexground.retrieval_models import RetrievalError

COLLECTION = "lexground_chunks"
DOC_A = "doc_" + "a" * 64
DOC_B = "doc_" + "b" * 64
CHUNK_A1 = "chunk_" + "1" * 64
CHUNK_A2 = "chunk_" + "2" * 64
CHUNK_B1 = "chunk_" + "3" * 64


def _error_code(exc_info: pytest.ExceptionInfo[RetrievalError]) -> ErrorCode:
    return exc_info.value.code


def _payload(doc_id: str, chunk_id: str, page_no: int = 1) -> dict[str, object]:
    return {
        "doc_id": doc_id,
        "chunk_id": chunk_id,
        "page_no": page_no,
        "page_char_start": 0,
        "page_char_end": 5,
        "char_start": 0,
        "char_end": 5,
        "sha256": "f" * 64,
    }


def _point(
    doc_id: str,
    chunk_id: str,
    vector: tuple[float, ...],
    *,
    page_no: int = 1,
) -> VectorPoint:
    return VectorPoint(
        point_id=point_id_for_chunk(chunk_id),
        vector=vector,
        payload=_payload(doc_id, chunk_id, page_no),
    )


def test_qdrant_local_persists_points_and_isolates_documents(tmp_path: Path) -> None:
    path = tmp_path / "qdrant"
    with QdrantLocalVectorIndex(path=path, collection_name=COLLECTION) as index:
        assert index.collection_exists() is False
        assert index.collection_dimensions() is None
        assert index.count_all() == 0
        with pytest.raises(RetrievalError) as exc_info:
            index.count_document(DOC_A)
        assert _error_code(exc_info) is ErrorCode.INDEX_INCOMPLETE

        index.ensure_collection(4)
        index.ensure_collection(4)
        assert index.collection_exists() is True
        assert index.collection_dimensions() == 4

        index.upsert_document(
            DOC_A,
            [
                _point(DOC_A, CHUNK_A1, (1.0, 0.0, 0.0, 0.0), page_no=1),
                _point(DOC_A, CHUNK_A2, (0.0, 1.0, 0.0, 0.0), page_no=2),
            ],
        )
        index.upsert_document(
            DOC_B,
            [_point(DOC_B, CHUNK_B1, (1.0, 0.0, 0.0, 0.0), page_no=1)],
        )
        assert index.count_all() == 3
        assert index.count_document(DOC_A) == 2
        assert index.count_document(DOC_B) == 1
        assert index.document_point_ids(DOC_A) == {
            point_id_for_chunk(CHUNK_A1),
            point_id_for_chunk(CHUNK_A2),
        }
        assert index.document_point_ids(DOC_B) == {point_id_for_chunk(CHUNK_B1)}

        hits = index.query([1.0, 0.0, 0.0, 0.0], DOC_A, 2)
        assert len(hits) == 2
        hits_by_id = {hit.point_id: hit for hit in hits}
        assert set(hits_by_id) == {
            point_id_for_chunk(CHUNK_A1),
            point_id_for_chunk(CHUNK_A2),
        }
        assert all(hit.payload["doc_id"] == DOC_A for hit in hits)
        assert hits_by_id[point_id_for_chunk(CHUNK_A1)].score == pytest.approx(1.0)
        assert hits_by_id[point_id_for_chunk(CHUNK_A2)].score == pytest.approx(0.0)

        # Repeating an upsert with deterministic IDs overwrites, never duplicates.
        index.upsert_document(
            DOC_A,
            [_point(DOC_A, CHUNK_A1, (1.0, 0.0, 0.0, 0.0), page_no=1)],
        )
        assert index.count_document(DOC_A) == 2
        assert index.count_all() == 3

        with pytest.raises(RetrievalError) as exc_info:
            index.query([1.0, 0.0, 0.0, 0.0], DOC_A, 0)
        assert _error_code(exc_info) is ErrorCode.INVALID_TOP_K
        with pytest.raises(RetrievalError) as exc_info:
            index.query([1.0, 0.0], DOC_A, 2)
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_DIMENSION_MISMATCH

    with QdrantLocalVectorIndex(path=path, collection_name=COLLECTION) as reopened:
        assert reopened.collection_exists() is True
        assert reopened.collection_dimensions() == 4
        assert reopened.count_all() == 3
        assert reopened.count_document(DOC_A) == 2
        hits = reopened.query([0.0, 1.0, 0.0, 0.0], DOC_A, 5)
        assert len(hits) == 2
        assert {hit.point_id for hit in hits} == {
            point_id_for_chunk(CHUNK_A1),
            point_id_for_chunk(CHUNK_A2),
        }
        reopened.delete_document(DOC_A)
        assert reopened.count_document(DOC_A) == 0
        assert reopened.count_document(DOC_B) == 1
        assert reopened.count_all() == 1
        reopened.delete_document(DOC_A)
        reopened.delete_collection()
        assert reopened.collection_exists() is False
        assert reopened.count_all() == 0
        reopened.close()
        reopened.close()


def test_qdrant_local_rejects_incompatible_config_and_bad_points(tmp_path: Path) -> None:
    path = tmp_path / "qdrant"
    with QdrantLocalVectorIndex(path=path, collection_name=COLLECTION) as index:
        index.ensure_collection(4)
        with pytest.raises(RetrievalError) as exc_info:
            index.ensure_collection(8)
        assert _error_code(exc_info) is ErrorCode.INDEX_CONFIG_MISMATCH
        with pytest.raises(RetrievalError) as exc_info:
            index.ensure_collection(0)
        assert _error_code(exc_info) is ErrorCode.INDEX_CONFIG_MISMATCH

        with pytest.raises(RetrievalError) as exc_info:
            index.upsert_document(
                DOC_A,
                [_point(DOC_A, CHUNK_A1, (1.0, 0.0))],
            )
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_DIMENSION_MISMATCH
        with pytest.raises(RetrievalError) as exc_info:
            index.upsert_document(
                DOC_A,
                [_point(DOC_B, CHUNK_A1, (1.0, 0.0, 0.0, 0.0))],
            )
        assert _error_code(exc_info) is ErrorCode.INDEX_ERROR
        with pytest.raises(RetrievalError) as exc_info:
            index.upsert_document(
                DOC_A,
                [
                    _point(DOC_A, CHUNK_A1, (1.0, 0.0, 0.0, 0.0)),
                    _point(DOC_A, CHUNK_A1, (0.0, 1.0, 0.0, 0.0)),
                ],
            )
        assert _error_code(exc_info) is ErrorCode.INDEX_ERROR
        with pytest.raises(RetrievalError) as exc_info:
            index.upsert_document(
                DOC_A,
                [
                    VectorPoint(
                        point_id="not-a-uuid",
                        vector=(1.0, 0.0, 0.0, 0.0),
                        payload=_payload(DOC_A, CHUNK_A1),
                    )
                ],
            )
        assert _error_code(exc_info) is ErrorCode.INDEX_ERROR
        with pytest.raises(RetrievalError) as exc_info:
            index.upsert_document(
                DOC_A,
                [
                    VectorPoint(
                        point_id=point_id_for_chunk(CHUNK_A1),
                        vector=(float("nan"), 0.0, 0.0, 0.0),
                        payload=_payload(DOC_A, CHUNK_A1),
                    )
                ],
            )
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_INVALID_RESPONSE

        # Explicit collection deletion allows clean recreation with new dimensions.
        index.delete_collection()
        index.ensure_collection(8)
        assert index.collection_dimensions() == 8
        index.upsert_document(DOC_A, [_point(DOC_A, CHUNK_A1, (1.0,) + (0.0,) * 7)])
        assert index.count_document(DOC_A) == 1
        hits = index.query([1.0] + [0.0] * 7, DOC_A, 1)
        assert len(hits) == 1
        assert hits[0].score == pytest.approx(1.0)


def test_qdrant_local_lock_conflict_and_corrupt_storage(tmp_path: Path) -> None:
    path = tmp_path / "qdrant"
    first = QdrantLocalVectorIndex(path=path, collection_name=COLLECTION)
    try:
        first.ensure_collection(4)
        with pytest.raises(RetrievalError) as exc_info:
            QdrantLocalVectorIndex(path=path, collection_name=COLLECTION)
        assert _error_code(exc_info) is ErrorCode.INDEX_LOCKED
    finally:
        first.close()
    with QdrantLocalVectorIndex(path=path, collection_name=COLLECTION) as reopened:
        assert reopened.collection_dimensions() == 4

    corrupt_meta = tmp_path / "corrupt-meta"
    with QdrantLocalVectorIndex(path=corrupt_meta, collection_name=COLLECTION) as index:
        index.ensure_collection(4)
    (corrupt_meta / "meta.json").write_text("{not valid json", encoding="utf-8")
    with pytest.raises(RetrievalError) as exc_info:
        QdrantLocalVectorIndex(path=corrupt_meta, collection_name=COLLECTION)
    assert _error_code(exc_info) is ErrorCode.INDEX_CORRUPT

    corrupt_store = tmp_path / "corrupt-store"
    with QdrantLocalVectorIndex(path=corrupt_store, collection_name=COLLECTION) as index:
        index.ensure_collection(4)
    storage_file = corrupt_store / "collection" / COLLECTION / "storage.sqlite"
    storage_file.write_bytes(b"not a sqlite database")
    with pytest.raises(RetrievalError) as exc_info:
        QdrantLocalVectorIndex(path=corrupt_store, collection_name=COLLECTION)
    assert _error_code(exc_info) is ErrorCode.INDEX_CORRUPT

    # A symlink at the index path is rejected fail-closed.
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(RetrievalError) as exc_info:
        QdrantLocalVectorIndex(path=link, collection_name=COLLECTION)
    assert _error_code(exc_info) is ErrorCode.PATH_ESCAPE
    assert list(target.iterdir()) == []


def test_qdrant_local_hardens_permissions_and_rejects_missing_collection(
    tmp_path: Path,
) -> None:
    path = tmp_path / "qdrant"
    with QdrantLocalVectorIndex(path=path, collection_name=COLLECTION) as index:
        index.ensure_collection(4)
        index.upsert_document(DOC_A, [_point(DOC_A, CHUNK_A1, (1.0, 0.0, 0.0, 0.0))])
        hits = index.query([1.0, 0.0, 0.0, 0.0], DOC_A, 1)
        assert len(hits) == 1
    assert (path.stat().st_mode & 0o777) == 0o700
    for child in path.rglob("*"):
        if child.name == ".lock":
            continue
        mode = child.stat().st_mode & 0o777
        if child.is_dir():
            assert mode == 0o700
        else:
            assert mode == 0o600
    assert (path / "meta.json").is_file()
    meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
    assert "collections" in meta

    missing = tmp_path / "missing"
    with QdrantLocalVectorIndex(path=missing, collection_name=COLLECTION) as index:
        with pytest.raises(RetrievalError) as exc_info:
            index.query([1.0, 0.0, 0.0, 0.0], DOC_A, 1)
        assert _error_code(exc_info) is ErrorCode.INDEX_INCOMPLETE
        with pytest.raises(RetrievalError) as exc_info:
            index.document_point_ids(DOC_A)
        assert _error_code(exc_info) is ErrorCode.INDEX_INCOMPLETE
        index.delete_document(DOC_A)
        index.delete_collection()
