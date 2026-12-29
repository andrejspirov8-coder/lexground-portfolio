"""Offline CLI tests for the R3 ``analyze`` command and error/exit contracts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from lexground.analyze.provider import FakeFindingModel
from lexground.cli import main
from lexground.config import Settings
from lexground.service import LexGroundService
from tests.analysis_test_utils import draft_json, valid_claim
from tests.pdf_test_utils import write_pdf
from tests.retrieval_test_utils import fixed_clock

pytestmark = pytest.mark.integration

QUESTION = "What notice is required to terminate the agreement?"
DOCUMENT_LINES = [
    "Either party may terminate this Agreement upon thirty days prior written notice.",
    "All written notices must be delivered to the addresses listed in this Agreement.",
]


def _configure_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LEXGROUND_ENVIRONMENT", "test")
    monkeypatch.setenv("LEXGROUND_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LEXGROUND_GENERATION_MODEL", "fake-gen")
    monkeypatch.setenv("LEXGROUND_ANALYSIS_RETRIEVAL_METHOD", "lexical")
    monkeypatch.setenv("LEXGROUND_CHUNK_MAX_CHARS", "300")
    monkeypatch.setenv("LEXGROUND_CHUNK_OVERLAP_CHARS", "20")
    monkeypatch.setenv("LEXGROUND_ANALYSIS_MAX_CONTEXT_CHARS", "2000")
    monkeypatch.setenv("LEXGROUND_ANALYSIS_MAX_PROMPT_CHARS", "12000")


def _single_line_json(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    assert len(lines) == 1, text
    payload = json.loads(lines[0])
    assert isinstance(payload, dict)
    return payload


def _patch_cli_service(monkeypatch: pytest.MonkeyPatch, fake: FakeFindingModel) -> None:
    def factory(_settings: Settings) -> FakeFindingModel:
        return fake

    def build(settings: Settings) -> LexGroundService:
        return LexGroundService(
            settings,
            generation_provider_factory=factory,
            clock=fixed_clock(),
        )

    monkeypatch.setattr("lexground.cli.LexGroundService", build)


def _ingest_fixture(tmp_path: Path) -> tuple[str, Any]:
    service = LexGroundService(Settings(), clock=fixed_clock())
    pdf = write_pdf(tmp_path / "contract.pdf", [DOCUMENT_LINES])
    document = service.ingest_file(pdf)
    hits = service.retrieve(document.doc_id, QUESTION, method="lexical").hits
    assert hits
    return document.doc_id, hits[0]


def test_cli_analyze_answered_stdout_json_and_options(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    doc_id, hit = _ingest_fixture(tmp_path)
    fake = FakeFindingModel(
        model="fake-gen",
        responses=[
            draft_json(
                answer="Thirty days prior written notice is required.",
                claims=[
                    valid_claim(
                        chunk_id=hit.chunk_id,
                        doc_id=doc_id,
                        page_no=hit.page_no,
                        quote=hit.text,
                    )
                ],
            )
        ],
    )
    _patch_cli_service(monkeypatch, fake)
    exit_code = main(
        [
            "analyze",
            doc_id,
            "--question",
            QUESTION,
            "--top-k",
            "3",
            "--seed",
            "9",
            "--max-predict",
            "256",
            "--num-ctx",
            "2048",
            "--timeout-seconds",
            "22.5",
            "--max-retries",
            "0",
        ]
    )
    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    payload = _single_line_json(captured.out)
    assert payload["schema_version"] == "lexground.analysis.v1"
    assert payload["status"] == "answered"
    assert payload["abstained"] is False
    assert payload["doc_id"] == doc_id
    assert payload["answer"] == "Written notice of thirty days is required."
    assert len(payload["claims"]) == 1
    assert payload["claims"][0]["supported_by_verified_citations"] is True
    assert len(payload["verified_citations"]) == 1
    citation = payload["verified_citations"][0]
    assert citation["status"] == "exact_match"
    assert citation["verified"] is True
    assert citation["verified_doc_id"] == doc_id
    assert citation["char_start"] is not None
    assert citation["char_end"] is not None
    assert payload["verification"]["verified_citations"] == 1
    assert payload["retrieval"]["method"] == "lexical"
    assert payload["retrieval"]["top_k"] == 3
    assert payload["generation"]["model"] == "fake-gen"
    assert payload["generation"]["model_digest"] == "b" * 64
    assert payload["generation"]["server_version"] == "fake-0.0"
    assert payload["generation"]["options"] == {
        "temperature": 0.0,
        "seed": 9,
        "max_predict": 256,
        "num_ctx": 2048,
        "stream": False,
        "think": False,
    }
    assert payload["generation"]["prompt_version"] == "r3-analysis-v1"
    assert fake.calls[0]["timeout_seconds"] == 22.5
    assert len(fake.calls) == 1
    assert fake.closed is True


def test_cli_analyze_no_evidence_abstains_exit_zero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    doc_id, _hit = _ingest_fixture(tmp_path)
    fake = FakeFindingModel(model="fake-gen", responses=[])
    _patch_cli_service(monkeypatch, fake)
    exit_code = main(["analyze", doc_id, "--question", "xyzzy quux nonexistentterm"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    payload = _single_line_json(captured.out)
    assert payload["status"] == "abstained"
    assert payload["abstained"] is True
    assert payload["abstention_reason"] == "no_evidence"
    assert payload["claims"] == []
    assert payload["verified_citations"] == []
    assert payload["generation"]["status"] == "not_called"
    assert fake.calls == []


def test_cli_analyze_verification_failure_stdout_json_exit_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    doc_id, hit = _ingest_fixture(tmp_path)
    fake = FakeFindingModel(
        model="fake-gen",
        responses=[
            draft_json(
                answer="Unsupported answer.",
                claims=[
                    valid_claim(
                        chunk_id=hit.chunk_id,
                        doc_id=doc_id,
                        page_no=hit.page_no,
                        quote="This fabricated quotation does not appear in the agreement text.",
                    )
                ],
            )
        ],
    )
    _patch_cli_service(monkeypatch, fake)
    exit_code = main(["analyze", doc_id, "--question", QUESTION, "--max-retries", "0"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.err == ""
    payload = _single_line_json(captured.out)
    assert payload["status"] == "verification_failed"
    assert payload["answer"] is None
    assert payload["verified_citations"] == []
    assert payload["rejected_claims"][0]["supported_by_verified_citations"] is False
    assert payload["verification_results"][0]["status"] == "quote_not_found"
    assert payload["error_code"] is None


def test_cli_analyze_runtime_errors_and_invalid_config_have_structured_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env(monkeypatch, tmp_path)
    doc_id, _hit = _ingest_fixture(tmp_path)
    missing_doc = "doc_" + "0" * 64
    assert main(["analyze", missing_doc, "--question", QUESTION]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    error = _single_line_json(captured.err)
    assert error["error"]["code"] == "document_not_found"

    assert main(["analyze", doc_id, "--question", QUESTION, "--top-k", "0"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert _single_line_json(captured.err)["error"]["code"] == "invalid_analysis_options"

    monkeypatch.delenv("LEXGROUND_GENERATION_MODEL")
    assert main(["analyze", doc_id, "--question", QUESTION]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert _single_line_json(captured.err)["error"]["code"] == "generation_model_not_configured"

    monkeypatch.setenv("LEXGROUND_OLLAMA_HOST", "http://example.com:11434")
    assert main(["analyze", doc_id, "--question", QUESTION]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    error = _single_line_json(captured.err)
    assert error["error"]["code"] == "invalid_configuration"
    assert "message" in error["error"]
