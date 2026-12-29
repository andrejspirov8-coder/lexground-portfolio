"""Offline tests for the R1 ``lexground ingest`` CLI contract."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from lexground.cli import main
from lexground.storage import DB_FILENAME
from tests.pdf_test_utils import (
    make_encrypted_pdf_bytes,
    make_pdf_bytes,
    write_pdf,
)


def _set_data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    monkeypatch.setenv("LEXGROUND_DATA_DIR", str(data_dir))
    return data_dir


def _error_response(captured_stdout: str, captured_stderr: str) -> dict[str, Any]:
    assert captured_stdout == ""
    assert "Traceback" not in captured_stderr
    assert captured_stderr.count("\n") == 1
    payload = json.loads(captured_stderr)
    assert isinstance(payload, dict)
    assert set(payload) == {"error"}
    error = payload["error"]
    assert isinstance(error, dict)
    assert set(error) == {"code", "message"}
    assert isinstance(error["code"], str)
    assert isinstance(error["message"], str) and error["message"]
    return payload


def test_cli_ingest_emits_schema_valid_json_and_persists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    pdf_path = write_pdf(
        tmp_path / "nda.pdf",
        [["Synthetic NDA page one", "Second line"], ["Synthetic NDA page two"]],
        title="CLI Test NDA",
        author="CLI Test Author",
        subject="CLI Test Subject",
        keywords="synthetic, cli",
    )
    pdf_bytes = pdf_path.read_bytes()
    expected_sha = hashlib.sha256(pdf_bytes).hexdigest()

    assert main(["ingest", str(pdf_path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["doc_id"] == f"doc_{expected_sha}"
    assert payload["sha256"] == expected_sha
    assert payload["page_count"] == 2
    assert payload["parser"]["name"] == "pypdfium2"
    assert payload["parser"]["version"]
    assert payload["parser"]["pdfium_version"]
    assert payload["metadata"]["title"] == "CLI Test NDA"
    assert payload["metadata"]["author"] == "CLI Test Author"
    assert payload["metadata"]["subject"] == "CLI Test Subject"
    assert payload["metadata"]["keywords"] == "synthetic, cli"
    assert payload["metadata"]["original_filename"] == "nda.pdf"
    assert payload["metadata"]["file_size_bytes"] == len(pdf_bytes)
    assert [page["page_no"] for page in payload["pages"]] == [1, 2]
    assert [page["text"] for page in payload["pages"]] == [
        "Synthetic NDA page one\nSecond line",
        "Synthetic NDA page two",
    ]
    assert payload["text"] == "\n".join(page["text"] for page in payload["pages"])
    for page in payload["pages"]:
        start = page["char_start"]
        end = page["char_end"]
        assert payload["text"][start:end] == page["text"]

    stored_path = data_dir / "documents" / f"{expected_sha}.pdf"
    assert stored_path.read_bytes() == pdf_bytes
    assert payload["metadata"]["original_filename"] not in stored_path.name
    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        assert connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 2
    finally:
        connection.close()

    # Re-running the CLI for the same bytes returns the identical stored record.
    assert main(["ingest", str(pdf_path)]) == 0
    second_payload = json.loads(capsys.readouterr().out)
    assert second_payload == payload


def test_cli_ingest_multiple_files_and_mixed_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _set_data_dir(monkeypatch, tmp_path)
    first = write_pdf(tmp_path / "first.pdf", [["First synthetic contract"]])
    second = write_pdf(tmp_path / "second.pdf", [["Second synthetic contract"]])
    bad = tmp_path / "malformed.pdf"
    bad.write_bytes(b"%PDF-1.4\nbroken")

    assert main(["ingest", str(first), str(second)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    outputs = [json.loads(line) for line in captured.out.splitlines()]
    assert len(outputs) == 2
    assert {item["doc_id"] for item in outputs} == {
        f"doc_{hashlib.sha256(first.read_bytes()).hexdigest()}",
        f"doc_{hashlib.sha256(second.read_bytes()).hexdigest()}",
    }

    assert main(["ingest", str(first), str(bad)]) == 1
    captured = capsys.readouterr()
    outputs = [json.loads(line) for line in captured.out.splitlines()]
    assert len(outputs) == 1
    error = json.loads(captured.err)
    assert error["error"]["code"] == "malformed_pdf"
    assert "Traceback" not in captured.err


def test_cli_ingest_structured_error_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _set_data_dir(monkeypatch, tmp_path)

    missing = tmp_path / "missing.pdf"
    wrong_extension = tmp_path / "contract.txt"
    wrong_extension.write_bytes(make_pdf_bytes([["text"]]))
    zero_byte = tmp_path / "zero.pdf"
    zero_byte.write_bytes(b"")
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_bytes(b"SECRET MARKER NOT A PDF")
    malformed = tmp_path / "malformed.pdf"
    malformed.write_bytes(b"%PDF-1.4\ntruncated synthetic body")
    encrypted = tmp_path / "encrypted.pdf"
    encrypted.write_bytes(make_encrypted_pdf_bytes())
    two_pages = write_pdf(tmp_path / "two-pages.pdf", [["Page one"], ["Page two"]])

    cases: list[tuple[Path, str]] = [
        (missing, "file_not_found"),
        (wrong_extension, "unsupported_type"),
        (zero_byte, "zero_byte"),
        (fake_pdf, "unsupported_type"),
        (malformed, "malformed_pdf"),
        (encrypted, "unsupported_encrypted"),
    ]
    for pdf_path, expected_code in cases:
        assert main(["ingest", str(pdf_path)]) == 1
        captured = capsys.readouterr()
        payload = _error_response(captured.out, captured.err)
        assert payload["error"]["code"] == expected_code
        assert str(tmp_path) not in captured.err
        assert str(pdf_path) not in captured.err
        if pdf_path == fake_pdf:
            assert "SECRET MARKER" not in captured.err

    monkeypatch.setenv("LEXGROUND_MAX_PDF_PAGES", "1")
    assert main(["ingest", str(two_pages)]) == 1
    captured = capsys.readouterr()
    payload = _error_response(captured.out, captured.err)
    assert payload["error"]["code"] == "too_many_pages"
    assert str(tmp_path) not in captured.err
    monkeypatch.delenv("LEXGROUND_MAX_PDF_PAGES")

    monkeypatch.setenv("LEXGROUND_MAX_PDF_BYTES", "100")
    assert main(["ingest", str(two_pages)]) == 1
    captured = capsys.readouterr()
    payload = _error_response(captured.out, captured.err)
    assert payload["error"]["code"] == "oversized_file"
    assert str(tmp_path) not in captured.err
    monkeypatch.delenv("LEXGROUND_MAX_PDF_BYTES")


def test_cli_ingest_path_escape_is_structured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    data_dir.mkdir()
    (data_dir / "documents").symlink_to(outside, target_is_directory=True)
    pdf_path = write_pdf(tmp_path / "escape.pdf", [["Traversal attempt"]])
    assert main(["ingest", str(pdf_path)]) == 1
    captured = capsys.readouterr()
    payload = _error_response(captured.out, captured.err)
    assert payload["error"]["code"] == "path_escape"
    assert str(tmp_path) not in captured.err
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("args", [["ingest"], ["unknown-command"]])
def test_cli_ingest_usage_errors_exit_two_on_stderr(tmp_path: Path, args: list[str]) -> None:
    env = os.environ.copy()
    env["LEXGROUND_DATA_DIR"] = str(tmp_path / "data")
    result = subprocess.run(
        [sys.executable, "-m", "lexground", *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert "usage: lexground" in result.stderr
    assert "Traceback" not in result.stderr


def test_cli_config_check_and_ingest_invalid_configuration_subprocess(tmp_path: Path) -> None:
    pdf_path = write_pdf(tmp_path / "contract.pdf", [["Valid PDF"]])
    data_dir = tmp_path / "data"
    env = os.environ.copy()
    env["LEXGROUND_DATA_DIR"] = str(data_dir)
    env["LEXGROUND_ENVIRONMENT"] = "invalid"

    config_result = subprocess.run(
        [sys.executable, "-m", "lexground", "config-check"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert config_result.returncode == 2
    assert config_result.stdout == ""
    assert config_result.stderr.startswith("invalid configuration: ")
    assert "Traceback" not in config_result.stderr

    ingest_result = subprocess.run(
        [sys.executable, "-m", "lexground", "ingest", str(pdf_path)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ingest_result.returncode == 2
    assert ingest_result.stdout == ""
    assert ingest_result.stderr.count("\n") == 1
    assert json.loads(ingest_result.stderr) == {
        "error": {
            "code": "invalid_configuration",
            "message": "Invalid LexGround configuration.",
        }
    }
    assert not data_dir.exists()


def test_cli_ingest_invalid_configuration_is_structured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = _set_data_dir(monkeypatch, tmp_path)
    pdf_path = write_pdf(tmp_path / "contract.pdf", [["Valid PDF"]])
    monkeypatch.setenv("LEXGROUND_MAX_PDF_PAGES", "0")
    assert main(["ingest", str(pdf_path)]) == 2
    captured = capsys.readouterr()
    payload = _error_response(captured.out, captured.err)
    assert payload["error"] == {
        "code": "invalid_configuration",
        "message": "Invalid LexGround configuration.",
    }
    assert "Input should be" not in captured.err
    assert not data_dir.exists()


def test_cli_ingest_module_entrypoint_subprocess(tmp_path: Path) -> None:
    pdf_path = write_pdf(tmp_path / "entrypoint.pdf", [["Entrypoint page"]])
    data_dir = tmp_path / "data"
    env = os.environ.copy()
    env["LEXGROUND_DATA_DIR"] = str(data_dir)
    result = subprocess.run(
        [sys.executable, "-m", "lexground", "ingest", str(pdf_path)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["page_count"] == 1
    assert payload["pages"][0]["text"] == "Entrypoint page"
    sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    assert (data_dir / "documents" / f"{sha}.pdf").is_file()
