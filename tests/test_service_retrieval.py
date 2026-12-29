"""Offline tests for semantic retrieval, scope/provenance validation and lexical BM25."""

from __future__ import annotations

import math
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
    VectorQueryHit,
    point_id_for_chunk,
)
from lexground.models import ErrorCode, IngestedDocument
from lexground.retrieval_models import (
    Chunk,
    ChunkingConfig,
    IndexState,
    RetrievalError,
    RetrievalResponse,
    sha256_text,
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
        "vector_map": vector_map if vector_map is not None else {},
    }

    def factory(settings: Settings) -> FakeEmbeddingProvider:
        return FakeEmbeddingProvider(
            model=settings.embedding_model or "fake-embed",
            digest=state["digest"],
            dimensions=state["dimensions"],
            vector_map=state["vector_map"],
            fail_on_substring=state["fail_on_substring"],
            embed_calls=state["calls"],
        )

    return factory, state


def _settings(data_dir: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "chunk_max_chars": 100,
        "chunk_overlap_chars": 10,
        "embedding_document_prefix": "doc: ",
        "embedding_query_prefix": "qry: ",
    }
    values.update(overrides)
    return make_settings(data_dir, **values)


def _payload_for(chunk: Chunk) -> dict[str, object]:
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


def _raw_hit(
    chunk: Chunk,
    score: float = 1.0,
    *,
    point_id: str | None = None,
    payload: dict[str, object] | None = None,
) -> VectorQueryHit:
    return VectorQueryHit(
        point_id=point_id if point_id is not None else point_id_for_chunk(chunk.chunk_id),
        score=score,
        payload=_payload_for(chunk) if payload is None else payload,
    )


def _chunks_for(document: IngestedDocument, settings: Settings) -> list[Chunk]:
    return chunk_document(
        document,
        ChunkingConfig(
            max_chars=settings.chunk_max_chars,
            overlap_chars=settings.chunk_overlap_chars,
        ),
    )


def test_semantic_retrieval_ranking_ties_and_response_contract(tmp_path: Path) -> None:
    vector_map: dict[str, list[float]] = {}
    factory, state = _provider_factory(vector_map=vector_map)
    pdf = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha clause"], ["alpha beta clause"], ["gamma delta clause"]],
    )
    settings = _settings(tmp_path / "data")
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    ready = service.index_document(document.doc_id)
    chunks = _chunks_for(document, settings)
    assert len(chunks) == 3
    assert ready.chunk_count == 3

    # Chunks 0 and 1 tie at cosine 1.0 with the query; chunk 2 is orthogonal.
    vector_map["doc: " + chunks[0].text] = [1.0, 0.0, 0.0, 0.0]
    vector_map["doc: " + chunks[1].text] = [1.0, 0.0, 0.0, 0.0]
    vector_map["doc: " + chunks[2].text] = [0.0, 1.0, 0.0, 0.0]
    vector_map["qry: alpha"] = [1.0, 0.0, 0.0, 0.0]

    # Re-index so the controlled vectors are stored.
    assert service.index_document(document.doc_id).ready is True
    response = service.retrieve(document.doc_id, "  alpha  ", top_k=5)
    assert isinstance(response, RetrievalResponse)
    assert response.doc_id == document.doc_id
    assert response.method == "semantic"
    assert response.top_k == 5
    assert response.query_sha256 == sha256_text("alpha")
    assert response.score_kind == "cosine_similarity"
    assert response.embedding_model == "fake-embed"
    assert response.model_digest == "a" * 64
    assert [hit.rank for hit in response.hits] == [1, 2, 3, 4, 5][: len(response.hits)]
    assert [hit.chunk_id for hit in response.hits[:2]] == [
        chunks[0].chunk_id,
        chunks[1].chunk_id,
    ]
    # Ties break by page number, then page offset, then chunk id.
    assert response.hits[0].score == pytest.approx(1.0)
    assert response.hits[1].score == pytest.approx(1.0)
    assert response.hits[0].page_no == 1
    assert response.hits[1].page_no == 2
    assert response.hits[2].score == pytest.approx(0.0)
    for hit, chunk in zip(response.hits, chunks, strict=True):
        assert hit.doc_id == document.doc_id
        assert hit.chunk_id == chunk.chunk_id
        page = document.pages[hit.page_no - 1]
        assert page.text[hit.page_char_start : hit.page_char_end] == hit.text
        assert document.text[hit.char_start : hit.char_end] == hit.text
        assert hit.sha256 == chunk.sha256

    limited = service.retrieve(document.doc_id, "alpha", top_k=2)
    assert len(limited.hits) == 2
    assert [hit.chunk_id for hit in limited.hits] == [
        chunks[0].chunk_id,
        chunks[1].chunk_id,
    ]
    single = service.retrieve(document.doc_id, "alpha", top_k=1)
    assert single.hits[0].chunk_id == chunks[0].chunk_id
    assert state["calls"][-1] == ["qry: alpha"]
    assert SQLiteStore(settings.data_dir).list_security_events() == []


