"""PDF input validation, deterministic normalization and pypdfium2 extraction."""

from __future__ import annotations

import hashlib
import importlib.metadata
import re
import stat
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pypdfium2 as pdfium  # type: ignore[import-untyped]
import pypdfium2.raw as pdfium_raw  # type: ignore[import-untyped]
from pypdfium2 import PdfiumError

from lexground.models import (
    DocumentMetadata,
    ErrorCode,
    IngestedDocument,
    IngestError,
    Page,
    ParserInfo,
)

_WHITESPACE_EXCEPT_NEWLINE = re.compile(r"[^\S\n]+")


@dataclass(frozen=True)
class ParsedPdf:
    """Normalized text and metadata extracted from a validated PDF byte stream."""

    page_texts: tuple[str, ...]
    metadata: dict[str, str]
    parser: ParserInfo

    @property
    def page_count(self) -> int:
        return len(self.page_texts)


def sha256_hex(data: bytes) -> str:
    """Return the lowercase hex SHA-256 digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def normalize_text(raw: str) -> str:
    """Normalize extracted text deterministically.

    Rules: CRLF/CR line endings become LF; Unicode NFC is applied; Unicode
    control characters (``Cc``) other than LF become spaces; runs of any other
    whitespace (including tabs, NBSP and U+2028/U+2029) collapse to one space;
    each line is stripped of leading/trailing horizontal whitespace; leading
    and trailing blank lines are removed. Only LF line breaks inside text are
    preserved. Empty or whitespace-only input normalizes to ``""``.
    """
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    control_cleaned = "".join(
        ch if ch == "\n" or unicodedata.category(ch) != "Cc" else " " for ch in text
    )
    lines = [
        _WHITESPACE_EXCEPT_NEWLINE.sub(" ", line).strip() for line in control_cleaned.split("\n")
    ]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def normalize_metadata_value(value: str | None) -> str | None:
    """Clean PDF metadata into a compact optional string."""
    if value is None:
        return None
    cleaned = " ".join(value.split())
    return cleaned or None


def sanitize_original_filename(source: str | Path) -> str:
    """Return a safe metadata-only basename; never used as a storage path."""
    raw_name = Path(source).name
    normalized = unicodedata.normalize("NFC", raw_name)
    cleaned_chars: list[str] = []
    for ch in normalized:
        if ch in {"/", "\\"} or not ch.isprintable():
            cleaned_chars.append("_")
        else:
            cleaned_chars.append(ch)
    cleaned = "".join(cleaned_chars).strip()
    if cleaned in {"", ".", ".."}:
        return "document.pdf"
    return cleaned[:255]


def validate_pdf_filename(filename: str | Path) -> None:
    """Require a ``.pdf`` filename (case insensitive); never used as a path."""
    if Path(filename).suffix.lower() != ".pdf":
        raise IngestError(ErrorCode.UNSUPPORTED_TYPE, "Input must have a .pdf extension.")


def validate_pdf_bytes(data: bytes, *, max_bytes: int) -> bytes:
    """Validate in-memory PDF bytes with the same bounds as file ingestion.

    Validation order: non-empty content, configured size cap, then ``%PDF-``
    magic signature. Error messages contain no document content or paths.
    """
    if not data:
        raise IngestError(ErrorCode.ZERO_BYTE, "Input PDF is empty.")
    if len(data) > max_bytes:
        raise IngestError(
            ErrorCode.OVERSIZED_FILE,
            f"Input PDF exceeds the configured size limit of {max_bytes} bytes.",
        )
    if not data.startswith(b"%PDF-"):
        raise IngestError(
            ErrorCode.UNSUPPORTED_TYPE,
            "Input is not a PDF: missing %PDF- signature.",
        )
    return data


def read_pdf_bytes(source: str | Path, *, max_bytes: int) -> bytes:
    """Validate local file properties and return PDF bytes.

    Validation order: existing regular file, ``.pdf`` extension (case
    insensitive), non-empty content, configured size cap, then ``%PDF-`` magic
    signature. Error messages contain no absolute paths or document content.
    """
    path = Path(source)
    try:
        file_info = path.stat()
    except (OSError, ValueError) as exc:
        raise IngestError(ErrorCode.FILE_NOT_FOUND, "Input file was not found.") from exc
    if not stat.S_ISREG(file_info.st_mode):
        raise IngestError(ErrorCode.UNSUPPORTED_TYPE, "Input must be a regular PDF file.")
    validate_pdf_filename(path)
    if file_info.st_size == 0:
        raise IngestError(ErrorCode.ZERO_BYTE, "Input PDF is empty.")
    if file_info.st_size > max_bytes:
        raise IngestError(
            ErrorCode.OVERSIZED_FILE,
            f"Input PDF exceeds the configured size limit of {max_bytes} bytes.",
        )
    try:
        with path.open("rb") as handle:
            data = handle.read(max_bytes + 1)
    except OSError as exc:
        raise IngestError(ErrorCode.FILE_NOT_FOUND, "Input file could not be read.") from exc
    return validate_pdf_bytes(data, max_bytes=max_bytes)


def parser_info() -> ParserInfo:
    """Return the installed primary parser and PDFium versions."""
    try:
        parser_version = importlib.metadata.version("pypdfium2")
    except importlib.metadata.PackageNotFoundError:  # pragma: no cover - installed dependency
        parser_version = str(pdfium.PYPDFIUM_INFO.version)
    pdfium_version = str(pdfium.PDFIUM_INFO.version)
    return ParserInfo(name="pypdfium2", version=parser_version, pdfium_version=pdfium_version)


def parse_pdf_bytes(data: bytes, *, max_pages: int) -> ParsedPdf:
    """Extract normalized page texts and metadata from PDF bytes.

    PDFium is used for page-level text extraction only: no rendering, form
    initialisation, JavaScript, XFA, launch actions or attachments are
    accessed. Encrypted documents and parser failures map to structured
    errors; partially empty pages are retained and only an all-empty document
    fails with ``no_extractable_text``.
    """
    pdf: pdfium.PdfDocument | None = None
    try:
        try:
            pdf = pdfium.PdfDocument(data)
        except PdfiumError as exc:
            error_code = getattr(exc, "err_code", None)
            if error_code in {pdfium_raw.FPDF_ERR_PASSWORD, pdfium_raw.FPDF_ERR_SECURITY}:
                raise IngestError(
                    ErrorCode.UNSUPPORTED_ENCRYPTED,
                    "Encrypted PDFs are not supported.",
                ) from exc
            raise IngestError(ErrorCode.MALFORMED_PDF, "PDF could not be parsed.") from exc
        try:
            security_revision = int(pdfium_raw.FPDF_GetSecurityHandlerRevision(pdf))
        except Exception as exc:  # pragma: no cover - defensive against PDFium binding errors
            raise IngestError(ErrorCode.MALFORMED_PDF, "PDF could not be parsed.") from exc
        if security_revision >= 0:
            raise IngestError(
                ErrorCode.UNSUPPORTED_ENCRYPTED,
                "Encrypted PDFs are not supported.",
            )
        try:
            page_count = len(pdf)
        except PdfiumError as exc:
            raise IngestError(ErrorCode.MALFORMED_PDF, "PDF could not be parsed.") from exc
        if page_count < 1:
            raise IngestError(ErrorCode.MALFORMED_PDF, "PDF contains no pages.")
        if page_count > max_pages:
            raise IngestError(
                ErrorCode.TOO_MANY_PAGES,
                f"PDF has {page_count} pages; configured limit is {max_pages}.",
            )
        try:
            raw_metadata = pdf.get_metadata_dict()
        except PdfiumError as exc:
            raise IngestError(ErrorCode.MALFORMED_PDF, "PDF metadata could not be read.") from exc

        page_texts: list[str] = []
        for index in range(page_count):
            raw_text = _extract_page_text(pdf, index)
            page_texts.append(normalize_text(raw_text))
        if not any(page_texts):
            raise IngestError(
                ErrorCode.NO_EXTRACTABLE_TEXT,
                "PDF contains no extractable text (image-only or blank PDFs are unsupported).",
            )
        metadata = {
            str(key): value
            for key, value in raw_metadata.items()
            if normalize_metadata_value(value) is not None
        }
        return ParsedPdf(
            page_texts=tuple(page_texts),
            metadata=metadata,
            parser=parser_info(),
        )
    finally:
        if pdf is not None:
            pdf.close()


def _extract_page_text(pdf: pdfium.PdfDocument, index: int) -> str:
    try:
        page = pdf.get_page(index)
    except PdfiumError as exc:
        raise IngestError(ErrorCode.MALFORMED_PDF, "PDF page could not be parsed.") from exc
    try:
        try:
            text_page = page.get_textpage()
        except PdfiumError as exc:
            raise IngestError(ErrorCode.MALFORMED_PDF, "PDF page text could not be read.") from exc
        try:
            try:
                text: str = text_page.get_text_bounded(errors="replace")
                return text
            except PdfiumError as exc:
                raise IngestError(
                    ErrorCode.MALFORMED_PDF, "PDF page text could not be extracted."
                ) from exc
        finally:
            text_page.close()
    finally:
        page.close()


def build_ingested_document(
    data: bytes,
    parsed: ParsedPdf,
    *,
    original_filename: str,
    ingested_at: datetime | None = None,
) -> IngestedDocument:
    """Assemble a validated document with document-text page offsets."""
    digest = sha256_hex(data)
    pages: list[Page] = []
    offset = 0
    for page_no, page_text in enumerate(parsed.page_texts, start=1):
        start = offset
        end = start + len(page_text)
        pages.append(Page(page_no=page_no, text=page_text, char_start=start, char_end=end))
        offset = end + 1
    metadata = DocumentMetadata(
        title=normalize_metadata_value(parsed.metadata.get("Title")),
        author=normalize_metadata_value(parsed.metadata.get("Author")),
        subject=normalize_metadata_value(parsed.metadata.get("Subject")),
        keywords=normalize_metadata_value(parsed.metadata.get("Keywords")),
        creator=normalize_metadata_value(parsed.metadata.get("Creator")),
        producer=normalize_metadata_value(parsed.metadata.get("Producer")),
        creation_date=normalize_metadata_value(parsed.metadata.get("CreationDate")),
        modification_date=normalize_metadata_value(parsed.metadata.get("ModDate")),
        original_filename=original_filename,
        file_size_bytes=len(data),
    )
    return IngestedDocument(
        doc_id=f"doc_{digest}",
        sha256=digest,
        page_count=len(pages),
        parser=parsed.parser,
        metadata=metadata,
        pages=pages,
        text="\n".join(parsed.page_texts),
        ingested_at=ingested_at or datetime.now(UTC),
    )
