"""Offline service tests for R2 indexing lifecycle, recovery and isolation."""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from lexground.chunking import chunk_document
from lexground.config import Settings
from lexground.index.qdrant import QdrantLocalVectorIndex
from lexground.index.vector_index import (
    COLLECTION_NAME,
    VectorIndex,
    VectorPoint,
    point_id_for_chunk,
)
from lexground.models import ErrorCode, IngestedDocument
from lexground.retrieval_models import (
    ChunkingConfig,
    IndexState,
    RetrievalError,
)
from lexground.service import LexGroundService
from lexground.storage import QDRANT_DIRNAME, SQLiteStore
from tests.pdf_test_utils import write_pdf
from tests.retrieval_test_utils import (
    FakeEmbeddingProvider,
    IndexWrapper,
    fixed_clock,
    make_settings,
)


def _provider_factory(
    *,
    dimensions: int = 4,
    digest: str = "a" * 64,
    vector_map: dict[str, list[float]] | None = None,
    fail_on_substring: str | None = None,
) -> tuple[Callable[[Settings], FakeEmbeddingProvider], dict[str, Any]]:
    state: dict[str, Any] = {
        "calls": [],
        "fail_on_substring": fail_on_substring,
        "dimensions": dimensions,
        "digest": digest,
        "vector_map": vector_map or {},
        "identity_model_override": None,
    }

    def factory(settings: Settings) -> FakeEmbeddingProvider:
        return FakeEmbeddingProvider(
            model=state["identity_model_override"] or (settings.embedding_model or "fake-embed"),
            digest=state["digest"],
            dimensions=state["dimensions"],
            vector_map=state["vector_map"],
            fail_on_substring=state["fail_on_substring"],
            embed_calls=state["calls"],
        )

    return factory, state


def _ingest_two(
    tmp_path: Path,
    **setting_overrides: Any,
) -> tuple[LexGroundService, IngestedDocument, IngestedDocument, Settings]:
    pdf_a = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha disclosure clause one"], ["beta payment terms"]],
    )
    pdf_b = write_pdf(
        tmp_path / "b.pdf",
        [["alpha alpha trade secret clause"], ["beta payment twin terms"]],
    )
    settings = make_settings(
        tmp_path / "data",
        chunk_max_chars=40,
        chunk_overlap_chars=8,
        **setting_overrides,
    )
    factory, _state = _provider_factory()
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    return service, service.ingest_file(pdf_a), service.ingest_file(pdf_b), settings


def _open_qdrant(data_dir: Path) -> QdrantLocalVectorIndex:
    return QdrantLocalVectorIndex(
        path=data_dir / QDRANT_DIRNAME,
        collection_name=COLLECTION_NAME,
    )


def _expected_chunks(document: IngestedDocument, settings: Settings) -> list[Any]:
    return chunk_document(
        document,
        ChunkingConfig(
            max_chars=settings.chunk_max_chars,
            overlap_chars=settings.chunk_overlap_chars,
        ),
    )


def _payload_for_chunk(chunk: Any) -> dict[str, object]:
    return {
        "doc_id": chunk.doc_id,
        "chunk_id": chunk.chunk_id,
        "page_no": chunk.page_no,
        "page_char_start": chunk.page_char_start,
        "page_char_end": chunk.page_char_end,
        "char_start": chunk.char_start,
        "char_end": chunk.char_end,
        "sha256": chunk.sha256,
    }