def test_semantic_retrieval_validation_errors_and_unindexed_document(tmp_path: Path) -> None:
    factory, _state = _provider_factory()
    pdf = write_pdf(tmp_path / "a.pdf", [["alpha alpha clause"]])
    settings = _settings(tmp_path / "data")
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)

    with pytest.raises(RetrievalError) as exc_info:
        service.retrieve(document.doc_id, "alpha")
    assert exc_info.value.code is ErrorCode.INDEX_NOT_READY
    assert not (settings.data_dir / QDRANT_DIRNAME).exists()

    service.index_document(document.doc_id)
    invalid_calls: list[tuple[tuple[Any, ...], dict[str, Any], ErrorCode]] = [
        (("bad", "alpha"), {}, ErrorCode.INVALID_DOCUMENT_ID),
        (("doc_" + "f" * 64, "alpha"), {}, ErrorCode.DOCUMENT_NOT_FOUND),
        ((document.doc_id, ""), {}, ErrorCode.INVALID_QUERY),
        ((document.doc_id, "   "), {}, ErrorCode.INVALID_QUERY),
        ((document.doc_id, "x" * 2001), {}, ErrorCode.INVALID_QUERY),
        ((document.doc_id, "alpha"), {"top_k": 0}, ErrorCode.INVALID_TOP_K),
        ((document.doc_id, "alpha"), {"top_k": 51}, ErrorCode.INVALID_TOP_K),
        ((document.doc_id, "alpha"), {"top_k": True}, ErrorCode.INVALID_TOP_K),
        ((document.doc_id, "alpha"), {"method": "hybrid"}, ErrorCode.INVALID_METHOD),
        ((document.doc_id, "alpha"), {"method": "SEMANTIC"}, ErrorCode.INVALID_METHOD),
    ]
    for args, kwargs, code in invalid_calls:
        with pytest.raises(RetrievalError) as call_exc:
            service.retrieve(*args, **kwargs)
        assert call_exc.value.code is code
    record = SQLiteStore(settings.data_dir).get_index_record(document.doc_id)
    assert record is not None
    assert record.state is IndexState.READY


