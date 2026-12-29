"""Tests for deterministic page-bounded chunking and provenance invariants."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from lexground.chunking import (
    chunk_document,
    chunk_matches_document,
    make_chunk_id,
    validate_chunks_for_document,
)
from lexground.models import DocumentMetadata, ErrorCode, IngestedDocument, Page, ParserInfo
from lexground.retrieval_models import (
    CHUNKER_ALGORITHM_VERSION,
    Chunk,
    ChunkingConfig,
    RetrievalError,
    canonical_json,
    fingerprint_json,
    sha256_text,
)


def _make_document(page_texts: list[str]) -> IngestedDocument:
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
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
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


def _error_code(exc_info: pytest.ExceptionInfo[RetrievalError]) -> ErrorCode:
    return exc_info.value.code


def test_chunking_config_validation_and_fingerprints() -> None:
    config = ChunkingConfig(max_chars=100, overlap_chars=20)
    assert config.algorithm_version == CHUNKER_ALGORITHM_VERSION
    assert len(config.config_fingerprint) == 64
    assert config.config_fingerprint == fingerprint_json(
        {
            "algorithm_version": "page-window-v1",
            "max_chars": 100,
            "overlap_chars": 20,
        }
    )
    assert (
        config.config_fingerprint
        != ChunkingConfig(max_chars=100, overlap_chars=10).config_fingerprint
    )
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    with pytest.raises(ValidationError):
        ChunkingConfig(max_chars=0, overlap_chars=0)
    with pytest.raises(ValidationError):
        ChunkingConfig(max_chars=10, overlap_chars=10)
    with pytest.raises(ValidationError):
        ChunkingConfig(max_chars=10, overlap_chars=11)
    with pytest.raises(ValidationError):
        ChunkingConfig(max_chars=10, overlap_chars=-1)
    with pytest.raises(ValidationError):
        ChunkingConfig(max_chars=4001, overlap_chars=0)


@pytest.mark.parametrize(
    ("page_texts", "max_chars", "overlap_chars"),
    [
        (["abcdefghijkl", "mnop"], 5, 2),
        (["abcdefghijkl"], 5, 0),
        (["abcdefghijkl"], 5, 4),
        (["", "a", "", "😀é中", "line one\nline two"], 3, 1),
        (["x" * 257], 17, 3),
    ],
)
def test_chunks_preserve_exact_page_and_document_provenance(
    page_texts: list[str],
    max_chars: int,
    overlap_chars: int,
) -> None:
    document = _make_document(page_texts)
    config = ChunkingConfig(max_chars=max_chars, overlap_chars=overlap_chars)
    chunks = chunk_document(document, config)

    assert chunks
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    for chunk in chunks:
        assert chunk.doc_id == document.doc_id
        assert chunk.page_no in range(1, document.page_count + 1)
        page = document.pages[chunk.page_no - 1]
        assert page.text
        assert 0 <= chunk.page_char_start < chunk.page_char_end <= len(page.text)
        assert chunk.page_char_end - chunk.page_char_start <= max_chars
        assert chunk.page_char_end - chunk.page_char_start == len(chunk.text)
        assert page.text[chunk.page_char_start : chunk.page_char_end] == chunk.text
        assert document.text[chunk.char_start : chunk.char_end] == chunk.text
        assert chunk.char_start == page.char_start + chunk.page_char_start
        assert chunk.char_end == page.char_start + chunk.page_char_end
        assert chunk.sha256 == sha256_text(chunk.text)
        assert chunk.chunker_version == CHUNKER_ALGORITHM_VERSION
        assert chunk.chunk_config_fingerprint == config.config_fingerprint
        assert chunk_matches_document(document, chunk)
    validate_chunks_for_document(document, chunks, config)

    # Empty pages never produce chunks.
    for page_no, text in enumerate(page_texts, start=1):
        has_chunks = any(chunk.page_no == page_no for chunk in chunks)
        assert has_chunks == bool(text)


def test_overlapping_windows_and_chunk_ids_are_deterministic() -> None:
    document = _make_document(["abcdefghijkl"])
    config = ChunkingConfig(max_chars=5, overlap_chars=2)
    first = chunk_document(document, config)
    second = chunk_document(document, config)
    assert first == second
    assert [chunk.page_char_start for chunk in first] == [0, 3, 6, 9]
    assert [chunk.page_char_end for chunk in first] == [5, 8, 11, 12]
    assert [chunk.text for chunk in first] == ["abcde", "defgh", "ghijk", "jkl"]

    # A near-maximum overlap still advances by one code point and terminates.
    dense_config = ChunkingConfig(max_chars=5, overlap_chars=4)
    dense = chunk_document(document, dense_config)
    assert [chunk.page_char_start for chunk in dense] == list(range(0, 8))
    assert all(chunk.page_char_end - chunk.page_char_start == 5 for chunk in dense[:-1])

    # Identifiers change with document, position, span or hash inputs.
    from typing import Any

    base: dict[str, Any] = {
        "chunker_version": config.algorithm_version,
        "doc_id": document.doc_id,
        "ordinal": 0,
        "page_no": 1,
        "page_char_start": 0,
        "page_char_end": 5,
        "text_sha256": first[0].sha256,
    }
    base_id = make_chunk_id(**base)
    for key, value in (
        ("chunker_version", "page-window-v2"),
        ("doc_id", "doc_" + "0" * 64),
        ("ordinal", 1),
        ("page_no", 2),
        ("page_char_start", 1),
        ("page_char_end", 6),
        ("text_sha256", "f" * 64),
    ):
        changed = dict(base)
        changed[key] = value
        assert make_chunk_id(**changed) != base_id


def test_unicode_is_preserved_by_code_points() -> None:
    text = "A😀B\u00a0Cé\u0301D中"
    document = _make_document([text])
    config = ChunkingConfig(max_chars=3, overlap_chars=1)
    chunks = chunk_document(document, config)
    rebuilt = [chunk.text for chunk in chunks]
    assert rebuilt[0] == text[:3]
    assert all(len(chunk.text) <= 3 for chunk in chunks)
    for chunk in chunks:
        assert document.text[chunk.char_start : chunk.char_end] == chunk.text
        assert len(chunk.text) == chunk.page_char_end - chunk.page_char_start


def test_all_empty_document_is_not_indexable() -> None:
    document = _make_document(["", ""])
    with pytest.raises(RetrievalError) as exc_info:
        chunk_document(document, ChunkingConfig(max_chars=10, overlap_chars=1))
    assert _error_code(exc_info) is ErrorCode.STORAGE_ERROR


def test_validate_chunks_detects_tampering_missing_chunks_and_stale_config() -> None:
    document = _make_document(["abcdefghijkl", "mnop"])
    config = ChunkingConfig(max_chars=5, overlap_chars=2)
    chunks = chunk_document(document, config)

    with pytest.raises(RetrievalError) as exc_info:
        validate_chunks_for_document(document, chunks[:-1], config)
    assert _error_code(exc_info) is ErrorCode.INDEX_CORRUPT

    with pytest.raises(RetrievalError) as exc_info:
        validate_chunks_for_document(document, [*chunks, chunks[-1]], config)
    assert _error_code(exc_info) is ErrorCode.INDEX_CORRUPT

    with pytest.raises(RetrievalError) as exc_info:
        validate_chunks_for_document(
            document,
            chunks,
            ChunkingConfig(max_chars=5, overlap_chars=1),
        )
    assert _error_code(exc_info) is ErrorCode.INDEX_STALE

    # A self-consistent chunk with altered text is still rejected because the
    # deterministic chunker output is recomputed from the source document.
    original = chunks[0]
    tampered_text = "abcde" if original.text != "abcde" else "vwxyz"
    tampered = Chunk.model_validate(
        {
            **original.model_dump(),
            "text": tampered_text,
            "sha256": sha256_text(tampered_text),
            "chunk_id": make_chunk_id(
                chunker_version=original.chunker_version,
                doc_id=original.doc_id,
                ordinal=original.ordinal,
                page_no=original.page_no,
                page_char_start=original.page_char_start,
                page_char_end=original.page_char_start + len(tampered_text),
                text_sha256=sha256_text(tampered_text),
            ),
            "page_char_end": original.page_char_start + len(tampered_text),
            "char_end": original.char_start + len(tampered_text),
        }
    )
    with pytest.raises(RetrievalError) as exc_info:
        validate_chunks_for_document(document, [tampered, *chunks[1:]], config)
    assert _error_code(exc_info) is ErrorCode.INDEX_CORRUPT

    with pytest.raises(ValidationError):
        Chunk.model_validate({**original.model_dump(), "page_char_end": original.page_char_end + 1})

    with pytest.raises(RetrievalError) as exc_info:
        validate_chunks_for_document(document, [], config)
    assert _error_code(exc_info) is ErrorCode.INDEX_CORRUPT
