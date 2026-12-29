"""Shared offline fixtures for R3 analysis tests."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from lexground.analyze.context import build_evidence_context
from lexground.analyze.models import (
    AnalysisOptions,
    ClaimDraft,
    EvidenceContext,
    FindingDraft,
    ProposedCitation,
)
from lexground.models import IngestedDocument
from lexground.retrieval_models import (
    Chunk,
    ChunkingConfig,
    RetrievalHit,
    RetrievalResponse,
    sha256_text,
)
from tests.retrieval_test_utils import make_chunks, make_document


def make_analysis_fixture(
    page_texts: list[str],
    *,
    max_chars: int = 500,
    overlap_chars: int = 0,
    doc_byte: int = 0,
) -> tuple[IngestedDocument, list[Chunk], ChunkingConfig]:
    return make_chunks(
        page_texts,
        max_chars=max_chars,
        overlap_chars=overlap_chars,
        doc_byte=doc_byte,
    )


def make_retrieval_response(
    document: IngestedDocument,
    chunks: Sequence[Chunk],
    *,
    method: Literal["semantic", "lexical"] = "lexical",
    top_k: int = 5,
) -> RetrievalResponse:
    hits: list[RetrievalHit] = []
    for rank, chunk in enumerate(chunks[:top_k], start=1):
        hits.append(
            RetrievalHit(
                rank=rank,
                score=float(-rank),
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
        method=method,
        top_k=top_k,
        query_sha256=sha256_text("what is the notice period?"),
        score_kind="bm25_negated" if method == "lexical" else "cosine_similarity",
        embedding_model=None if method == "lexical" else "fake-embed",
        model_digest=None if method == "lexical" else "a" * 64,
        hits=hits,
    )


def make_context(
    document: IngestedDocument,
    chunks: Sequence[Chunk],
    *,
    budget_chars: int = 8000,
    method: Literal["semantic", "lexical"] = "lexical",
) -> EvidenceContext:
    retrieval = make_retrieval_response(document, chunks, method=method)
    return build_evidence_context(
        document=document,
        chunks=chunks,
        retrieval=retrieval,
        budget_chars=budget_chars,
    )


def draft_json(
    *,
    answer: str = "The notice period is thirty days.",
    claims: list[dict[str, Any]] | None = None,
    abstained: bool = False,
    abstention_reason: str | None = None,
) -> str:
    import json

    payload: dict[str, Any] = {
        "answer": answer,
        "abstained": abstained,
        "abstention_reason": abstention_reason,
        "claims": claims or [],
    }
    return json.dumps(payload)


def valid_claim(
    *,
    chunk_id: str,
    doc_id: str,
    page_no: int,
    quote: str,
    text: str = "Written notice of thirty days is required.",
) -> dict[str, Any]:
    return {
        "text": text,
        "citations": [
            {
                "doc_id": doc_id,
                "chunk_id": chunk_id,
                "page_no": page_no,
                "quote": quote,
            }
        ],
    }


def make_draft(
    *,
    quote: str,
    document: IngestedDocument,
    chunk: Chunk,
) -> FindingDraft:
    return FindingDraft(
        answer="Yes, thirty days written notice applies.",
        abstained=False,
        claims=[
            ClaimDraft(
                text="Thirty days written notice applies.",
                citations=[
                    ProposedCitation(
                        doc_id=document.doc_id,
                        chunk_id=chunk.chunk_id,
                        page_no=chunk.page_no,
                        quote=quote,
                    )
                ],
            )
        ],
    )


def default_options(**overrides: Any) -> AnalysisOptions:
    values: dict[str, Any] = {
        "top_k": 5,
        "retrieval_method": "lexical",
        "max_context_chars": 8000,
        "max_prompt_chars": 24000,
        "temperature": 0.0,
        "seed": 0,
        "max_predict": 512,
        "num_ctx": 8192,
        "max_retries": 1,
        "timeout_seconds": 30.0,
    }
    values.update(overrides)
    return AnalysisOptions(**values)


__all__ = [
    "default_options",
    "draft_json",
    "make_analysis_fixture",
    "make_context",
    "make_document",
    "make_draft",
    "make_retrieval_response",
    "valid_claim",
]
