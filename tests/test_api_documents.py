"""Offline tests for R6A document, index, retrieval and analysis endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lexground.analyze.provider import FakeFindingModel
from lexground.api import create_app
from lexground.config import Settings
from lexground.service import LexGroundService
from tests.analysis_test_utils import draft_json, valid_claim
from tests.pdf_test_utils import make_pdf_bytes
from tests.retrieval_test_utils import FakeEmbeddingProvider

pytestmark = pytest.mark.integration
BASE_URL = "http://127.0.0.1:8000"
CSRF = {"X-LexGround-CSRF": "1"}
QUESTION = "What notice is required for termination?"
CLAUSE = "Either party can terminate this agreement upon thirty days of written notice."


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "data_dir": tmp_path / "data",
        "pdf_sandbox_mode": "process-only",
        "embedding_model": "fake-embed",
        "generation_model": "fake-model",
        "analysis_retrieval_method": "lexical",
        "generation_max_retries": 0,
        "chunk_max_chars": 500,
        "chunk_overlap_chars": 0,
    }
    values.update(overrides)
    return Settings(**values)


def _build_app(
    tmp_path: Path,
    *,
    responses: list[Any] | None = None,
    **overrides: Any,
) -> tuple[FastAPI, dict[str, Any]]:
    settings = _settings(tmp_path, **overrides)
    state: dict[str, Any] = {
        "embed_calls": [],
        "responses": list(responses or []),
        "generation_calls": [],
    }

    def embedding_factory(current: Settings) -> FakeEmbeddingProvider:
        return FakeEmbeddingProvider(
            model=current.embedding_model or "fake-embed",
            embed_calls=state["embed_calls"],
        )

    def generation_factory(current: Settings) -> FakeFindingModel:
        return FakeFindingModel(
            model=current.generation_model or "fake-model",
            responses=state["responses"],
            calls=state["generation_calls"],
        )

    service = LexGroundService(
        settings,
        embedding_provider_factory=embedding_factory,
        generation_provider_factory=generation_factory,
    )
    return create_app(settings, service=service), state


def _upload(
    client: TestClient,
    *,
    filename: str = "Contract.PDF",
    data: bytes | None = None,
    field: str = "file",
) -> Any:
    payload = make_pdf_bytes([["Synthetic upload page one."]]) if data is None else data
    return client.post(
        "/api/v1/documents",
        headers=CSRF,
        files={field: (filename, payload, "application/pdf")},
    )


def test_upload_list_get_and_path_traversal_filename(tmp_path: Path) -> None:
    app, _ = _build_app(tmp_path)
    with TestClient(app, base_url=BASE_URL) as client:
        first = _upload(client)
        traversal = _upload(
            client,
            filename="../../evil/Deal.pdf",
            data=make_pdf_bytes([["Different synthetic traversal page."]]),
        )
        listed = client.get("/api/v1/documents")
        fetched = client.get(f"/api/v1/documents/{first.json()['doc_id']}")
        invalid_id = client.get("/api/v1/documents/not-a-doc")
        missing = client.get("/api/v1/documents/doc_" + "f" * 64)
    assert first.status_code == 201
    first_body = first.json()
    assert first_body["metadata"]["original_filename"] == "Contract.PDF"
    assert first_body["pages"][0]["page_no"] == 1
    assert traversal.status_code == 201
    assert traversal.json()["metadata"]["original_filename"] == "Deal.pdf"
    assert not (tmp_path / "evil").exists()
    assert listed.status_code == 200
    summaries = listed.json()
    assert [item["doc_id"] for item in summaries] == [
        first_body["doc_id"],
        traversal.json()["doc_id"],
    ]
    for summary in summaries:
        assert "text" not in summary
        assert "pages" not in summary
        assert "Synthetic upload page one." not in str(summary)
        assert "pages" not in summary
    assert fetched.status_code == 200
    assert fetched.json() == first_body
    assert invalid_id.status_code == 400
    assert invalid_id.json()["error"]["code"] == "invalid_document_id"
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "document_not_found"


def test_upload_validation_and_size_limits(tmp_path: Path) -> None:
    pdf = make_pdf_bytes([["Sized synthetic page."]])
    app, _ = _build_app(tmp_path, max_pdf_bytes=len(pdf) + 8)
    with TestClient(app, base_url=BASE_URL) as client:
        wrong_extension = _upload(client, filename="contract.txt", data=pdf)
        wrong_magic = _upload(client, filename="contract.pdf", data=b"NOT A PDF")
        empty = _upload(client, filename="contract.pdf", data=b"")
        oversized = _upload(client, filename="contract.pdf", data=pdf + b"x" * 32)
        wrong_field = _upload(client, field="other", data=pdf)
        empty_body = client.post("/api/v1/documents", headers=CSRF)
    assert wrong_extension.status_code == 415
    assert wrong_extension.json()["error"]["code"] == "unsupported_type"
    assert wrong_magic.status_code == 415
    assert wrong_magic.json()["error"]["code"] == "unsupported_type"
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "zero_byte"
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "oversized_file"
    assert wrong_field.status_code == 400
    assert wrong_field.json()["error"]["code"] == "invalid_upload"
    assert empty_body.status_code == 400
    assert empty_body.json()["error"]["code"] in {"invalid_upload", "bad_request"}
    for response in (wrong_extension, wrong_magic, empty, oversized, wrong_field, empty_body):
        assert "detail" not in response.json()
        assert str(tmp_path) not in response.text
        assert "Sized synthetic page." not in response.text


def test_upload_body_limit_is_enforced_before_buffering(tmp_path: Path) -> None:
    app, _ = _build_app(tmp_path, max_pdf_bytes=1024)
    huge = b"%PDF-1.7\n" + b"x" * (70 * 1024)
    with TestClient(app, base_url=BASE_URL) as client:
        response = _upload(client, data=huge)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert "xxxx" not in response.text


def test_index_retrieve_analyze_round_trip(tmp_path: Path) -> None:
    app, state = _build_app(tmp_path)
    pdf = make_pdf_bytes([[CLAUSE]])
    with TestClient(app, base_url=BASE_URL) as client:
        uploaded = _upload(client, data=pdf)
        assert uploaded.status_code == 201
        document = uploaded.json()
        doc_id = document["doc_id"]

        pending = client.get(f"/api/v1/documents/{doc_id}/index-status")
        assert pending.status_code == 200
        assert pending.json()["state"] == "pending"
        assert pending.json()["ready"] is False

        not_ready = client.post(
            f"/api/v1/documents/{doc_id}/retrieve",
            headers=CSRF,
            json={"query": QUESTION, "method": "semantic"},
        )
        assert not_ready.status_code == 409
        assert not_ready.json()["error"]["code"] == "index_not_ready"

        indexed = client.post(f"/api/v1/documents/{doc_id}/index", headers=CSRF)
        assert indexed.status_code == 200
        assert indexed.json()["ready"] is True
        assert indexed.json()["chunk_count"] >= 1
        rebuilt = client.post(
            f"/api/v1/documents/{doc_id}/index",
            headers=CSRF,
            json={"rebuild": True},
        )
        assert rebuilt.status_code == 200
        assert rebuilt.json()["ready"] is True

        semantic = client.post(
            f"/api/v1/documents/{doc_id}/retrieve",
            headers=CSRF,
            json={"query": QUESTION, "top_k": 2, "method": "semantic"},
        )
        assert semantic.status_code == 200
        assert semantic.json()["method"] == "semantic"
        assert semantic.json()["score_kind"] == "cosine_similarity"
        assert len(semantic.json()["hits"]) <= 2

        lexical = client.post(
            f"/api/v1/documents/{doc_id}/retrieve",
            headers=CSRF,
            json={"query": "thirty days written notice", "top_k": 5, "method": "lexical"},
        )
        assert lexical.status_code == 200
        lexical_body = lexical.json()
        hit = lexical_body["hits"][0]
        assert hit["text"]

        state["responses"].append(
            draft_json(
                answer=CLAUSE,
                claims=[
                    valid_claim(
                        doc_id=doc_id,
                        chunk_id=hit["chunk_id"],
                        page_no=hit["page_no"],
                        quote=CLAUSE,
                        text=CLAUSE,
                    )
                ],
            )
        )
        analyzed = client.post(
            f"/api/v1/documents/{doc_id}/analyze",
            headers=CSRF,
            json={
                "question": QUESTION,
                "method": "lexical",
                "top_k": 5,
                "temperature": 0,
                "seed": 0,
                "max_retries": 0,
                "timeout_seconds": 10,
            },
        )
        assert analyzed.status_code == 200
        assert analyzed.json()["status"] == "answered"
        assert analyzed.json()["claims"][0]["supported_by_verified_citations"] is True
        assert len(state["generation_calls"]) == 1

        state["responses"].append("not-json")
        failed = client.post(
            f"/api/v1/documents/{doc_id}/analyze",
            headers=CSRF,
            json={"question": QUESTION, "method": "lexical", "max_retries": 0},
        )
        assert failed.status_code == 200
        assert failed.json()["status"] == "generation_failed"
        assert failed.json()["error_code"] == "generation_invalid_response"


def test_document_endpoint_validation_and_error_mappings(tmp_path: Path) -> None:
    app, _ = _build_app(tmp_path)
    missing_doc_id = "doc_" + "e" * 64
    with TestClient(app, base_url=BASE_URL) as client:
        uploaded = _upload(client, data=make_pdf_bytes([[CLAUSE]]))
        doc_id = uploaded.json()["doc_id"]
        bad_id = client.get("/api/v1/documents/bad-id")
        missing_index = client.get(f"/api/v1/documents/{missing_doc_id}/index-status")
        invalid_index_id = client.post("/api/v1/documents/bad-id/index", headers=CSRF)
        bad_query = client.post(
            f"/api/v1/documents/{doc_id}/retrieve",
            headers=CSRF,
            json={"query": "   ", "method": "lexical"},
        )
        bad_top_k = client.post(
            f"/api/v1/documents/{doc_id}/retrieve",
            headers=CSRF,
            json={"query": "notice", "top_k": 0, "method": "lexical"},
        )
        bad_method = client.post(
            f"/api/v1/documents/{doc_id}/retrieve",
            headers=CSRF,
            json={"query": "notice", "method": "fuzzy"},
        )
        bad_analysis_options = client.post(
            f"/api/v1/documents/{doc_id}/analyze",
            headers=CSRF,
            json={"question": QUESTION, "top_k": 0},
        )
        empty_question = client.post(
            f"/api/v1/documents/{doc_id}/analyze",
            headers=CSRF,
            json={"question": "  "},
        )
        missing_analysis_doc = client.post(
            f"/api/v1/documents/{missing_doc_id}/analyze",
            headers=CSRF,
            json={"question": QUESTION},
        )
        extra_field = client.post(
            f"/api/v1/documents/{doc_id}/analyze",
            headers=CSRF,
            json={"question": QUESTION, "secret_marker": "SHOULD_NOT_LEAK"},
        )
    assert bad_id.status_code == 400
    assert bad_id.json()["error"]["code"] == "invalid_document_id"
    assert missing_index.status_code == 404
    assert missing_index.json()["error"]["code"] == "document_not_found"
    assert invalid_index_id.status_code == 400
    assert invalid_index_id.json()["error"]["code"] == "invalid_document_id"
    assert bad_query.status_code == 400
    assert bad_query.json()["error"]["code"] == "invalid_query"
    assert bad_top_k.status_code == 400
    assert bad_top_k.json()["error"]["code"] == "invalid_top_k"
    assert bad_method.status_code == 400
    assert bad_method.json()["error"]["code"] == "invalid_method"
    assert bad_analysis_options.status_code == 400
    assert bad_analysis_options.json()["error"]["code"] == "invalid_analysis_options"
    assert empty_question.status_code == 400
    assert empty_question.json()["error"]["code"] == "invalid_question"
    assert missing_analysis_doc.status_code == 404
    assert missing_analysis_doc.json()["error"]["code"] == "document_not_found"
    assert extra_field.status_code == 422
    assert extra_field.json()["error"]["code"] == "validation_error"
    assert "SHOULD_NOT_LEAK" not in extra_field.text


def test_unconfigured_models_map_to_503(tmp_path: Path) -> None:
    app, _ = _build_app(tmp_path, embedding_model=None, generation_model=None)
    with TestClient(app, base_url=BASE_URL) as client:
        uploaded = _upload(client, data=make_pdf_bytes([[CLAUSE]]))
        doc_id = uploaded.json()["doc_id"]
        indexed = client.post(f"/api/v1/documents/{doc_id}/index", headers=CSRF)
        retrieved = client.post(
            f"/api/v1/documents/{doc_id}/retrieve",
            headers=CSRF,
            json={"query": QUESTION, "method": "semantic"},
        )
        analyzed = client.post(
            f"/api/v1/documents/{doc_id}/analyze",
            headers=CSRF,
            json={"question": QUESTION, "method": "lexical"},
        )
    assert indexed.status_code == 503
    assert indexed.json()["error"]["code"] == "embedding_model_not_configured"
    assert retrieved.status_code == 503
    assert retrieved.json()["error"]["code"] == "embedding_model_not_configured"
    assert analyzed.status_code == 503
    assert analyzed.json()["error"]["code"] == "generation_model_not_configured"
