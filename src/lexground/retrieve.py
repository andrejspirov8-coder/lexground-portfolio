"""Lexical retrieval and post-retrieval provenance validation.

Semantic candidate vectors come from a vector index whose payloads are treated
as untrusted. Before any hit is returned, its point identifier, payload shape
and source provenance are resolved against SQLite chunks for the explicitly
requested document. Scope or provenance violations fail closed and append a
content-free security event.
"""

from __future__ import annotations

import contextlib
import math
import re
from datetime import datetime
from typing import NoReturn

from lexground.chunking import validate_chunks_for_document
from lexground.index.vector_index import VectorQueryHit, point_id_for_chunk
from lexground.models import ErrorCode, IngestedDocument
from lexground.retrieval_models import (
    MAX_QUERY_TERMS,
    MAX_TOP_K,
    Chunk,
    ChunkingConfig,
    RetrievalError,
    RetrievalHit,
    RetrievalResponse,
    VectorIndexMeta,
    sha256_text,
)
from lexground.storage import SQLiteStore

_QUERY_TOKEN_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)

PAYLOAD_KEYS = frozenset(
    {
        "doc_id",
        "chunk_id",
        "page_no",
        "page_char_start",
        "page_char_end",
        "char_start",
        "char_end",
        "sha256",
    }
)

SECURITY_EVENT_SCOPE_VIOLATION = "retrieval_scope_violation"
SECURITY_EVENT_PROVENANCE_FAILURE = "retrieval_provenance_failure"


def build_lexical_match_expression(query: str) -> str:
    """Sanitize a query into a bounded, quoted FTS5 OR expression."""
    tokens = _QUERY_TOKEN_RE.findall(query)
    if not tokens:
        raise RetrievalError(
            ErrorCode.INVALID_QUERY,
            "Query contains no searchable terms.",
        )
    if len(tokens) > MAX_QUERY_TERMS:
        raise RetrievalError(
            ErrorCode.INVALID_QUERY,
            f"Query contains more than {MAX_QUERY_TERMS} searchable terms.",
        )
    unique_tokens = list(dict.fromkeys(tokens))
    quoted = ['"' + token.replace('"', '""') + '"' for token in unique_tokens]
    return " OR ".join(quoted)


def lexical_retrieve(
    *,
    store: SQLiteStore,
    document: IngestedDocument,
    chunking_config: ChunkingConfig,
    query: str,
    top_k: int,
) -> RetrievalResponse:
    """Run deterministic SQLite FTS5 BM25 retrieval within one document."""
    chunks = store.ensure_chunks(document, chunking_config)
    match_expression = build_lexical_match_expression(query)
    ranked = store.search_chunk_fts(document.doc_id, match_expression, top_k)
    if len(ranked) > top_k:
        raise RetrievalError(
            ErrorCode.INDEX_CORRUPT,
            "Lexical index returned more hits than requested.",
        )
    chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
    seen: set[str] = set()
    hits: list[RetrievalHit] = []
    for rank, (chunk_id, score) in enumerate(ranked, start=1):
        if chunk_id in seen:
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Lexical index returned duplicate chunks.",
            )
        seen.add(chunk_id)
        chunk = chunk_by_id.get(chunk_id)
        if chunk is None:
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Lexical index returned an unknown chunk reference.",
            )
        if not math.isfinite(score):
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Lexical index returned a non-finite score.",
            )
        hits.append(
            RetrievalHit(
                rank=rank,
                score=float(score),
                chunk_id=chunk.chunk_id,
                doc_id=chunk.doc_id,
                page_no=chunk.page_no,
                page_char_start=chunk.page_char_start,
                page_char_end=chunk.page_char_end,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                sha256=chunk.sha256,
                text=chunk.text,
            )
        )
    return RetrievalResponse(
        doc_id=document.doc_id,
        method="lexical",
        top_k=top_k,
        query_sha256=sha256_text(query),
        score_kind="bm25_negated",
        embedding_model=None,
        model_digest=None,
        hits=hits,
    )


