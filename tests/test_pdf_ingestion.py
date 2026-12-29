"""Unit tests for PDF validation, normalization, extraction and provenance."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from pydantic import ValidationError
from pypdf import PdfWriter

from lexground.models import ErrorCode, IngestedDocument, IngestError
from lexground.pdf import (
    build_ingested_document,
    normalize_metadata_value,
    normalize_text,
    parse_pdf_bytes,
    read_pdf_bytes,
    sanitize_original_filename,
    sha256_hex,
)
from tests.pdf_test_utils import (
    make_encrypted_pdf_bytes,
    make_pdf_bytes,
    make_pdf_with_active_content,
    write_pdf,
)


def _error_code(exc_info: pytest.ExceptionInfo[IngestError]) -> ErrorCode:
    assert isinstance(exc_info.value, IngestError)
    return exc_info.value.code


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("   \t\n\r\n  ", ""),
        ("Hello   world", "Hello world"),
        ("  line one  \r\n  line two\t\r  ", "line one\nline two"),
        ("\n\nFirst\n\nSecond\n\n", "First\n\nSecond"),
        ("A\x00B\x07C\x7fD\x85E", "A B C D E"),
        ("Cafe\u0301", "Caf\u00e9"),
        ("tab\tseparated\tvalues", "tab separated values"),
        ("non\u00a0breaking   space", "non breaking space"),
        ("line\u2028separator\u2029break", "line separator break"),
    ],
)
def test_normalize_text_rules(raw: str, expected: str) -> None:
    assert normalize_text(raw) == expected
    assert normalize_text(normalize_text(raw)) == expected


def test_normalize_metadata_value() -> None:
    assert normalize_metadata_value(None) is None
    assert normalize_metadata_value("  ") is None
    assert normalize_metadata_value("  Title \n with\tspaces ") == "Title with spaces"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("/tmp/normal.pdf", "normal.pdf"),
        ("/tmp/dir\\weird.pdf", "dir_weird.pdf"),
        ("simple.pdf", "simple.pdf"),
        ("/tmp/..", "document.pdf"),
    ],
)
def test_sanitize_original_filename(source: str, expected: str) -> None:
    cleaned = sanitize_original_filename(source)
    assert cleaned == expected
    assert "/" not in cleaned
    assert "\\" not in cleaned


def test_read_pdf_bytes_validation_errors(tmp_path: Path) -> None:
    missing = tmp_path / "missing.pdf"
    with pytest.raises(IngestError) as exc_info:
        read_pdf_bytes(missing, max_bytes=1024)
    assert _error_code(exc_info) is ErrorCode.FILE_NOT_FOUND
    assert str(tmp_path) not in exc_info.value.message

    directory = tmp_path / "directory.pdf"
    directory.mkdir()
    with pytest.raises(IngestError) as exc_info:
        read_pdf_bytes(directory, max_bytes=1024)
    assert _error_code(exc_info) is ErrorCode.UNSUPPORTED_TYPE

    wrong_ext = tmp_path / "contract.txt"
    wrong_ext.write_bytes(make_pdf_bytes([["Valid PDF bytes"]]))
    with pytest.raises(IngestError) as exc_info:
        read_pdf_bytes(wrong_ext, max_bytes=1024)
    assert _error_code(exc_info) is ErrorCode.UNSUPPORTED_TYPE

    zero = tmp_path / "zero.pdf"
    zero.write_bytes(b"")
    with pytest.raises(IngestError) as exc_info:
        read_pdf_bytes(zero, max_bytes=1024)
    assert _error_code(exc_info) is ErrorCode.ZERO_BYTE

    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_bytes(b"THIS IS DOCUMENT TEXT NOT A PDF")
    with pytest.raises(IngestError) as exc_info:
        read_pdf_bytes(fake_pdf, max_bytes=1024)
    assert _error_code(exc_info) is ErrorCode.UNSUPPORTED_TYPE
    assert "DOCUMENT TEXT" not in exc_info.value.message

    valid = write_pdf(tmp_path / "UPPER.PDF", [["Case insensitive extension"]])
    assert read_pdf_bytes(valid, max_bytes=10000).startswith(b"%PDF-")

    data = make_pdf_bytes([["Some content"]])
    oversized = tmp_path / "oversized.pdf"
    oversized.write_bytes(data)
    with pytest.raises(IngestError) as exc_info:
        read_pdf_bytes(oversized, max_bytes=len(data) - 1)
    assert _error_code(exc_info) is ErrorCode.OVERSIZED_FILE


def test_parse_pdf_bytes_extracts_metadata_pages_and_offsets() -> None:
    data = make_pdf_bytes(
        [["First page line one", "First page line two"], ["Second page"]],
        title="Synthetic NDA",
        author="Synthetic Author",
        subject="Synthetic Subject",
        keywords="synthetic, nda",
    )
    parsed = parse_pdf_bytes(data, max_pages=10)
    assert parsed.page_count == 2
    assert parsed.page_texts == (
        "First page line one\nFirst page line two",
        "Second page",
    )
    assert parsed.metadata["Title"] == "Synthetic NDA"
    assert parsed.parser.name == "pypdfium2"
    assert parsed.parser.version
    assert parsed.parser.pdfium_version

    document = build_ingested_document(
        data,
        parsed,
        original_filename="nda.pdf",
    )
    assert document.sha256 == sha256_hex(data)
    assert document.doc_id == f"doc_{document.sha256}"
    assert document.page_count == 2
    assert [page.page_no for page in document.pages] == [1, 2]
    assert document.text == "First page line one\nFirst page line two\nSecond page"
    for page in document.pages:
        assert document.text[page.char_start : page.char_end] == page.text
    assert document.metadata.title == "Synthetic NDA"
    assert document.metadata.author == "Synthetic Author"
    assert document.metadata.original_filename == "nda.pdf"
    assert document.metadata.file_size_bytes == len(data)
    assert document.ingested_at.tzinfo is not None
    restored = document.model_validate_json(document.model_dump_json())
    assert restored == document


def test_partially_empty_pages_are_retained_with_offsets() -> None:
    data = make_pdf_bytes([["Page one text"], ["   "], ["Page three text"]])
    parsed = parse_pdf_bytes(data, max_pages=10)
    assert parsed.page_texts == ("Page one text", "", "Page three text")
    document = build_ingested_document(
        data,
        parsed,
        original_filename="mixed.pdf",
    )
    assert document.page_count == 3
    assert [page.text for page in document.pages] == ["Page one text", "", "Page three text"]
    assert document.pages[1].char_start == document.pages[1].char_end
    assert document.text[document.pages[1].char_start : document.pages[1].char_end] == ""
    for page in document.pages:
        assert document.text[page.char_start : page.char_end] == page.text


def test_all_empty_or_image_only_pdf_rejected() -> None:
    with pytest.raises(IngestError) as exc_info:
        parse_pdf_bytes(make_pdf_bytes([["   "], ["\t"]]), max_pages=10)
    assert _error_code(exc_info) is ErrorCode.NO_EXTRACTABLE_TEXT

    # A one-page PDF with no text operators simulates an image-only page.
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = BytesIO()
    writer.write(buffer)
    with pytest.raises(IngestError) as exc_info:
        parse_pdf_bytes(buffer.getvalue(), max_pages=10)
    assert _error_code(exc_info) is ErrorCode.NO_EXTRACTABLE_TEXT


def test_document_model_rejects_out_of_bounds_page_offsets() -> None:
    data = make_pdf_bytes([["Page one"], ["Page two"]])
    document = build_ingested_document(
        data,
        parse_pdf_bytes(data, max_pages=10),
        original_filename="bounds.pdf",
    )
    for start, end in ((999, 999), (0, 999), (4, 2)):
        payload = document.model_dump()
        payload["pages"][0]["text"] = "" if start == end else "x"
        payload["pages"][0]["char_start"] = start
        payload["pages"][0]["char_end"] = end
        with pytest.raises(ValidationError):
            IngestedDocument.model_validate(payload)


def test_encrypted_pdf_rejected() -> None:
    for password in ("secret", ""):
        with pytest.raises(IngestError) as exc_info:
            parse_pdf_bytes(make_encrypted_pdf_bytes(user_password=password), max_pages=10)
        assert _error_code(exc_info) is ErrorCode.UNSUPPORTED_ENCRYPTED


def test_malformed_pdf_rejected() -> None:
    with pytest.raises(IngestError) as exc_info:
        parse_pdf_bytes(b"%PDF-1.4\nnot actually a complete pdf\n", max_pages=10)
    assert _error_code(exc_info) is ErrorCode.MALFORMED_PDF


def test_too_many_pages_rejected() -> None:
    data = make_pdf_bytes([["Page one"], ["Page two"], ["Page three"]])
    assert parse_pdf_bytes(data, max_pages=3).page_count == 3
    with pytest.raises(IngestError) as exc_info:
        parse_pdf_bytes(data, max_pages=2)
    assert _error_code(exc_info) is ErrorCode.TOO_MANY_PAGES


def test_parser_ignores_javascript_actions_and_attachments() -> None:
    base = make_pdf_bytes([["Safe extracted text only"]])
    active = make_pdf_with_active_content(base)
    parsed = parse_pdf_bytes(active, max_pages=10)
    assert parsed.page_texts == ("Safe extracted text only",)
    assert "app.alert" not in parsed.page_texts[0]
    assert "attachment payload" not in parsed.page_texts[0]