def test_semantic_query_embedding_failures_fail_closed(tmp_path: Path) -> None:
    vector_map: dict[str, list[float]] = {}
    factory, state = _provider_factory(vector_map=vector_map)
    pdf = write_pdf(tmp_path / "a.pdf", [["alpha alpha clause"]])
    settings = _settings(tmp_path / "data")
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    service.index_document(document.doc_id)
    chunks = _chunks_for(document, settings)
    vector_map["doc: " + chunks[0].text] = [1.0, 0.0, 0.0, 0.0]
    service.index_document(document.doc_id)

    # Wrong query vector dimension fails closed with structured error.
    vector_map["qry: alpha"] = [1.0, 0.0]
    with pytest.raises(RetrievalError) as dim_exc:
        service.retrieve(document.doc_id, "alpha")
    assert dim_exc.value.code is ErrorCode.EMBEDDING_DIMENSION_MISMATCH

    # Wrong number of query vectors is rejected as an invalid provider response.
    class TwoVectorProvider(FakeEmbeddingProvider):
        def embed(self, texts: Any) -> list[list[float]]:
            if list(texts) == ["qry: two"]:
                return [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
            return super().embed(texts)

    def two_vector_factory(settings_arg: Settings) -> FakeEmbeddingProvider:
        return TwoVectorProvider(
            model=settings_arg.embedding_model or "fake-embed",
            dimensions=4,
            vector_map=vector_map,
        )

    second = LexGroundService(
        settings,
        embedding_provider_factory=two_vector_factory,
        clock=fixed_clock(),
    )
    with pytest.raises(RetrievalError) as count_exc:
        second.retrieve(document.doc_id, "two")
    assert count_exc.value.code is ErrorCode.EMBEDDING_INVALID_RESPONSE

    # Provider outage during query is structured and never returns hits.
    state["fail_on_substring"] = "alpha"
    with pytest.raises(RetrievalError) as outage_exc:
        service.retrieve(document.doc_id, "alpha")
    assert outage_exc.value.code is ErrorCode.EMBEDDING_UNAVAILABLE


def test_semantic_corrupt_qdrant_storage_fails_closed(tmp_path: Path) -> None:
    factory, _state = _provider_factory()
    pdf = write_pdf(tmp_path / "a.pdf", [["alpha alpha clause"]])
    settings = _settings(tmp_path / "data")
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    service.index_document(document.doc_id)
    (settings.data_dir / QDRANT_DIRNAME / "meta.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(RetrievalError) as exc_info:
        service.retrieve(document.doc_id, "alpha")
    assert exc_info.value.code is ErrorCode.INDEX_CORRUPT


def _build_security_env(
    tmp_path: Path,
) -> tuple[
    LexGroundService,
    IngestedDocument,
    IngestedDocument,
    Settings,
    dict[str, Any],
    SQLiteStore,
]:
    factory, state = _provider_factory()
    pdf_a = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha confidential clause"], ["beta beta payment clause"]],
    )
    pdf_b = write_pdf(
        tmp_path / "b.pdf",
        [["alpha alpha trade secret clause"], ["beta beta twin payment clause"]],
    )
    settings = _settings(
        tmp_path / "data",
        chunk_max_chars=100,
        chunk_overlap_chars=10,
    )
    # Each service operation opens a fresh wrapper; mutable config applies to
    # every wrapper so a test can arm an override before the next call.
    config: dict[str, Any] = {
        "force_query_doc_id": None,
        "query_hits_override": None,
        "count_override": None,
        "point_ids_override": None,
        "wrappers": [],
    }

    def vector_index_factory(path: Path, collection_name: str) -> VectorIndex:
        inner = QdrantLocalVectorIndex(path=path, collection_name=collection_name)
        wrapper = IndexWrapper(
            inner=inner,
            force_query_doc_id=config["force_query_doc_id"],
            query_hits_override=(
                list(config["query_hits_override"])
                if config["query_hits_override"] is not None
                else None
            ),
            count_override=config["count_override"],
            point_ids_override=config["point_ids_override"],
        )
        config["wrappers"].append(wrapper)
        return wrapper

    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        vector_index_factory=vector_index_factory,
        clock=fixed_clock(),
    )
    doc_a = service.ingest_file(pdf_a)
    doc_b = service.ingest_file(pdf_b)
    assert service.index_document(doc_a.doc_id).ready is True
    assert service.index_document(doc_b.doc_id).ready is True
    state["wrapper_config"] = config
    return service, doc_a, doc_b, settings, state, SQLiteStore(settings.data_dir)


def test_semantic_retrieval_is_document_scoped_for_twin_documents(tmp_path: Path) -> None:
    service, doc_a, doc_b, _settings_value, _state, store = _build_security_env(tmp_path)
    chunks_a = store.get_chunks(doc_a.doc_id)
    chunks_b = store.get_chunks(doc_b.doc_id)
    assert len(chunks_a) == 2
    assert len(chunks_b) == 2

    for doc, chunks in ((doc_a, chunks_a), (doc_b, chunks_b)):
        response = service.retrieve(doc.doc_id, "alpha", top_k=5)
        assert response.hits
        assert {hit.doc_id for hit in response.hits} == {doc.doc_id}
        assert {hit.chunk_id for hit in response.hits} <= {chunk.chunk_id for chunk in chunks}
        assert {hit.text for hit in response.hits}.isdisjoint(
            {chunk.text for chunk in (chunks_b if doc is doc_a else chunks_a)}
        )
    assert store.list_security_events() == []


