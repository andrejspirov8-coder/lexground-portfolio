"""Acceptance checks for bounded PDF parsing through the ingestion facade."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from lexground import pdf_subprocess
from lexground.config import Settings
from lexground.models import IngestError
from lexground.pdf import parse_pdf_bytes
from lexground.service import LexGroundService
from tests.pdf_test_utils import write_pdf

pytestmark = pytest.mark.integration


def test_worker_preserves_pdfium_output_and_document_identity(tmp_path: Path) -> None:
    pdf = write_pdf(tmp_path / "synthetic.pdf", [["This agreement is a synthetic fixture."], [""]])
    baseline = parse_pdf_bytes(pdf.read_bytes(), max_pages=300)
    service = LexGroundService(Settings(data_dir=tmp_path / "store"))
    document = service.ingest_file(pdf)
    assert tuple(page.text for page in document.pages) == baseline.page_texts
    assert document.parser == baseline.parser
    assert service.ingest_file(pdf).doc_id == document.doc_id
    assert service.get_document(document.doc_id) == document


@pytest.mark.parametrize(
    ("worker", "expected", "timeout"),
    [
        ("import time; time.sleep(120)", "parse_timeout", 0.5),
        ("import os,time; os.close(1); time.sleep(120)", "parse_timeout", 0.5),
        ("import sys; sys.exit(7)", "parse_worker_failed", 5.0),
        ("import sys; sys.stdout.buffer.write(b'x' * (8 * 1024**2 + 1))", "pdf_output_limit", 5.0),
        ("print('{malformed')", "parse_worker_failed", 5.0),
        (
            'print(\'{\\"status\\":\\"error\\",\\"code\\":\\"not_a_parser_error\\"}\')',
            "parse_worker_failed",
            5.0,
        ),
    ],
)
def test_failed_worker_leaves_no_document_and_valid_retry_works(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    worker: str,
    expected: str,
    timeout: float,
) -> None:
    pdf = write_pdf(tmp_path / "synthetic.pdf", [["This agreement is a synthetic fixture."]])
    store = tmp_path / "store"
    service = LexGroundService(Settings(data_dir=store, pdf_parse_timeout_seconds=timeout))
    seen: list[int] = []
    original = pdf_subprocess._collect

    def capture(process: subprocess.Popen[bytes], deadline: float) -> bytes:
        seen.append(process.pid)
        return original(process, deadline)

    with monkeypatch.context() as scoped:
        scoped.setattr(
            pdf_subprocess, "_worker_command", lambda _: [sys.executable, "-I", "-c", worker]
        )
        scoped.setattr(pdf_subprocess, "_collect", capture)
        started = time.monotonic()
        with pytest.raises(IngestError) as error:
            service.ingest_file(pdf)
        assert error.value.code.value == expected
        if expected == "parse_timeout":
            assert time.monotonic() - started < 5
    assert seen
    with pytest.raises(ChildProcessError):
        os.waitpid(seen[0], os.WNOHANG)
    assert not list(store.rglob("*.pdf"))
    assert not list(store.rglob("*.sqlite3"))
    assert LexGroundService(Settings(data_dir=store)).ingest_file(pdf).page_count == 1


def test_real_worker_preserves_malformed_pdf_error(tmp_path: Path) -> None:
    pdf = tmp_path / "malformed.pdf"
    pdf.write_bytes(b"%PDF-1.4\ntruncated")
    with pytest.raises(IngestError) as error:
        LexGroundService(Settings(data_dir=tmp_path / "store")).ingest_file(pdf)
    assert error.value.code.value == "malformed_pdf"


def test_worker_environment_does_not_inherit_application_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf = write_pdf(tmp_path / "synthetic.pdf", [["This agreement is a synthetic fixture."]])
    monkeypatch.setenv("LEXGROUND_WORKER_TEST_SENTINEL", "synthetic")
    program = (
        "import os; assert 'LEXGROUND_WORKER_TEST_SENTINEL' not in os.environ; "
        "from lexground.pdf_worker import main; raise SystemExit(main())"
    )
    monkeypatch.setattr(
        pdf_subprocess,
        "_worker_command",
        lambda max_pages: [sys.executable, "-I", "-c", program, str(max_pages)],
    )
    assert LexGroundService(Settings(data_dir=tmp_path / "store")).ingest_file(pdf).page_count == 1