def validate_and_rank_hits(
    *,
    store: SQLiteStore,
    document: IngestedDocument,
    chunking_config: ChunkingConfig,
    meta: VectorIndexMeta,
    chunks: list[Chunk],
    raw_hits: list[VectorQueryHit],
    expected_candidates: int,
    top_k: int,
    now: datetime,
) -> list[RetrievalHit]:
    """Resolve, validate and deterministically rank semantic retrieval hits.

    The document allowlist comes from verified SQLite chunks, independently of
    the vector index payload and of any server-side filter. A single scope or
    provenance failure rejects the entire response.
    """
    if meta.chunk_config_fingerprint != chunking_config.config_fingerprint:
        raise RetrievalError(
            ErrorCode.INDEX_STALE,
            "Stored index metadata uses a different chunking configuration.",
        )
    validate_chunks_for_document(document, chunks, chunking_config)
    if len(raw_hits) != expected_candidates:
        raise RetrievalError(
            ErrorCode.INDEX_INCOMPLETE,
            "Vector index query returned an incomplete candidate set.",
        )
    chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
    seen_chunk_ids: set[str] = set()
    seen_point_ids: set[str] = set()
    scored_chunks: list[tuple[float, Chunk]] = []

    for raw in raw_hits:
        payload = raw.payload
        if not isinstance(payload, dict):
            _raise_provenance_failure(store, document.doc_id, "payload_schema", now)
        payload_doc_id = payload.get("doc_id")
        if isinstance(payload_doc_id, str) and payload_doc_id != document.doc_id:
            _record_security_event(
                store,
                SECURITY_EVENT_SCOPE_VIOLATION,
                document.doc_id,
                "doc_id_mismatch",
                now,
            )
            raise RetrievalError(
                ErrorCode.RETRIEVAL_SCOPE_VIOLATION,
                "Retrieval result escaped the requested document scope.",
                security_event=SECURITY_EVENT_SCOPE_VIOLATION,
                security_detail="doc_id_mismatch",
            )
        if set(payload) != PAYLOAD_KEYS:
            _raise_provenance_failure(store, document.doc_id, "payload_schema", now)
        doc_id_value = payload.get("doc_id")
        chunk_id_value = payload.get("chunk_id")
        sha256_value = payload.get("sha256")
        if not (
            isinstance(doc_id_value, str)
            and isinstance(chunk_id_value, str)
            and isinstance(sha256_value, str)
        ):
            _raise_provenance_failure(store, document.doc_id, "payload_schema", now)
        int_values: dict[str, int] = {}
        for key in (
            "page_no",
            "page_char_start",
            "page_char_end",
            "char_start",
            "char_end",
        ):
            value = payload.get(key)
            if isinstance(value, bool) or not isinstance(value, int):
                _raise_provenance_failure(store, document.doc_id, "payload_schema", now)
            int_values[key] = value
        if (
            int_values["page_no"] < 1
            or int_values["page_char_start"] < 0
            or int_values["page_char_end"] <= int_values["page_char_start"]
            or int_values["char_start"] < 0
            or int_values["char_end"] <= int_values["char_start"]
        ):
            _raise_provenance_failure(store, document.doc_id, "payload_schema", now)
        if raw.point_id in seen_point_ids or chunk_id_value in seen_chunk_ids:
            _raise_provenance_failure(store, document.doc_id, "duplicate_hit", now)
        seen_point_ids.add(raw.point_id)
        seen_chunk_ids.add(chunk_id_value)
        chunk = chunk_by_id.get(chunk_id_value)
        if chunk is None:
            _raise_provenance_failure(store, document.doc_id, "unknown_chunk", now)
        if raw.point_id != point_id_for_chunk(chunk.chunk_id):
            _raise_provenance_failure(store, document.doc_id, "point_id_mismatch", now)
        if (
            doc_id_value != chunk.doc_id
            or sha256_value != chunk.sha256
            or int_values["page_no"] != chunk.page_no
            or int_values["page_char_start"] != chunk.page_char_start
            or int_values["page_char_end"] != chunk.page_char_end
            or int_values["char_start"] != chunk.char_start
            or int_values["char_end"] != chunk.char_end
        ):
            _raise_provenance_failure(store, document.doc_id, "payload_mismatch", now)
        score = raw.score
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Vector index returned a non-numeric score.",
            )
        score_value = float(score)
        if not math.isfinite(score_value):
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Vector index returned a non-finite score.",
            )
        scored_chunks.append((score_value, chunk))

    scored_chunks.sort(
        key=lambda item: (
            -item[0],
            item[1].page_no,
            item[1].page_char_start,
            item[1].chunk_id,
        )
    )
    hits: list[RetrievalHit] = []
    for rank, (score, chunk) in enumerate(scored_chunks[:top_k], start=1):
        hits.append(
            RetrievalHit(
                rank=rank,
                score=score,
                chunk_id=chunk.chunk_id,
                doc_id=chunk.doc_id,
                page_no=chunk.page_no,
                page_char_start=chunk.page_char_start,
                page_char_end=chunk.page_char_end,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                sha256=chunk.sha256,
                text=chunk.text,
            )
        )
    return hits


def _raise_provenance_failure(
    store: SQLiteStore,
    doc_id: str,
    detail_code: str,
    now: datetime,
) -> NoReturn:
    _record_security_event(
        store,
        SECURITY_EVENT_PROVENANCE_FAILURE,
        doc_id,
        detail_code,
        now,
    )
    raise RetrievalError(
        ErrorCode.RETRIEVAL_PROVENANCE_FAILURE,
        "Retrieval result provenance validation failed.",
        security_event=SECURITY_EVENT_PROVENANCE_FAILURE,
        security_detail=detail_code,
    )


def _record_security_event(
    store: SQLiteStore,
    event_type: str,
    doc_id: str,
    detail_code: str,
    now: datetime,
) -> None:
    with contextlib.suppress(RetrievalError):
        store.record_security_event(event_type, doc_id, detail_code, now=now)


__all__ = [
    "MAX_TOP_K",
    "PAYLOAD_KEYS",
    "SECURITY_EVENT_PROVENANCE_FAILURE",
    "SECURITY_EVENT_SCOPE_VIOLATION",
    "build_lexical_match_expression",
    "lexical_retrieve",
    "validate_and_rank_hits",
]