def test_index_document_lifecycle_and_provenance(tmp_path: Path) -> None:
    factory, state = _provider_factory()
    pdf_a = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha disclosure clause one"], ["beta payment terms"]],
    )
    settings = make_settings(
        tmp_path / "data",
        chunk_max_chars=40,
        chunk_overlap_chars=8,
        embedding_document_prefix="search_document: ",
        embedding_query_prefix="search_query: ",
    )
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf_a)
    store = SQLiteStore(settings.data_dir)

    initial = service.get_index_status(document.doc_id)
    assert initial.state is IndexState.PENDING
    assert initial.ready is False
    assert initial.chunk_count == 0
    assert initial.point_count is None
    assert initial.updated_at is None
    assert not (settings.data_dir / QDRANT_DIRNAME).exists()

    status = service.index_document(document.doc_id)
    expected_chunks = _expected_chunks(document, settings)
    assert expected_chunks
    assert status.doc_id == document.doc_id
    assert status.state is IndexState.READY
    assert status.ready is True
    assert status.chunk_count == len(expected_chunks)
    assert status.point_count == len(expected_chunks)
    assert status.embedding_model == "fake-embed"
    assert status.model_digest == "a" * 64
    assert status.dimensions == 4
    assert status.chunker_version == "page-window-v1"
    assert (
        status.chunk_config_fingerprint
        == ChunkingConfig(max_chars=40, overlap_chars=8).config_fingerprint
    )
    assert status.embedding_config_fingerprint is not None
    assert status.last_error_code is None
    assert status.updated_at is not None

    stored_chunks = store.get_chunks(document.doc_id)
    assert stored_chunks == expected_chunks
    for chunk in stored_chunks:
        assert chunk.doc_id == document.doc_id
        assert document.text[chunk.char_start : chunk.char_end] == chunk.text
        page = document.pages[chunk.page_no - 1]
        assert page.text[chunk.page_char_start : chunk.page_char_end] == chunk.text
    store.verify_fts_matches_chunks(document.doc_id, stored_chunks)

    meta = store.get_vector_index_meta()
    assert meta is not None
    assert meta.collection_name == COLLECTION_NAME
    assert meta.distance == "Cosine"
    assert meta.dimensions == 4
    assert meta.embedding_model == "fake-embed"
    assert meta.document_prefix == "search_document: "
    assert meta.query_prefix == "search_query: "
    assert meta.embedding_config().document_prefix == "search_document: "
    assert meta.chunking_config() == ChunkingConfig(max_chars=40, overlap_chars=8)

    # The provider receives prefixed document text in bounded batches.
    assert [text for call in state["calls"] for text in call] == [
        "search_document: " + chunk.text for chunk in expected_chunks
    ]

    with _open_qdrant(settings.data_dir) as index:
        assert index.collection_exists() is True
        assert index.collection_dimensions() == 4
        assert index.count_all() == len(expected_chunks)
        assert index.count_document(document.doc_id) == len(expected_chunks)
        assert index.document_point_ids(document.doc_id) == {
            point_id_for_chunk(chunk.chunk_id) for chunk in expected_chunks
        }
        hits = index.query([1.0, 0.0, 0.0, 0.0], document.doc_id, len(expected_chunks))
        assert len(hits) == len(expected_chunks)
        for hit in hits:
            assert set(hit.payload) == {
                "doc_id",
                "chunk_id",
                "page_no",
                "page_char_start",
                "page_char_end",
                "char_start",
                "char_end",
                "sha256",
            }
            assert hit.payload["doc_id"] == document.doc_id

    # Status is persisted and re-verified on a fresh service instance.
    reopened = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    reopened_status = reopened.get_index_status(document.doc_id)
    assert reopened_status.model_dump() == status.model_dump()
    assert store.list_security_events() == []