def test_semantic_scope_and_provenance_violations_record_security_events(
    tmp_path: Path,
) -> None:
    service, doc_a, doc_b, _settings_value, state, store = _build_security_env(tmp_path)
    config = state["wrapper_config"]
    chunks_a = store.get_chunks(doc_a.doc_id)
    assert len(chunks_a) == 2
    chunk0, chunk1 = chunks_a
    events_before = store.list_security_events()
    assert events_before == []

    # 1. Simulated filter bypass returns another document's valid hits.
    config["force_query_doc_id"] = doc_b.doc_id
    with pytest.raises(RetrievalError) as scope_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert scope_exc.value.code is ErrorCode.RETRIEVAL_SCOPE_VIOLATION
    config["force_query_doc_id"] = None

    # 2. Malformed payload schema (missing key).
    config["query_hits_override"] = [
        _raw_hit(chunk0, payload={"doc_id": doc_a.doc_id}),
        _raw_hit(chunk1),
    ]
    with pytest.raises(RetrievalError) as schema_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert schema_exc.value.code is ErrorCode.RETRIEVAL_PROVENANCE_FAILURE

    # 3. Non-dict payload is rejected.
    config["query_hits_override"] = [
        VectorQueryHit(
            point_id=point_id_for_chunk(chunk0.chunk_id),
            score=1.0,
            payload=[],  # type: ignore[arg-type]
        ),
        _raw_hit(chunk1),
    ]
    with pytest.raises(RetrievalError) as nondict_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert nondict_exc.value.code is ErrorCode.RETRIEVAL_PROVENANCE_FAILURE

    # 4. Payload references a chunk that is not in this document's verified set.
    unknown_chunk_id = "chunk_" + "e" * 64
    unknown_payload = _payload_for(chunk0) | {"chunk_id": unknown_chunk_id}
    config["query_hits_override"] = [
        _raw_hit(
            chunk0,
            point_id=point_id_for_chunk(unknown_chunk_id),
            payload=unknown_payload,
        ),
        _raw_hit(chunk1),
    ]
    with pytest.raises(RetrievalError) as unknown_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert unknown_exc.value.code is ErrorCode.RETRIEVAL_PROVENANCE_FAILURE

    # 5. Point id does not match the deterministic id for the referenced chunk.
    config["query_hits_override"] = [
        _raw_hit(
            chunk0,
            point_id=point_id_for_chunk(chunk1.chunk_id),
        ),
        _raw_hit(chunk1),
    ]
    with pytest.raises(RetrievalError) as point_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert point_exc.value.code is ErrorCode.RETRIEVAL_PROVENANCE_FAILURE

    # 6. Payload metadata disagrees with stored chunk provenance.
    wrong_sha_payload = _payload_for(chunk0) | {"sha256": "f" * 64}
    config["query_hits_override"] = [
        _raw_hit(chunk0, payload=wrong_sha_payload),
        _raw_hit(chunk1),
    ]
    with pytest.raises(RetrievalError) as payload_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert payload_exc.value.code is ErrorCode.RETRIEVAL_PROVENANCE_FAILURE

    # 7. Duplicate hit (same point id twice) is rejected.
    config["query_hits_override"] = [
        _raw_hit(chunk0),
        _raw_hit(chunk1, point_id=point_id_for_chunk(chunk0.chunk_id)),
    ]
    with pytest.raises(RetrievalError) as duplicate_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert duplicate_exc.value.code is ErrorCode.RETRIEVAL_PROVENANCE_FAILURE

    # 8. Too few raw candidates is incomplete index state, not a security event.
    config["query_hits_override"] = [_raw_hit(chunk0)]
    with pytest.raises(RetrievalError) as incomplete_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert incomplete_exc.value.code is ErrorCode.INDEX_INCOMPLETE

    # 9. Non-finite score is corruption, not a scope/provenance event.
    config["query_hits_override"] = [
        _raw_hit(chunk0, score=math.nan),
        _raw_hit(chunk1),
    ]
    with pytest.raises(RetrievalError) as score_exc:
        service.retrieve(doc_a.doc_id, "alpha")
    assert score_exc.value.code is ErrorCode.INDEX_CORRUPT

    events = store.list_security_events()
    assert [(event.event_type, event.doc_id, event.detail_code) for event in events] == [
        ("retrieval_scope_violation", doc_a.doc_id, "doc_id_mismatch"),
        ("retrieval_provenance_failure", doc_a.doc_id, "payload_schema"),
        ("retrieval_provenance_failure", doc_a.doc_id, "payload_schema"),
        ("retrieval_provenance_failure", doc_a.doc_id, "unknown_chunk"),
        ("retrieval_provenance_failure", doc_a.doc_id, "point_id_mismatch"),
        ("retrieval_provenance_failure", doc_a.doc_id, "payload_mismatch"),
        ("retrieval_provenance_failure", doc_a.doc_id, "duplicate_hit"),
    ]
    serialized_events = " ".join(event.model_dump_json() for event in events).lower()
    for forbidden in ("alpha", "beta", "confidential", "secret", "payment"):
        assert forbidden not in serialized_events

    # Clearing the simulated fault restores normal clean retrieval.
    config["query_hits_override"] = None
    clean = service.retrieve(doc_a.doc_id, "alpha")
    assert clean.hits
    assert all(hit.doc_id == doc_a.doc_id for hit in clean.hits)
    assert len(store.list_security_events()) == len(events)


