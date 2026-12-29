"""Deterministic, page-bounded chunking with exact source provenance.

Chunks are fixed-width character windows inside one page. The chunker never
crosses a page boundary, never emits a chunk for an empty page and records both
page-relative and document-relative end-exclusive offsets. Python string
indices are code points, so arbitrary Unicode text is preserved exactly.
"""

from __future__ import annotations

import hashlib

from lexground.models import ErrorCode, IngestedDocument
from lexground.retrieval_models import (
    CHUNKER_ALGORITHM_VERSION,
    Chunk,
    ChunkingConfig,
    RetrievalError,
    sha256_text,
)


def make_chunk_id(
    *,
    chunker_version: str,
    doc_id: str,
    ordinal: int,
    page_no: int,
    page_char_start: int,
    page_char_end: int,
    text_sha256: str,
) -> str:
    """Build the deterministic chunk identifier.

    The identity covers the chunker version, document, ordinal position, page,
    page-relative span and text hash. Re-running the same chunker/config over
    the same document therefore produces identical chunk identifiers.
    """
    digest = hashlib.sha256(
        "\x00".join(
            (
                chunker_version,
                doc_id,
                str(ordinal),
                str(page_no),
                str(page_char_start),
                str(page_char_end),
                text_sha256,
            )
        ).encode("utf-8")
    ).hexdigest()
    return f"chunk_{digest}"


def chunk_document(document: IngestedDocument, config: ChunkingConfig) -> list[Chunk]:
    """Split every non-empty page into deterministic overlapping windows."""
    chunks: list[Chunk] = []
    ordinal = 0
    for page in document.pages:
        page_text = page.text
        page_length = len(page_text)
        if page_length == 0:
            continue
        if document.text[page.char_start : page.char_end] != page_text:
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Stored document pages are inconsistent with the document text.",
            )
        start = 0
        while start < page_length:
            end = min(start + config.max_chars, page_length)
            chunk_text = page_text[start:end]
            text_sha = sha256_text(chunk_text)
            chunk_id = make_chunk_id(
                chunker_version=config.algorithm_version,
                doc_id=document.doc_id,
                ordinal=ordinal,
                page_no=page.page_no,
                page_char_start=start,
                page_char_end=end,
                text_sha256=text_sha,
            )
            chunk = Chunk(
                chunk_id=chunk_id,
                doc_id=document.doc_id,
                ordinal=ordinal,
                page_no=page.page_no,
                page_char_start=start,
                page_char_end=end,
                char_start=page.char_start + start,
                char_end=page.char_start + end,
                text=chunk_text,
                sha256=text_sha,
                chunker_version=config.algorithm_version,
                chunk_config_fingerprint=config.config_fingerprint,
            )
            if not chunk_matches_document(document, chunk):
                raise RetrievalError(
                    ErrorCode.STORAGE_ERROR,
                    "Generated chunk provenance does not match the source document.",
                )
            chunks.append(chunk)
            ordinal += 1
            if end == page_length:
                break
            start = end - config.overlap_chars
    if not chunks:
        raise RetrievalError(
            ErrorCode.STORAGE_ERROR,
            "Document produced no chunks; an all-empty document is not indexable.",
        )
    return chunks


def chunk_matches_document(document: IngestedDocument, chunk: Chunk) -> bool:
    """Return True when a chunk's identifiers, spans and text match the document."""
    if chunk.doc_id != document.doc_id:
        return False
    if not 1 <= chunk.page_no <= document.page_count:
        return False
    page = document.pages[chunk.page_no - 1]
    if chunk.char_start != page.char_start + chunk.page_char_start:
        return False
    if chunk.char_end != page.char_start + chunk.page_char_end:
        return False
    if page.text[chunk.page_char_start : chunk.page_char_end] != chunk.text:
        return False
    if document.text[chunk.char_start : chunk.char_end] != chunk.text:
        return False
    expected_id = make_chunk_id(
        chunker_version=chunk.chunker_version,
        doc_id=chunk.doc_id,
        ordinal=chunk.ordinal,
        page_no=chunk.page_no,
        page_char_start=chunk.page_char_start,
        page_char_end=chunk.page_char_end,
        text_sha256=chunk.sha256,
    )
    return chunk.chunk_id == expected_id


def validate_chunks_for_document(
    document: IngestedDocument,
    chunks: list[Chunk],
    config: ChunkingConfig,
) -> None:
    """Validate a complete chunk set against its document and configuration.

    Recomputes the deterministic chunk set and compares every stored field, so
    missing, reordered, duplicated or tampered chunks fail closed even when
    their individual provenance invariants still look internally consistent.
    """
    if not chunks:
        raise RetrievalError(ErrorCode.INDEX_CORRUPT, "Stored index contains no chunks.")
    for chunk in chunks:
        if chunk.doc_id != document.doc_id:
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Stored chunk belongs to a different document.",
            )
        if (
            chunk.chunker_version != CHUNKER_ALGORITHM_VERSION
            or chunk.chunker_version != config.algorithm_version
        ):
            raise RetrievalError(
                ErrorCode.INDEX_STALE,
                "Stored chunks use an unsupported chunker version.",
            )
        if chunk.chunk_config_fingerprint != config.config_fingerprint:
            raise RetrievalError(
                ErrorCode.INDEX_STALE,
                "Stored chunks were built with a different chunking configuration.",
            )
    expected = chunk_document(document, config)
    if len(chunks) != len(expected):
        raise RetrievalError(
            ErrorCode.INDEX_CORRUPT,
            "Stored chunk set is incomplete or contains extra chunks.",
        )
    for stored, computed in zip(chunks, expected, strict=True):
        if stored.model_dump() != computed.model_dump():
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Stored chunk provenance does not match the source document.",
            )
        if not chunk_matches_document(document, chunk):
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Stored chunk provenance does not match the source document.",
            )