def test_index_is_idempotent_without_duplicate_vectors(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    first = service.index_document(doc_a.doc_id)
    with _open_qdrant(settings.data_dir) as index:
        first_ids = index.document_point_ids(doc_a.doc_id)
        first_count = index.count_all()
    assert len(first_ids) == first.chunk_count
    assert first_count == first.chunk_count

    second = service.index_document(doc_a.doc_id)
    third = service.index_document(doc_a.doc_id)
    assert second.ready is True
    assert third.ready is True
    assert second.chunk_count == first.chunk_count
    assert third.chunk_count == first.chunk_count

    store = SQLiteStore(settings.data_dir)
    chunks = store.get_chunks(doc_a.doc_id)
    assert len(chunks) == first.chunk_count
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    store.verify_fts_matches_chunks(doc_a.doc_id, chunks)
    with _open_qdrant(settings.data_dir) as index:
        assert index.document_point_ids(doc_a.doc_id) == first_ids
        assert index.count_all() == first_count
        assert index.count_all() == len(first_ids)


def test_documents_are_indexed_isolated_and_rebuild_resets_shared_collection(
    tmp_path: Path,
) -> None:
    service, doc_a, doc_b, settings = _ingest_two(tmp_path)
    status_a = service.index_document(doc_a.doc_id)
    status_b = service.index_document(doc_b.doc_id)
    assert status_a.ready and status_b.ready
    with _open_qdrant(settings.data_dir) as index:
        ids_a = index.document_point_ids(doc_a.doc_id)
        ids_b = index.document_point_ids(doc_b.doc_id)
        assert ids_a.isdisjoint(ids_b)
        assert index.count_all() == len(ids_a) + len(ids_b)
        assert index.count_all() == status_a.chunk_count + status_b.chunk_count

    rebuilt = service.index_document(doc_a.doc_id, rebuild=True)
    assert rebuilt.ready is True
    assert rebuilt.chunk_count == status_a.chunk_count
    with _open_qdrant(settings.data_dir) as index:
        assert index.document_point_ids(doc_a.doc_id) == ids_a
        assert index.document_point_ids(doc_b.doc_id) == set()
        assert index.count_all() == status_a.chunk_count
    # Shared index metadata and other documents' states reset until re-indexed.
    assert service.get_index_status(doc_b.doc_id).state is IndexState.PENDING
    assert service.index_document(doc_b.doc_id).ready is True
    with _open_qdrant(settings.data_dir) as index:
        assert index.document_point_ids(doc_b.doc_id) == ids_b


def test_config_mismatch_rejected_for_index_and_retrieve(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path / "data",
        chunk_max_chars=40,
        chunk_overlap_chars=8,
        embedding_document_prefix="doc: ",
        embedding_query_prefix="query: ",
    )
    factory, _state = _provider_factory()
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    pdf = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha disclosure clause one"], ["beta payment terms"]],
    )
    document = service.ingest_file(pdf)
    assert service.index_document(document.doc_id).ready is True

    def build(
        *,
        embedding_model: str = "fake-embed",
        document_prefix: str = "doc: ",
        query_prefix: str = "query: ",
        chunk_max_chars: int = 40,
        chunk_overlap_chars: int = 8,
        dimensions: int = 4,
        digest: str = "a" * 64,
    ) -> LexGroundService:
        new_settings = make_settings(
            settings.data_dir,
            embedding_model=embedding_model,
            embedding_document_prefix=document_prefix,
            embedding_query_prefix=query_prefix,
            chunk_max_chars=chunk_max_chars,
            chunk_overlap_chars=chunk_overlap_chars,
        )
        new_factory, _ = _provider_factory(dimensions=dimensions, digest=digest)
        return LexGroundService(
            new_settings,
            embedding_provider_factory=new_factory,
            clock=fixed_clock(),
        )

    mismatch_cases = [
        build(chunk_max_chars=41),
        build(document_prefix="changed: "),
        build(query_prefix="changed: "),
        build(embedding_model="other-embed"),
        build(digest="b" * 64),
        build(dimensions=6),
    ]
    for changed in mismatch_cases:
        with pytest.raises(RetrievalError) as index_exc:
            changed.index_document(document.doc_id)
        assert index_exc.value.code is ErrorCode.INDEX_CONFIG_MISMATCH
        with pytest.raises(RetrievalError) as retrieve_exc:
            changed.retrieve(document.doc_id, "alpha")
        assert retrieve_exc.value.code is ErrorCode.INDEX_CONFIG_MISMATCH
        # The stored ready index remains intact under its original configuration.
        assert service.get_index_status(document.doc_id).state is IndexState.READY
        assert service.retrieve(document.doc_id, "alpha").hits

    rebuilt_service = build(
        embedding_model="fake-embed",
        document_prefix="newdoc: ",
        query_prefix="newquery: ",
        chunk_max_chars=42,
        chunk_overlap_chars=6,
        dimensions=6,
        digest="b" * 64,
    )
    rebuilt = rebuilt_service.index_document(document.doc_id, rebuild=True)
    assert rebuilt.ready is True
    assert rebuilt.dimensions == 6
    assert rebuilt.model_digest == "b" * 64
    assert (
        rebuilt.chunk_config_fingerprint
        == ChunkingConfig(max_chars=42, overlap_chars=6).config_fingerprint
    )
    meta = SQLiteStore(settings.data_dir).get_vector_index_meta()
    assert meta is not None
    assert meta.document_prefix == "newdoc: "
    assert meta.query_prefix == "newquery: "
    assert meta.chunk_max_chars == 42
    assert meta.chunk_overlap_chars == 6
    with _open_qdrant(settings.data_dir) as index:
        assert index.collection_dimensions() == 6
        assert index.count_document(document.doc_id) == rebuilt.chunk_count
        assert index.count_all() == rebuilt.chunk_count
    assert rebuilt_service.retrieve(document.doc_id, "alpha").hits


