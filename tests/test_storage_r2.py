"""Tests for R2 SQLite schema migration, chunks, FTS and security events."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lexground.chunking import chunk_document
from lexground.config import Settings
from lexground.models import ErrorCode, IngestError
from lexground.retrieval_models import (
    ChunkingConfig,
    EmbeddingConfig,
    EmbeddingIdentity,
    IndexState,
    RetrievalError,
)
from lexground.service import LexGroundService
from lexground.storage import (
    _V1_SCHEMA_STATEMENTS,
    DB_FILENAME,
    SCHEMA_VERSION,
    SQLiteStore,
)
from tests.pdf_test_utils import write_pdf

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def _embedding_config() -> EmbeddingConfig:
    return EmbeddingConfig.from_identity(
        EmbeddingIdentity(
            model="fake-embed",
            model_digest="a" * 64,
            dimensions=4,
        ),
        document_prefix="",
        query_prefix="",
    )


def _create_v1_database(data_dir: Path) -> str:
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / DB_FILENAME
    sha = "a" * 64
    doc_id = f"doc_{sha}"
    connection = sqlite3.connect(db_path)
    try:
        for statement in _V1_SCHEMA_STATEMENTS:
            connection.execute(statement)
        connection.execute("PRAGMA user_version = 1")
        connection.execute(
            """
            INSERT INTO documents (
                doc_id, sha256, original_filename, stored_filename,
                file_size_bytes, page_count, parser_name, parser_version,
                pdfium_version, ingested_at
            ) VALUES (?, ?, 'v1.pdf', ?, 10, 1, 'pypdfium2', 'test', 'test', ?)
            """,
            (doc_id, sha, f"{sha}.pdf", NOW.isoformat()),
        )
        connection.execute(
            """
            INSERT INTO pages (doc_id, page_no, text, char_start, char_end)
            VALUES (?, 1, 'Hello', 0, 5)
            """,
            (doc_id,),
        )
        connection.commit()
    finally:
        connection.close()
    return doc_id


def test_v1_database_migrates_to_v2_and_preserves_documents(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    doc_id = _create_v1_database(data_dir)
    store = SQLiteStore(data_dir)
    assert SCHEMA_VERSION == 2
    assert store.get_index_record(doc_id) is None
    assert store.get_chunks(doc_id) == []

    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert {
            "documents",
            "pages",
            "chunks",
            "chunk_fts",
            "index_state",
            "vector_index_meta",
            "security_events",
        } <= tables
        triggers = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger'"
            ).fetchall()
        }
        assert "security_events_append_only_update" in triggers
        assert "security_events_append_only_delete" in triggers
    finally:
        connection.close()

    document = store.get_document(doc_id)
    assert document is not None
    assert document.doc_id == doc_id
    assert document.pages[0].text == "Hello"
    assert store.get_vector_index_meta() is None


def test_unsupported_schema_version_fails_closed(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _create_v1_database(data_dir)
    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        connection.execute("PRAGMA user_version = 99")
        connection.commit()
    finally:
        connection.close()
    store = SQLiteStore(data_dir)
    with pytest.raises(IngestError) as exc_info:
        store.get_document("doc_" + "a" * 64)
    assert exc_info.value.code is ErrorCode.STORAGE_ERROR


def test_security_events_are_append_only_and_content_free(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "data")
    doc_id = "doc_" + "b" * 64
    store.record_security_event(
        "retrieval_scope_violation",
        doc_id,
        "doc_id_mismatch",
        now=NOW,
    )
    store.record_security_event(
        "retrieval_provenance_failure",
        doc_id,
        "unknown_chunk",
        now=NOW,
    )
    events = store.list_security_events()
    assert [event.event_type for event in events] == [
        "retrieval_scope_violation",
        "retrieval_provenance_failure",
    ]
    assert [event.detail_code for event in events] == ["doc_id_mismatch", "unknown_chunk"]
    assert all(event.doc_id == doc_id for event in events)
    assert [event.event_id for event in events] == [1, 2]

    connection = sqlite3.connect(store.database_path)
    try:
        columns = [
            row[1] for row in connection.execute("PRAGMA table_info(security_events)").fetchall()
        ]
        assert columns == ["event_id", "occurred_at", "event_type", "doc_id", "detail_code"]
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE security_events SET detail_code = 'tampered' WHERE event_id = 1"
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM security_events WHERE event_id = 1")
    finally:
        connection.close()
    assert len(store.list_security_events()) == 2


def test_chunk_fts_and_index_state_transactions(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    pdf_path = write_pdf(
        tmp_path / "contract.pdf",
        [["alpha alpha disclosure"], ["beta payment terms"]],
    )
    service = LexGroundService(Settings(environment="test", data_dir=data_dir))
    document = service.ingest_file(pdf_path)
    store = SQLiteStore(data_dir)
    chunking = ChunkingConfig(max_chars=20, overlap_chars=4)
    chunks = chunk_document(document, chunking)
    embedding = _embedding_config()

    store.set_indexing(
        document.doc_id,
        embedding_config=embedding,
        chunking_config=chunking,
        now=NOW,
    )
    record = store.get_index_record(document.doc_id)
    assert record is not None
    assert record.state is IndexState.INDEXING
    store.complete_index(
        document.doc_id,
        chunks,
        embedding_config=embedding,
        chunking_config=chunking,
        now=NOW,
    )
    record = store.get_index_record(document.doc_id)
    assert record is not None
    assert record.state is IndexState.READY
    assert record.chunk_count == len(chunks)
    assert store.get_chunks(document.doc_id) == chunks
    store.verify_fts_matches_chunks(document.doc_id, chunks)

    match_expression = '"alpha" OR "beta"'
    results = store.search_chunk_fts(document.doc_id, match_expression, 10)
    expected_matching = {
        chunk.chunk_id
        for chunk in chunks
        if "alpha" in chunk.text.lower() or "beta" in chunk.text.lower()
    }
    assert len(results) == len(expected_matching)
    assert {chunk_id for chunk_id, _ in results} == expected_matching
    assert all(score > 0 for _, score in results)
    assert store.search_chunk_fts(document.doc_id, '"absent"', 10) == []

    # Tampering FTS text fails closed when FTS is verified against chunks.
    connection = sqlite3.connect(store.database_path)
    try:
        connection.execute(
            "UPDATE chunk_fts SET text = 'tampered' WHERE chunk_id = ?",
            (chunks[0].chunk_id,),
        )
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(RetrievalError) as exc_info:
        store.verify_fts_matches_chunks(document.doc_id, chunks)
    assert exc_info.value.code is ErrorCode.INDEX_CORRUPT

    # A failed completion transaction cannot replace existing chunks.
    store.mark_index_failed(document.doc_id, "index_error", now=NOW)
    with pytest.raises(RetrievalError) as exc_info:
        store.complete_index(
            document.doc_id,
            chunks,
            embedding_config=embedding,
            chunking_config=chunking,
            now=NOW,
        )
    assert exc_info.value.code is ErrorCode.INDEX_ERROR
    assert store.get_chunks(document.doc_id) == chunks

    # Ensure-chunks supports lexical retrieval on a pending document without a model.
    pdf2_path = write_pdf(tmp_path / "pending.pdf", [["gamma delta"]])
    pending = service.ingest_file(pdf2_path)
    ensured = store.ensure_chunks(pending, ChunkingConfig(max_chars=20, overlap_chars=2))
    assert ensured
    assert store.get_index_record(pending.doc_id) is None
    assert store.get_chunks(pending.doc_id) == ensured
    assert store.ensure_chunks(pending, ChunkingConfig(max_chars=20, overlap_chars=2)) == ensured