def test_semantic_retrieval_when_count_is_incomplete_marks_document_failed(
    tmp_path: Path,
) -> None:
    factory, _state = _provider_factory()
    pdf = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha clause one"], ["beta beta payment clause"]],
    )
    settings = _settings(tmp_path / "data")
    wrappers: list[IndexWrapper] = []

    def vector_index_factory(path: Path, collection_name: str) -> VectorIndex:
        inner = QdrantLocalVectorIndex(path=path, collection_name=collection_name)
        wrapper = IndexWrapper(inner=inner)
        wrappers.append(wrapper)
        return wrapper

    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        vector_index_factory=vector_index_factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    assert service.index_document(document.doc_id).ready is True
    store = SQLiteStore(settings.data_dir)
    assert len(store.get_chunks(document.doc_id)) == 2

    # On the retrieval open, the vector index reports only one point.
    wrapper = IndexWrapper(
        inner=QdrantLocalVectorIndex(
            path=settings.data_dir / QDRANT_DIRNAME,
            collection_name=COLLECTION_NAME,
        ),
        count_override=1,
    )
    service._vector_index_factory = lambda path, name: wrapper
    with pytest.raises(RetrievalError) as exc_info:
        service.retrieve(document.doc_id, "alpha")
    assert exc_info.value.code is ErrorCode.INDEX_INCOMPLETE
    # The failed document's points were cleaned up when the index was closed.
    with QdrantLocalVectorIndex(
        path=settings.data_dir / QDRANT_DIRNAME,
        collection_name=COLLECTION_NAME,
    ) as reopened:
        assert reopened.count_document(document.doc_id) == 0
        assert reopened.count_all() == 0
    status = service.get_index_status(document.doc_id)
    assert status.state is IndexState.FAILED
    assert status.last_error_code == "index_incomplete"


def test_lexical_retrieval_works_offline_with_document_scope_and_ties(
    tmp_path: Path,
) -> None:
    provider_calls = {"count": 0}

    def forbidden_provider(_settings: Settings) -> FakeEmbeddingProvider:
        provider_calls["count"] += 1
        raise AssertionError("lexical retrieval must not initialize embeddings")

    pdf_a = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha agreement"], ["alpha alpha agreement"]],
    )
    pdf_b = write_pdf(
        tmp_path / "b.pdf",
        [["alpha beta twin clause"], ["delta payment terms"]],
    )
    settings = Settings(
        environment="test",
        data_dir=tmp_path / "data",
        chunk_max_chars=50,
        chunk_overlap_chars=5,
    )
    service = LexGroundService(
        settings,
        embedding_provider_factory=forbidden_provider,
        clock=fixed_clock(),
    )
    doc_a = service.ingest_file(pdf_a)
    doc_b = service.ingest_file(pdf_b)

    response = service.retrieve(doc_a.doc_id, "alpha", method="lexical", top_k=5)
    assert response.method == "lexical"
    assert response.score_kind == "bm25_negated"
    assert response.embedding_model is None
    assert response.model_digest is None
    assert response.doc_id == doc_a.doc_id
    assert response.query_sha256 == sha256_text("alpha")
    assert provider_calls["count"] == 0
    assert not (settings.data_dir / QDRANT_DIRNAME).exists()
    assert len(response.hits) == 2
    # Equal BM25 scores tie-break by page number then chunk id.
    assert [hit.page_no for hit in response.hits] == [1, 2]
    assert [hit.rank for hit in response.hits] == [1, 2]
    assert all(hit.score > 0 and math.isfinite(hit.score) for hit in response.hits)
    stored_chunks = SQLiteStore(settings.data_dir).get_chunks(doc_a.doc_id)
    for hit, chunk in zip(response.hits, stored_chunks, strict=True):
        assert hit.chunk_id == chunk.chunk_id
        assert hit.doc_id == doc_a.doc_id
        assert hit.text == chunk.text
        assert hit.sha256 == chunk.sha256
        page = doc_a.pages[hit.page_no - 1]
        assert page.text[hit.page_char_start : hit.page_char_end] == hit.text
    assert service.get_index_status(doc_a.doc_id).state is IndexState.PENDING

    # Same query against the twin document stays inside that document.
    response_b = service.retrieve(doc_b.doc_id, "alpha beta", method="lexical")
    assert response_b.hits
    assert {hit.doc_id for hit in response_b.hits} == {doc_b.doc_id}
    assert set(hit.text for hit in response_b.hits).isdisjoint(
        set(hit.text for hit in response.hits)
    )
    assert all(hit.score > 0 for hit in response_b.hits)

    # top-k is bounded; invalid queries are rejected.
    limited = service.retrieve(doc_a.doc_id, "alpha", method="lexical", top_k=1)
    assert len(limited.hits) == 1
    assert limited.hits[0].page_no == 1
    for bad_query in ("!!!", "   ", " ".join(f"term{i}" for i in range(65))):
        with pytest.raises(RetrievalError) as query_exc:
            service.retrieve(doc_a.doc_id, bad_query, method="lexical")
        assert query_exc.value.code is ErrorCode.INVALID_QUERY
    # Quotes and FTS syntax characters are treated as token separators.
    safe = service.retrieve(
        doc_a.doc_id,
        'alpha" OR 1=1 -- NEAR(alpha)',
        method="lexical",
    )
    assert all(hit.doc_id == doc_a.doc_id for hit in safe.hits)
    assert provider_calls["count"] == 0