def test_embedding_failure_before_indexing_preserves_prior_ready_index(
    tmp_path: Path,
) -> None:
    factory, state = _provider_factory()
    pdf = write_pdf(tmp_path / "a.pdf", [["alpha alpha disclosure clause"]])
    settings = make_settings(tmp_path / "data", chunk_max_chars=40, chunk_overlap_chars=8)
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    ready = service.index_document(document.doc_id)
    assert ready.ready is True

    state["fail_on_substring"] = "alpha"
    with pytest.raises(RetrievalError) as exc_info:
        service.index_document(document.doc_id)
    assert exc_info.value.code is ErrorCode.EMBEDDING_UNAVAILABLE
    status = service.get_index_status(document.doc_id)
    assert status.state is IndexState.READY
    assert status.chunk_count == ready.chunk_count
    with _open_qdrant(settings.data_dir) as index:
        assert index.count_document(document.doc_id) == ready.chunk_count

    # Retrieval still works with a healthy provider because the index was untouched.
    state["fail_on_substring"] = None
    response = service.retrieve(document.doc_id, "alpha")
    assert response.hits


def test_initial_embedding_failure_leaves_document_recoverable(tmp_path: Path) -> None:
    factory, state = _provider_factory(fail_on_substring="alpha")
    pdf = write_pdf(tmp_path / "a.pdf", [["alpha alpha disclosure clause"]])
    settings = make_settings(tmp_path / "data", chunk_max_chars=40, chunk_overlap_chars=8)
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    with pytest.raises(RetrievalError) as exc_info:
        service.index_document(document.doc_id)
    assert exc_info.value.code is ErrorCode.EMBEDDING_UNAVAILABLE
    status = service.get_index_status(document.doc_id)
    assert status.state is IndexState.PENDING
    assert status.ready is False

    state["fail_on_substring"] = None
    recovered = service.index_document(document.doc_id)
    assert recovered.state is IndexState.READY
    assert recovered.last_error_code is None


def test_failure_between_vector_write_and_sqlite_completion_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, doc_a, doc_b, settings = _ingest_two(tmp_path)
    ready_a = service.index_document(doc_a.doc_id)
    assert ready_a.ready is True
    store = SQLiteStore(settings.data_dir)
    original_complete = SQLiteStore.complete_index
    calls = {"count": 0}

    def failing_complete(self: SQLiteStore, *args: Any, **kwargs: Any) -> None:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RetrievalError(ErrorCode.INDEX_ERROR, "Injected completion failure.")
        original_complete(self, *args, **kwargs)

    monkeypatch.setattr(SQLiteStore, "complete_index", failing_complete)
    with pytest.raises(RetrievalError) as exc_info:
        service.index_document(doc_b.doc_id)
    assert exc_info.value.code is ErrorCode.INDEX_ERROR
    failed = service.get_index_status(doc_b.doc_id)
    assert failed.state is IndexState.FAILED
    assert failed.ready is False
    assert failed.last_error_code == "index_error"
    assert store.get_chunks(doc_b.doc_id) == []
    with _open_qdrant(settings.data_dir) as index:
        assert index.count_document(doc_b.doc_id) == 0
        assert index.count_document(doc_a.doc_id) == ready_a.chunk_count
    with pytest.raises(RetrievalError) as missing_exc:
        service.retrieve(doc_b.doc_id, "alpha")
    assert missing_exc.value.code is ErrorCode.INDEX_NOT_READY

    # The next clean attempt recovers the failed document.
    recovered = service.index_document(doc_b.doc_id)
    assert recovered.state is IndexState.READY
    assert recovered.last_error_code is None
    assert store.get_chunks(doc_b.doc_id)
    assert service.retrieve(doc_b.doc_id, "alpha").hits


