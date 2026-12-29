"""Tests for R2 retrieval Pydantic models and fingerprint invariants."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from lexground.retrieval_models import (
    Chunk,
    ChunkingConfig,
    EmbeddingConfig,
    EmbeddingIdentity,
    IndexState,
    IndexStatus,
    RetrievalHit,
    RetrievalResponse,
    VectorIndexMeta,
    canonical_json,
    fingerprint_json,
    sha256_text,
)
from tests.retrieval_test_utils import make_chunks

DOC_ID = "doc_" + "a" * 64


def test_embedding_identity_and_config_fingerprints() -> None:
    identity = EmbeddingIdentity(
        model="nomic-embed-text:latest",
        model_digest="b" * 64,
        dimensions=768,
    )
    config = EmbeddingConfig.from_identity(
        identity,
        document_prefix="search_document: ",
        query_prefix="search_query: ",
    )
    assert config.truncate is False
    assert config.model == identity.model
    assert config.config_fingerprint == fingerprint_json(config.model_dump(mode="json"))
    assert len(config.config_fingerprint) == 64

    other_prefix = EmbeddingConfig.from_identity(
        identity,
        document_prefix="search_document: ",
        query_prefix="",
    )
    assert other_prefix.config_fingerprint != config.config_fingerprint
    other_digest = EmbeddingConfig.from_identity(
        EmbeddingIdentity(
            model="nomic-embed-text:latest",
            model_digest="c" * 64,
            dimensions=768,
        ),
        document_prefix="search_document: ",
        query_prefix="search_query: ",
    )
    assert other_digest.config_fingerprint != config.config_fingerprint

    with pytest.raises(ValidationError):
        EmbeddingIdentity(
            model="nomic-embed-text:cloud",
            model_digest="b" * 64,
            dimensions=768,
        )
    with pytest.raises(ValidationError):
        EmbeddingConfig(
            model="nomic-embed-text:latest",
            model_digest="b" * 64,
            dimensions=768,
            document_prefix="bad\nprefix",
        )
    with pytest.raises(ValidationError):
        EmbeddingConfig(
            model="nomic-embed-text:latest",
            model_digest="b" * 64,
            dimensions=768,
            truncate=True,  # type: ignore[arg-type]
        )


def test_vector_index_meta_reconstructs_and_checks_configs() -> None:
    from datetime import UTC, datetime

    now = datetime(2026, 1, 1, tzinfo=UTC)
    chunking = ChunkingConfig(max_chars=100, overlap_chars=10)
    embedding = EmbeddingConfig.from_identity(
        EmbeddingIdentity(
            model="fake-embed",
            model_digest="d" * 64,
            dimensions=4,
        ),
        document_prefix="doc ",
        query_prefix="query ",
    )
    meta = VectorIndexMeta.create(
        collection_name="lexground_chunks",
        embedding=embedding,
        chunking=chunking,
        now=now,
    )
    assert meta.embedding_config() == embedding
    assert meta.chunking_config() == chunking
    assert meta.distance == "Cosine"

    tampered = meta.model_copy(update={"embedding_config_fingerprint": "0" * 64})
    with pytest.raises(ValueError):
        tampered.embedding_config()
    tampered_chunks = meta.model_copy(update={"chunk_config_fingerprint": "0" * 64})
    with pytest.raises(ValueError):
        tampered_chunks.chunking_config()


def test_retrieval_response_and_hit_invariants() -> None:
    document, chunks, _ = make_chunks(["alpha beta", "gamma delta"], max_chars=50)
    assert document.doc_id != DOC_ID
    chunk = chunks[0]
    hit = RetrievalHit(
        rank=1,
        score=0.5,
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
    response = RetrievalResponse(
        doc_id=document.doc_id,
        method="semantic",
        top_k=5,
        query_sha256=sha256_text("alpha"),
        score_kind="cosine_similarity",
        hits=[hit],
    )
    assert response.hits[0].doc_id == document.doc_id

    with pytest.raises(ValidationError):
        RetrievalHit.model_validate({**hit.model_dump(), "score": math.inf})
    with pytest.raises(ValidationError):
        RetrievalHit.model_validate({**hit.model_dump(), "page_char_end": hit.page_char_end + 1})
    with pytest.raises(ValidationError):
        RetrievalResponse.model_validate(
            {
                **response.model_dump(),
                "hits": [hit.model_dump(), {**hit.model_dump(), "rank": 2}],
            }
        )
    with pytest.raises(ValidationError):
        RetrievalResponse.model_validate(
            {
                **response.model_dump(),
                "hits": [{**hit.model_dump(), "rank": 2}],
            }
        )
    with pytest.raises(ValidationError):
        RetrievalResponse.model_validate(
            {
                **response.model_dump(),
                "doc_id": "doc_" + "f" * 64,
                "hits": [hit.model_dump()],
            }
        )
    assert canonical_json({"x": 1}) == '{"x":1}'
    assert IndexState.READY.value == "ready"
    status = IndexStatus(
        doc_id=document.doc_id,
        state=IndexState.PENDING,
        ready=False,
        chunk_count=0,
    )
    assert status.point_count is None

    with pytest.raises(ValidationError):
        Chunk.model_validate({**chunk.model_dump(), "sha256": "0" * 64})
    assert len(DOC_ID) == 68
