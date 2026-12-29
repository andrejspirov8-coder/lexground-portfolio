"""CLI tests for R2 index, index-status, retrieve and error contracts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from lexground.cli import main
from lexground.config import Settings
from lexground.service import LexGroundService
from tests.pdf_test_utils import write_pdf
from tests.retrieval_test_utils import FakeEmbeddingProvider, fixed_clock


def _configure_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LEXGROUND_ENVIRONMENT", "test")
    monkeypatch.setenv("LEXGROUND_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LEXGROUND_EMBEDDING_MODEL", "fake-embed")
    monkeypatch.setenv("LEXGROUND_CHUNK_MAX_CHARS", "60")
    monkeypatch.setenv("LEXGROUND_CHUNK_OVERLAP_CHARS", "10")
    monkeypatch.setenv("LEXGROUND_EMBEDDING_DOCUMENT_PREFIX", "doc: ")
    monkeypatch.setenv("LEXGROUND_EMBEDDING_QUERY_PREFIX", "qry: ")


def _patch_service(monkeypatch: pytest.MonkeyPatch) -> None:
    def factory(_settings: Settings) -> FakeEmbeddingProvider:
        return FakeEmbeddingProvider(model="fake-embed", dimensions=4)

    def build(settings: Settings) -> LexGroundService:
        return LexGroundService(
            settings,
            embedding_provider_factory=factory,
            clock=fixed_clock(),
        )

    monkeypatch.setattr("lexground.cli.LexGroundService", build)


def _single_line_json(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    assert len(lines) == 1, text
    payload = json.loads(lines[0])
    assert isinstance(payload, dict)
    return payload


def test_cli_ingest_index_status_retrieve_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    _patch_service(monkeypatch)
    pdf = write_pdf(
        tmp_path / "contract.pdf",
        [["alpha alpha disclosure clause"], ["beta payment terms"]],
    )

    assert main(["ingest", str(pdf)]) == 0
    ingest_capture = capsys.readouterr()
    assert ingest_capture.err == ""
    document = _single_line_json(ingest_capture.out)
    doc_id = document["doc_id"]

    assert main(["index-status", doc_id]) == 0
    status_capture = capsys.readouterr()
    assert status_capture.err == ""
    pending = _single_line_json(status_capture.out)
    assert pending["doc_id"] == doc_id
    assert pending["state"] == "pending"
    assert pending["ready"] is False

    assert main(["index", doc_id]) == 0
    index_capture = capsys.readouterr()
    assert index_capture.err == ""
    ready = _single_line_json(index_capture.out)
    assert ready["doc_id"] == doc_id
    assert ready["state"] == "ready"
    assert ready["ready"] is True
    assert ready["chunk_count"] > 0
    assert ready["point_count"] == ready["chunk_count"]
    assert ready["embedding_model"] == "fake-embed"
    assert ready["dimensions"] == 4
    assert ready["chunker_version"] == "page-window-v1"
    assert ready["chunk_config_fingerprint"]
    assert ready["embedding_config_fingerprint"]

    assert main(["index-status", doc_id]) == 0
    status_ready = _single_line_json(capsys.readouterr().out)
    assert status_ready["state"] == "ready"
    assert status_ready["ready"] is True
    assert status_ready["chunk_count"] == ready["chunk_count"]
    assert status_ready["point_count"] == ready["chunk_count"]

    assert main(["retrieve", doc_id, "--query", "alpha", "--top-k", "2"]) == 0
    semantic_capture = capsys.readouterr()
    assert semantic_capture.err == ""
    semantic = _single_line_json(semantic_capture.out)
    assert semantic["doc_id"] == doc_id
    assert semantic["method"] == "semantic"
    assert semantic["top_k"] == 2
    assert semantic["score_kind"] == "cosine_similarity"
    assert semantic["embedding_model"] == "fake-embed"
    assert semantic["model_digest"] == "a" * 64
    assert 1 <= len(semantic["hits"]) <= 2
    assert [hit["rank"] for hit in semantic["hits"]] == list(range(1, len(semantic["hits"]) + 1))
    for hit in semantic["hits"]:
        assert hit["doc_id"] == doc_id
        assert hit["sha256"]
        assert hit["page_no"] >= 1
        assert hit["text"]
        # Retrieval response never echoes the raw query, only its hash.
        assert "query" not in hit
    assert "alpha" in semantic["hits"][0]["text"].lower()
    assert semantic["hits"][0]["score"] >= semantic["hits"][-1]["score"]

    assert (
        main(["retrieve", doc_id, "--query", "alpha", "--method", "lexical", "--top-k", "1"]) == 0
    )
    lexical_capture = capsys.readouterr()
    assert lexical_capture.err == ""
    lexical = _single_line_json(lexical_capture.out)
    assert lexical["method"] == "lexical"
    assert lexical["score_kind"] == "bm25_negated"
    assert lexical["embedding_model"] is None
    assert lexical["model_digest"] is None
    assert len(lexical["hits"]) == 1
    assert lexical["hits"][0]["doc_id"] == doc_id

    assert main(["index", doc_id, "--rebuild"]) == 0
    rebuilt = _single_line_json(capsys.readouterr().out)
    assert rebuilt["state"] == "ready"
    assert rebuilt["chunk_count"] == ready["chunk_count"]


def test_cli_runtime_errors_are_structured_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    _patch_service(monkeypatch)
    pdf = write_pdf(tmp_path / "contract.pdf", [["alpha alpha disclosure clause"]])
    assert main(["ingest", str(pdf)]) == 0
    doc_id = _single_line_json(capsys.readouterr().out)["doc_id"]

    cases: list[tuple[list[str], str]] = [
        (["index", "bad-doc-id"], "invalid_document_id"),
        (["index-status", "bad-doc-id"], "invalid_document_id"),
        (["retrieve", "bad-doc-id", "--query", "alpha"], "invalid_document_id"),
        (["index", "doc_" + "f" * 64], "document_not_found"),
        (["index-status", "doc_" + "f" * 64], "document_not_found"),
        (
            ["retrieve", "doc_" + "f" * 64, "--query", "alpha"],
            "document_not_found",
        ),
        (["retrieve", doc_id, "--query", "alpha"], "index_not_ready"),
        (["retrieve", doc_id, "--query", "   "], "invalid_query"),
        (["retrieve", doc_id, "--query", "alpha", "--top-k", "0"], "invalid_top_k"),
        (["retrieve", doc_id, "--query", "alpha", "--top-k", "51"], "invalid_top_k"),
        (["retrieve", doc_id, "--query", "alpha", "--method", "hybrid"], "invalid_method"),
    ]
    for argv, expected_code in cases:
        assert main(argv) == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        error = _single_line_json(captured.err)
        assert error["error"]["code"] == expected_code
        assert "Traceback" not in captured.err


def test_cli_missing_embedding_model_only_blocks_semantic_operations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    monkeypatch.delenv("LEXGROUND_EMBEDDING_MODEL", raising=False)
    _patch_service(monkeypatch)
    pdf = write_pdf(tmp_path / "contract.pdf", [["alpha alpha disclosure clause"]])
    assert main(["ingest", str(pdf)]) == 0
    doc_id = _single_line_json(capsys.readouterr().out)["doc_id"]

    assert main(["index", doc_id]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    error = _single_line_json(captured.err)
    assert error["error"]["code"] == "embedding_model_not_configured"

    assert main(["retrieve", doc_id, "--query", "alpha"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    error = _single_line_json(captured.err)
    assert error["error"]["code"] == "embedding_model_not_configured"

    # Lexical retrieval requires no embedding model and creates no Qdrant path.
    assert main(["retrieve", doc_id, "--query", "alpha", "--method", "lexical"]) == 0
    lexical = _single_line_json(capsys.readouterr().out)
    assert lexical["method"] == "lexical"
    assert lexical["hits"]
    assert not (tmp_path / "data" / "qdrant").exists()


def test_cli_invalid_configuration_exits_two_with_structured_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    monkeypatch.setenv("LEXGROUND_CHUNK_MAX_CHARS", "10")
    monkeypatch.setenv("LEXGROUND_CHUNK_OVERLAP_CHARS", "10")
    doc_id = "doc_" + "a" * 64
    for argv in (
        ["index", doc_id],
        ["index-status", doc_id],
        ["retrieve", doc_id, "--query", "alpha"],
        ["ingest", str(tmp_path / "missing.pdf")],
    ):
        assert main(argv) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        error = _single_line_json(captured.err)
        assert error["error"]["code"] == "invalid_configuration"
        assert "Traceback" not in captured.err


def test_cli_argparse_usage_errors_exit_two(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    doc_id = "doc_" + "a" * 64
    with pytest.raises(SystemExit) as exc:
        main(["retrieve", doc_id, "--query", "alpha", "--top-k", "not-an-int"])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "usage:" in captured.err
    with pytest.raises(SystemExit) as missing:
        main(["retrieve", doc_id])
    assert missing.value.code == 2
    assert "usage:" in capsys.readouterr().err


def test_cli_error_messages_do_not_echo_query_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    _patch_service(monkeypatch)
    pdf = write_pdf(tmp_path / "contract.pdf", [["alpha alpha disclosure clause"]])
    assert main(["ingest", str(pdf)]) == 0
    doc_id = _single_line_json(capsys.readouterr().out)["doc_id"]
    secret_query = "confidential-query-" + "x" * 2100
    assert main(["retrieve", doc_id, "--query", secret_query]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "confidential-query" not in captured.err
    error = _single_line_json(captured.err)
    assert error["error"]["code"] == "invalid_query"