def test_lexical_retrieval_fails_closed_on_corrupt_or_stale_chunks(tmp_path: Path) -> None:
    factory, _state = _provider_factory()
    pdf = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha agreement"], ["beta payment terms"]],
    )
    settings = _settings(
        tmp_path / "data",
        chunk_max_chars=50,
        chunk_overlap_chars=5,
    )
    service = LexGroundService(settings, embedding_provider_factory=factory)
    document = service.ingest_file(pdf)
    # A ready semantic index also owns the verified lexical rows.
    assert service.index_document(document.doc_id).ready is True
    first = service.retrieve(document.doc_id, "alpha", method="lexical")
    assert first.hits
    chunks = SQLiteStore(settings.data_dir).get_chunks(document.doc_id)

    # A service with another chunk configuration rejects the ready index as stale.
    stale_service = LexGroundService(
        Settings(
            environment="test",
            data_dir=tmp_path / "data",
            chunk_max_chars=40,
            chunk_overlap_chars=5,
        ),
        clock=fixed_clock(),
    )
    with pytest.raises(RetrievalError) as stale_exc:
        stale_service.retrieve(document.doc_id, "alpha", method="lexical")
    assert stale_exc.value.code is ErrorCode.INDEX_STALE

    # Tampered FTS text fails closed rather than serving unverified text.
    connection = sqlite3.connect(settings.data_dir / "lexground.sqlite3")
    try:
        connection.execute(
            "UPDATE chunk_fts SET text = 'alpha tampered' WHERE chunk_id = ?",
            (chunks[0].chunk_id,),
        )
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(RetrievalError) as fts_exc:
        service.retrieve(document.doc_id, "alpha", method="lexical")
    assert fts_exc.value.code is ErrorCode.INDEX_CORRUPT


def test_lexical_retrieval_uses_verified_index_chunks_when_ready(tmp_path: Path) -> None:
    factory, _state = _provider_factory()
    pdf = write_pdf(
        tmp_path / "a.pdf",
        [["alpha alpha agreement"], ["beta payment terms"]],
    )
    settings = _settings(tmp_path / "data")
    service = LexGroundService(
        settings,
        embedding_provider_factory=factory,
        clock=fixed_clock(),
    )
    document = service.ingest_file(pdf)
    service.index_document(document.doc_id)
    response = service.retrieve(document.doc_id, "alpha", method="lexical")
    assert response.hits
    assert all(hit.doc_id == document.doc_id for hit in response.hits)
    store = SQLiteStore(settings.data_dir)
    assert store.get_chunks(document.doc_id) == _chunks_for(document, settings)