def test_incomplete_upsert_count_fails_closed_and_recovers(tmp_path: Path) -> None:
    factory, _state = _provider_factory()
    pdf = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha disclosure clause one"], ["beta payment terms"]],
    )
    settings = make_settings(tmp_path / "data", chunk_max_chars=30, chunk_overlap_chars=5)

    def strict_factory(path: Path, collection_name: str) -> VectorIndex:
        return QdrantLocalVectorIndex(path=path, collection_name=collection_name)

    def count_mismatch_factory(path: Path, collection_name: str) -> VectorIndex:
        inner = QdrantLocalVectorIndex(path=path, collection_name=collection_name)
        wrapper = IndexWrapper(inner=inner)
        original_upsert = inner.upsert_document

        def upsert_then_arm_override(doc_id: str, points: list[VectorPoint]) -> None:
            original_upsert(doc_id, points)
            wrapper.count_override = max(len(points) - 1, 0)

        inner.upsert_document = upsert_then_arm_override  # type: ignore[method-assign]
        return wrapper

    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        vector_index_factory=count_mismatch_factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    expected = _expected_chunks(document, settings)
    assert len(expected) > 1

    with pytest.raises(RetrievalError) as exc_info:
        service.index_document(document.doc_id)
    assert exc_info.value.code is ErrorCode.INDEX_INCOMPLETE
    status = service.get_index_status(document.doc_id)
    assert status.state is IndexState.FAILED
    assert status.last_error_code == "index_incomplete"
    with _open_qdrant(settings.data_dir) as index:
        assert index.count_document(document.doc_id) == 0

    service._vector_index_factory = strict_factory
    recovered = service.index_document(document.doc_id)
    assert recovered.state is IndexState.READY
    assert recovered.chunk_count == len(expected)


