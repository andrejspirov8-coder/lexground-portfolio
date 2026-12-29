"""Index lifecycle reconciliation under an exclusive local vector-index lock.

Qdrant embedded local mode permits a single process to access its storage
folder. Holding that lock makes any persisted ``indexing`` state stale, so
interrupted builds can be cleaned up explicitly. Ready documents are verified
against SQLite chunks, lexical rows, configuration metadata and the exact set
of deterministic vector point identifiers; any inconsistency marks the
document failed rather than serving unverifiable data.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from datetime import datetime

from lexground.chunking import validate_chunks_for_document
from lexground.index.vector_index import VectorIndex, point_id_for_chunk
from lexground.models import ErrorCode
from lexground.retrieval_models import (
    DocumentIndexRecord,
    IndexState,
    RetrievalError,
    VectorIndexMeta,
)
from lexground.storage import SQLiteStore

_RECONCILE_ERROR_CODES = frozenset(
    {
        ErrorCode.INDEX_CONFIG_MISMATCH,
        ErrorCode.INDEX_CORRUPT,
        ErrorCode.INDEX_INCOMPLETE,
        ErrorCode.INDEX_ERROR,
        ErrorCode.INDEX_LOCKED,
        ErrorCode.INDEX_STALE,
    }
)

_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.INDEX_CONFIG_MISMATCH: (
        "Vector index configuration is incompatible with the stored or current configuration."
    ),
    ErrorCode.INDEX_CORRUPT: "Vector index or stored provenance metadata is corrupt.",
    ErrorCode.INDEX_INCOMPLETE: "Vector index collection is missing or incomplete.",
    ErrorCode.INDEX_STALE: "Stored chunks use a stale chunking configuration.",
    ErrorCode.INDEX_ERROR: "Vector index operation failed.",
    ErrorCode.INDEX_LOCKED: "Vector index is locked by another process.",
}


@dataclass
class ReconcileReport:
    """Outcome of reconciling SQLite index state with the vector index."""

    meta: VectorIndexMeta | None
    global_error: ErrorCode | None = None
    failed_docs: dict[str, ErrorCode] = field(default_factory=dict)


def error_message(code: ErrorCode) -> str:
    """Return a content-free error message for an index error code."""
    return _MESSAGES.get(code, "Vector index state is not usable.")


def reconcile_locked(
    *,
    store: SQLiteStore,
    index: VectorIndex,
    now: datetime,
) -> ReconcileReport:
    """Reconcile index metadata and document states while holding the index lock."""
    meta = store.get_vector_index_meta()
    collection_exists = index.collection_exists()
    report = ReconcileReport(meta=meta)

    initial_records = store.list_index_records()
    for record in initial_records:
        if record.state is IndexState.INDEXING:
            if collection_exists:
                index.delete_document(record.doc_id)
            store.mark_index_failed(
                record.doc_id,
                ErrorCode.INDEX_INTERRUPTED.value,
                now=now,
            )
            report.failed_docs[record.doc_id] = ErrorCode.INDEX_INTERRUPTED
    records = store.list_index_records()

    if meta is None:
        if collection_exists:
            total_points = index.count_all()
            for record in records:
                if record.state is IndexState.READY:
                    store.mark_index_failed(
                        record.doc_id,
                        ErrorCode.INDEX_CORRUPT.value,
                        now=now,
                    )
                    report.failed_docs[record.doc_id] = ErrorCode.INDEX_CORRUPT
            report.global_error = (
                ErrorCode.INDEX_INCOMPLETE if total_points == 0 else ErrorCode.INDEX_CORRUPT
            )
            return report
        ready_records = [record for record in records if record.state is IndexState.READY]
        for record in ready_records:
            store.mark_index_failed(
                record.doc_id,
                ErrorCode.INDEX_INCOMPLETE.value,
                now=now,
            )
            report.failed_docs[record.doc_id] = ErrorCode.INDEX_INCOMPLETE
        if ready_records:
            report.global_error = ErrorCode.INDEX_INCOMPLETE
        return report

    if not collection_exists:
        for record in records:
            if record.state is IndexState.READY:
                store.mark_index_failed(
                    record.doc_id,
                    ErrorCode.INDEX_INCOMPLETE.value,
                    now=now,
                )
                report.failed_docs[record.doc_id] = ErrorCode.INDEX_INCOMPLETE
        report.global_error = ErrorCode.INDEX_INCOMPLETE
        return report

    try:
        dimensions = index.collection_dimensions()
    except RetrievalError as exc:
        code = exc.code if exc.code in _RECONCILE_ERROR_CODES else ErrorCode.INDEX_CORRUPT
        _fail_ready_records(store, records, code, now, report)
        report.global_error = code
        return report

    if dimensions != meta.dimensions:
        _fail_ready_records(
            store,
            records,
            ErrorCode.INDEX_CONFIG_MISMATCH,
            now,
            report,
        )
        report.global_error = ErrorCode.INDEX_CONFIG_MISMATCH
        return report

    for record in records:
        if record.state is not IndexState.READY:
            continue
        failure = _verify_ready_record(store, index, meta, record)
        if failure is None:
            continue
        with contextlib.suppress(RetrievalError):
            index.delete_document(record.doc_id)
        store.mark_index_failed(record.doc_id, failure.value, now=now)
        report.failed_docs[record.doc_id] = failure
    return report


def _fail_ready_records(
    store: SQLiteStore,
    records: list[DocumentIndexRecord],
    code: ErrorCode,
    now: datetime,
    report: ReconcileReport,
) -> None:
    for record in records:
        if record.state is IndexState.READY:
            store.mark_index_failed(record.doc_id, code.value, now=now)
            report.failed_docs[record.doc_id] = code


def _verify_ready_record(
    store: SQLiteStore,
    index: VectorIndex,
    meta: VectorIndexMeta,
    record: DocumentIndexRecord,
) -> ErrorCode | None:
    if (
        record.embedding_model != meta.embedding_model
        or record.model_digest != meta.model_digest
        or record.dimensions != meta.dimensions
        or record.embedding_config_fingerprint != meta.embedding_config_fingerprint
        or record.chunker_version != meta.chunker_version
        or record.chunk_config_fingerprint != meta.chunk_config_fingerprint
    ):
        return ErrorCode.INDEX_CONFIG_MISMATCH
    document = store.get_document(record.doc_id)
    if document is None:
        return ErrorCode.INDEX_CORRUPT
    try:
        chunks = store.get_chunks(record.doc_id)
    except RetrievalError as exc:
        if exc.code is ErrorCode.STORAGE_ERROR:
            raise
        return ErrorCode.INDEX_CORRUPT
    if len(chunks) != record.chunk_count:
        return ErrorCode.INDEX_INCOMPLETE
    try:
        chunking_config = meta.chunking_config()
    except ValueError:
        return ErrorCode.INDEX_CORRUPT
    try:
        validate_chunks_for_document(document, chunks, chunking_config)
    except RetrievalError as exc:
        if exc.code is ErrorCode.INDEX_STALE:
            return ErrorCode.INDEX_STALE
        return ErrorCode.INDEX_CORRUPT
    try:
        store.verify_fts_matches_chunks(record.doc_id, chunks)
    except RetrievalError as exc:
        if exc.code is ErrorCode.STORAGE_ERROR:
            raise
        return ErrorCode.INDEX_CORRUPT
    expected_ids = {point_id_for_chunk(chunk.chunk_id) for chunk in chunks}
    try:
        actual_ids = index.document_point_ids(record.doc_id)
    except RetrievalError as exc:
        if exc.code is ErrorCode.INDEX_LOCKED:
            raise
        if exc.code in _RECONCILE_ERROR_CODES:
            return exc.code
        return ErrorCode.INDEX_CORRUPT
    if actual_ids != expected_ids:
        if actual_ids < expected_ids:
            return ErrorCode.INDEX_INCOMPLETE
        return ErrorCode.INDEX_CORRUPT
    return None
