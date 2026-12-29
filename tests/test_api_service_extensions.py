"""Offline service extension tests for R6A byte ingress and document listing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lexground.config import Settings
from lexground.models import ErrorCode, IngestError
from lexground.service import LexGroundService
from tests.pdf_test_utils import make_pdf_bytes
from tests.retrieval_test_utils import fixed_clock

pytestmark = pytest.mark.integration


def _service(tmp_path: Path, **overrides: Any) -> LexGroundService:
    settings = Settings(
        environment="test",
        data_dir=tmp_path / "data",
        pdf_sandbox_mode="process-only",
        **overrides,
    )
    return LexGroundService(settings, clock=fixed_clock())


def test_ingest_bytes_matches_file_ingestion_and_sanitizes_filename(tmp_path: Path) -> None:
    service = _service(tmp_path)
    data = make_pdf_bytes([["Synthetic upload page one."]])
    uploaded = service.ingest_bytes(data, original_filename="../../evil/Contract.PDF")
    source = tmp_path / "Contract.PDF"
    source.write_bytes(data)
    from_file = service.ingest_file(source)
    assert uploaded.doc_id == from_file.doc_id
    assert uploaded.pages == from_file.pages
    assert uploaded.metadata.original_filename == "Contract.PDF"
    assert uploaded.metadata.file_size_bytes == len(data)
    assert not (tmp_path / "evil").exists()
    stored = list((tmp_path / "data" / "documents").iterdir())
    assert [path.name for path in stored] == [f"{uploaded.sha256}.pdf"]


def test_ingest_bytes_windows_separator_filename_is_metadata_only(tmp_path: Path) -> None:
    service = _service(tmp_path)
    data = make_pdf_bytes([["Windows style traversal label."]])
    document = service.ingest_bytes(data, original_filename="..\\..\\nested\\Deal.pdf")
    assert "/" not in document.metadata.original_filename
    assert "\\" not in document.metadata.original_filename
    assert document.metadata.original_filename.endswith("Deal.pdf")


@pytest.mark.parametrize(
    ("filename", "data", "code", "max_bytes"),
    [
        ("contract.txt", b"%PDF-1.7 synthetic", ErrorCode.UNSUPPORTED_TYPE, 1024),
        ("contract.pdf", b"", ErrorCode.ZERO_BYTE, 1024),
        ("contract.pdf", b"NOT A PDF DOCUMENT", ErrorCode.UNSUPPORTED_TYPE, 1024),
        ("contract.pdf", b"%PDF-1.7" + b"x" * 64, ErrorCode.OVERSIZED_FILE, 32),
    ],
)
def test_ingest_bytes_validation_failures_are_content_free(
    tmp_path: Path,
    filename: str,
    data: bytes,
    code: ErrorCode,
    max_bytes: int,
) -> None:
    service = _service(tmp_path, max_pdf_bytes=max_bytes)
    with pytest.raises(IngestError) as failed:
        service.ingest_bytes(data, original_filename=filename)
    assert failed.value.code is code
    assert str(tmp_path) not in failed.value.message


def test_list_documents_is_ordered_content_free_and_complete(tmp_path: Path) -> None:
    service = _service(tmp_path)
    first = service.ingest_bytes(
        make_pdf_bytes([["First synthetic page."]]),
        original_filename="first.pdf",
    )
    second = service.ingest_bytes(
        make_pdf_bytes([["Second synthetic page one."], ["Second synthetic page two."]]),
        original_filename="second.pdf",
    )
    summaries = service.list_documents()
    assert [summary.doc_id for summary in summaries] == sorted(
        [first.doc_id, second.doc_id],
        key=lambda doc_id: (
            next(doc for doc in (first, second) if doc.doc_id == doc_id).ingested_at,
            doc_id,
        ),
    )
    by_id = {summary.doc_id: summary for summary in summaries}
    assert by_id[first.doc_id].metadata.original_filename == "first.pdf"
    assert by_id[second.doc_id].page_count == 2
    for summary in summaries:
        payload = summary.model_dump(mode="json")
        assert "pages" not in payload
        assert "text" not in payload
        assert "This" not in str(payload)