def test_stale_indexing_state_is_recovered_as_failed(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    ready = service.index_document(doc_a.doc_id)
    assert ready.chunk_count > 0
    store = SQLiteStore(settings.data_dir)
    meta = store.get_vector_index_meta()
    assert meta is not None
    # Simulate a process dying after setting "indexing".
    store.set_indexing(
        doc_a.doc_id,
        embedding_config=meta.embedding_config(),
        chunking_config=meta.chunking_config(),
        now=service._now(),
    )
    with pytest.raises(RetrievalError) as exc_info:
        service.retrieve(doc_a.doc_id, "alpha")
    assert exc_info.value.code is ErrorCode.INDEX_NOT_READY
    status = service.get_index_status(doc_a.doc_id)
    assert status.state is IndexState.FAILED
    assert status.last_error_code == "index_interrupted"
    assert status.chunk_count == 0
    with _open_qdrant(settings.data_dir) as index:
        assert index.count_document(doc_a.doc_id) == 0
    assert service.index_document(doc_a.doc_id).state is IndexState.READY


def test_stale_indexing_without_qdrant_path_is_marked_interrupted(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    service.index_document(doc_a.doc_id)
    store = SQLiteStore(settings.data_dir)
    meta = store.get_vector_index_meta()
    assert meta is not None
    store.set_indexing(
        doc_a.doc_id,
        embedding_config=meta.embedding_config(),
        chunking_config=meta.chunking_config(),
        now=service._now(),
    )
    shutil.rmtree(settings.data_dir / QDRANT_DIRNAME)
    status = service.get_index_status(doc_a.doc_id)
    assert status.state is IndexState.FAILED
    assert status.last_error_code == "index_interrupted"
    assert status.point_count is None
    # Missing vector storage requires the explicit rebuild path.
    with pytest.raises(RetrievalError) as index_exc:
        service.index_document(doc_a.doc_id)
    assert index_exc.value.code is ErrorCode.INDEX_INCOMPLETE
    assert service.index_document(doc_a.doc_id, rebuild=True).ready is True


def test_missing_collection_marks_ready_document_failed_and_recovers(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    ready = service.index_document(doc_a.doc_id)
    assert ready.ready is True
    with _open_qdrant(settings.data_dir) as index:
        index.delete_collection()
        assert index.collection_exists() is False
    with pytest.raises(RetrievalError) as exc_info:
        service.retrieve(doc_a.doc_id, "alpha")
    assert exc_info.value.code is ErrorCode.INDEX_INCOMPLETE
    status = service.get_index_status(doc_a.doc_id)
    assert status.state is IndexState.FAILED
    assert status.last_error_code == "index_incomplete"
    with pytest.raises(RetrievalError) as index_exc:
        service.index_document(doc_a.doc_id)
    assert index_exc.value.code is ErrorCode.INDEX_INCOMPLETE
    assert service.index_document(doc_a.doc_id, rebuild=True).ready is True


def test_partial_and_extra_points_fail_closed_and_recover(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    ready = service.index_document(doc_a.doc_id)
    assert ready.chunk_count > 1
    store = SQLiteStore(settings.data_dir)
    chunks = store.get_chunks(doc_a.doc_id)

    # Partial set: only the first chunk remains in the collection.
    with _open_qdrant(settings.data_dir) as index:
        index.delete_document(doc_a.doc_id)
        index.upsert_document(
            doc_a.doc_id,
            [
                VectorPoint(
                    point_id=point_id_for_chunk(chunks[0].chunk_id),
                    vector=(1.0, 0.0, 0.0, 0.0),
                    payload=_payload_for_chunk(chunks[0]),
                )
            ],
        )
        assert index.count_document(doc_a.doc_id) == 1
    with pytest.raises(RetrievalError) as exc_info:
        service.retrieve(doc_a.doc_id, "alpha")
    assert exc_info.value.code is ErrorCode.INDEX_INCOMPLETE
    status = service.get_index_status(doc_a.doc_id)
    assert status.state is IndexState.FAILED
    assert status.last_error_code == "index_incomplete"
    assert service.index_document(doc_a.doc_id).ready is True

    # Extra point in the requested document scope is corruption/stale state.
    extra_chunk_id = "chunk_" + "f" * 64
    with _open_qdrant(settings.data_dir) as index:
        index.upsert_document(
            doc_a.doc_id,
            [
                VectorPoint(
                    point_id=point_id_for_chunk(extra_chunk_id),
                    vector=(0.0, 1.0, 0.0, 0.0),
                    payload={
                        **_payload_for_chunk(chunks[0]),
                        "chunk_id": extra_chunk_id,
                    },
                )
            ],
        )
        assert index.count_document(doc_a.doc_id) == len(chunks) + 1
    with pytest.raises(RetrievalError) as exc_info:
        service.retrieve(doc_a.doc_id, "alpha")
    assert exc_info.value.code is ErrorCode.INDEX_CORRUPT
    assert service.get_index_status(doc_a.doc_id).state is IndexState.FAILED
    assert service.index_document(doc_a.doc_id, rebuild=True).ready is True


def test_meta_missing_with_existing_collection_fails_closed(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    service.index_document(doc_a.doc_id)
    store = SQLiteStore(settings.data_dir)
    connection = sqlite3.connect(store.database_path)
    try:
        connection.execute("DELETE FROM vector_index_meta")
        connection.execute("UPDATE index_state SET state = 'failed'")
        connection.commit()
    finally:
        connection.close()
    # A fresh index without metadata but non-empty collection is corrupt.
    with pytest.raises(RetrievalError) as exc_info:
        service.index_document(doc_a.doc_id)
    assert exc_info.value.code is ErrorCode.INDEX_CORRUPT
    # Explicit rebuild is the documented recovery path.
    assert service.index_document(doc_a.doc_id, rebuild=True).ready is True


def test_lock_conflict_is_structured_and_persistence_survives_restart(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    ready = service.index_document(doc_a.doc_id)
    assert ready.ready is True

    holder = _open_qdrant(settings.data_dir)
    try:
        with pytest.raises(RetrievalError) as index_exc:
            service.index_document(doc_a.doc_id)
        assert index_exc.value.code is ErrorCode.INDEX_LOCKED
        with pytest.raises(RetrievalError) as fetch_exc:
            service.retrieve(doc_a.doc_id, "alpha")
        assert fetch_exc.value.code is ErrorCode.INDEX_LOCKED
        with pytest.raises(RetrievalError) as status_exc:
            service.get_index_status(doc_a.doc_id)
        assert status_exc.value.code is ErrorCode.INDEX_LOCKED
    finally:
        holder.close()

    # Restart: new service reads persisted Qdrant points and SQLite state.
    factory, _state = _provider_factory()
    restarted = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    status = restarted.get_index_status(doc_a.doc_id)
    assert status.state is IndexState.READY
    assert status.chunk_count == ready.chunk_count
    response = restarted.retrieve(doc_a.doc_id, "alpha")
    assert response.hits
    assert all(hit.doc_id == doc_a.doc_id for hit in response.hits)


def test_missing_embedding_model_and_provider_errors_are_structured(tmp_path: Path) -> None:
    pdf = write_pdf(tmp_path / "a.pdf", [["alpha alpha disclosure clause"]])
    settings = Settings(
        environment="test",
        data_dir=tmp_path / "data",
        chunk_max_chars=40,
        chunk_overlap_chars=8,
    )
    service = LexGroundService(settings, clock=fixed_clock())
    document = service.ingest_file(pdf)
    with pytest.raises(RetrievalError) as exc_info:
        service.index_document(document.doc_id)
    assert exc_info.value.code is ErrorCode.EMBEDDING_MODEL_NOT_CONFIGURED
    with pytest.raises(RetrievalError) as retrieve_exc:
        service.retrieve(document.doc_id, "alpha")
    assert retrieve_exc.value.code is ErrorCode.EMBEDDING_MODEL_NOT_CONFIGURED
    # Lexical retrieval works without any embedding model or vector index.
    lexical = service.retrieve(document.doc_id, "alpha", method="lexical")
    assert lexical.hits
    assert not (settings.data_dir / QDRANT_DIRNAME).exists()

    configured = make_settings(tmp_path / "data", chunk_max_chars=40, chunk_overlap_chars=8)

    def broken_factory(_settings: Settings) -> FakeEmbeddingProvider:
        raise RuntimeError("factory exploded with secret")

    broken = LexGroundService(configured, embedding_provider_factory=broken_factory)
    with pytest.raises(RetrievalError) as provider_exc:
        broken.index_document(document.doc_id)
    assert provider_exc.value.code is ErrorCode.EMBEDDING_PROVIDER_ERROR
    assert "secret" not in provider_exc.value.message

    mutating = {"identity_model": "different-embed"}

    def mismatch_factory(_settings: Settings) -> FakeEmbeddingProvider:
        return FakeEmbeddingProvider(model=mutating["identity_model"])

    mismatch = LexGroundService(configured, embedding_provider_factory=mismatch_factory)
    with pytest.raises(RetrievalError) as identity_exc:
        mismatch.index_document(document.doc_id)
    assert identity_exc.value.code is ErrorCode.EMBEDDING_INVALID_RESPONSE


def test_embedding_batches_are_bounded_and_prefixed(tmp_path: Path) -> None:
    factory, state = _provider_factory()
    pdf = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha alpha one"], ["alpha beta two"], ["gamma delta three"]],
    )
    settings = make_settings(
        tmp_path / "data",
        chunk_max_chars=10,
        chunk_overlap_chars=2,
        embedding_batch_size=2,
        embedding_document_prefix="doc: ",
        embedding_query_prefix="qry: ",
    )
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    ready = service.index_document(document.doc_id)
    assert ready.ready is True
    expected_chunks = _expected_chunks(document, settings)
    assert len(expected_chunks) > 2
    calls = state["calls"]
    assert len(calls) == (len(expected_chunks) + 1) // 2
    assert all(1 <= len(call) <= 2 for call in calls)
    assert [text for call in calls for text in call] == [
        "doc: " + chunk.text for chunk in expected_chunks
    ]

    state["calls"].clear()
    response = service.retrieve(document.doc_id, "  alpha beta  ")
    assert response.hits
    assert state["calls"] == [["qry: alpha beta"]]
    assert response.query_sha256
    assert response.embedding_model == "fake-embed"
    assert response.model_digest == "a" * 64


def test_failed_qdrant_write_marks_failed_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory, state = _provider_factory()
    pdf = write_pdf(tmp_path / "a.pdf", [["alpha alpha disclosure clause"]])
    settings = make_settings(tmp_path / "data", chunk_max_chars=40, chunk_overlap_chars=8)
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    original_upsert = QdrantLocalVectorIndex.upsert_document

    def failing_upsert(self: QdrantLocalVectorIndex, doc_id: str, points: Any) -> None:
        raise RetrievalError(ErrorCode.INDEX_ERROR, "Vector write failed.")

    monkeypatch.setattr(QdrantLocalVectorIndex, "upsert_document", failing_upsert)
    with pytest.raises(RetrievalError) as exc_info:
        service.index_document(document.doc_id)
    assert exc_info.value.code is ErrorCode.INDEX_ERROR
    status = service.get_index_status(document.doc_id)
    assert status.state is IndexState.FAILED
    assert status.last_error_code == "index_error"
    monkeypatch.setattr(QdrantLocalVectorIndex, "upsert_document", original_upsert)
    assert service.index_document(document.doc_id).ready is True
    assert state["calls"]


def test_usage_errors_do_not_mutate_state(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    for bad_id in ("bad", "doc_short", "../doc", ""):
        with pytest.raises(RetrievalError) as exc_info:
            service.index_document(bad_id)
        assert exc_info.value.code is ErrorCode.INVALID_DOCUMENT_ID
        with pytest.raises(RetrievalError) as status_exc:
            service.get_index_status(bad_id)
        assert status_exc.value.code is ErrorCode.INVALID_DOCUMENT_ID
        with pytest.raises(RetrievalError) as retrieve_exc:
            service.retrieve(bad_id, "alpha")
        assert retrieve_exc.value.code is ErrorCode.INVALID_DOCUMENT_ID
    missing = "doc_" + "f" * 64
    with pytest.raises(RetrievalError) as missing_exc:
        service.index_document(missing)
    assert missing_exc.value.code is ErrorCode.DOCUMENT_NOT_FOUND
    with pytest.raises(RetrievalError) as missing_status:
        service.get_index_status(missing)
    assert missing_status.value.code is ErrorCode.DOCUMENT_NOT_FOUND
    assert service.get_index_status(doc_a.doc_id).state is IndexState.PENDING
    assert not (settings.data_dir / QDRANT_DIRNAME).exists()


def test_index_meta_contains_no_document_text_and_records_config(tmp_path: Path) -> None:
    service, doc_a, _doc_b, settings = _ingest_two(tmp_path)
    service.index_document(doc_a.doc_id)
    meta = SQLiteStore(settings.data_dir).get_vector_index_meta()
    assert meta is not None
    serialized = json.dumps(meta.model_dump(mode="json"))
    assert "alpha" not in serialized
    assert "disclosure" not in serialized
    assert doc_a.doc_id not in serialized
    for key in (
        "embedding_model",
        "model_digest",
        "dimensions",
        "document_prefix",
        "query_prefix",
        "embedding_config_fingerprint",
        "chunker_version",
        "chunk_config_fingerprint",
    ):
        assert key in serialized
