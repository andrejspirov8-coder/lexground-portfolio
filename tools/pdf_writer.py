"""Deterministic minimal PDF writer for synthetic LexGround fixtures.

This is intentionally not a general PDF library. It renders single-column,
ASCII text lines with the standard Type1 Helvetica font, fixed page geometry and
caller-supplied metadata, producing byte-identical output for identical input.
No external fonts, timestamps or random values are used, so generated fixtures
do not depend on library versions or the wall clock.

Only development/test tooling imports this module; runtime extraction uses
``pypdfium2`` exclusively.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence

PAGE_WIDTH = 612
PAGE_HEIGHT = 792
FONT_SIZE = 11
LEADING = 15
MARGIN_LEFT = 72
MARGIN_TOP = 72
FONT_NAME = "Helvetica"
DEFAULT_DATE = "D:20260101000000Z"


def _escape_literal(value: str) -> bytes:
    """Escape an ASCII PDF literal string."""
    try:
        value.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("PDF content and metadata must be ASCII") from exc
    escaped = (
        value.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .replace("\r", "\\r")
        .replace("\n", "\\n")
    )
    return f"({escaped})".encode("ascii")


def _metadata_string(value: str) -> bytes:
    """Encode a metadata string as ASCII literal or UTF-16BE hex string."""
    try:
        value.encode("ascii")
    except UnicodeEncodeError:
        encoded = b"\xfe\xff" + value.encode("utf-16-be")
        return b"<" + encoded.hex().upper().encode("ascii") + b">"
    return _escape_literal(value)


def _content_stream(lines: Sequence[str]) -> bytes:
    if not lines:
        raise ValueError("Each PDF page must contain at least one text line")
    for line in lines:
        if "\n" in line or "\r" in line:
            raise ValueError("PDF text lines must not contain line breaks")
        try:
            line.encode("ascii")
        except UnicodeEncodeError as exc:
            raise ValueError("PDF text lines must be ASCII") from exc
    y_start = PAGE_HEIGHT - MARGIN_TOP
    operators = [
        b"BT",
        f"/F1 {FONT_SIZE} Tf".encode("ascii"),
        f"{LEADING} TL".encode("ascii"),
        f"{MARGIN_LEFT} {y_start} Td".encode("ascii"),
    ]
    for index, line in enumerate(lines):
        if index:
            operators.append(b"T*")
        operators.append(_escape_literal(line) + b" Tj")
    operators.append(b"ET")
    return b"\n".join(operators) + b"\n"


def build_pdf(
    *,
    pages: Sequence[Sequence[str]],
    title: str,
    author: str,
    subject: str,
    keywords: str,
    creator: str = "LexGround synthetic fixture writer",
    producer: str = "LexGround deterministic PDF writer",
    creation_date: str = DEFAULT_DATE,
    modification_date: str = DEFAULT_DATE,
) -> bytes:
    """Return deterministic PDF bytes for the supplied page text lines."""
    if not pages:
        raise ValueError("A PDF must contain at least one page")
    metadata: Mapping[str, str] = {
        "Title": title,
        "Author": author,
        "Subject": subject,
        "Keywords": keywords,
        "Creator": creator,
        "Producer": producer,
        "CreationDate": creation_date,
        "ModDate": modification_date,
    }

    page_streams = [_content_stream(lines) for lines in pages]
    page_count = len(page_streams)
    font_obj = 3 + 2 * page_count
    info_obj = font_obj + 1
    total_objects = info_obj

    digest_source = b"".join(page_streams) + b"".join(
        f"{key}={value}\n".encode() for key, value in metadata.items()
    )
    doc_id = hashlib.sha256(digest_source).hexdigest()[:32].upper().encode("ascii")

    objects: dict[int, bytes] = {}
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{3 + 2 * index} 0 R" for index in range(page_count))
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>".encode("ascii")
    for index, stream in enumerate(page_streams):
        page_obj = 3 + 2 * index
        content_obj = page_obj + 1
        objects[page_obj] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 {font_obj} 0 R >> >> "
            f"/Contents {content_obj} 0 R >>"
        ).encode("ascii")
        objects[content_obj] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream"
        )
    objects[font_obj] = (
        f"<< /Type /Font /Subtype /Type1 /BaseFont /{FONT_NAME} /Encoding /WinAnsiEncoding >>"
    ).encode("ascii")
    info_entries = [
        f"/{key} ".encode("ascii") + _metadata_string(value) for key, value in metadata.items()
    ]
    objects[info_obj] = b"<< " + b" ".join(info_entries) + b" >>"

    chunks: list[bytes] = [b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
    offsets: list[int] = []
    current_length = len(chunks[0])
    for obj_number in range(1, total_objects + 1):
        offsets.append(current_length)
        body = f"{obj_number} 0 obj\n".encode("ascii") + objects[obj_number] + b"\nendobj\n"
        chunks.append(body)
        current_length += len(body)

    xref_offset = current_length
    xref_lines = [f"xref\n0 {total_objects + 1}\n".encode("ascii"), b"0000000000 65535 f \n"]
    for offset in offsets:
        xref_lines.append(f"{offset:010d} 00000 n \n".encode("ascii"))
    xref = b"".join(xref_lines)
    chunks.append(xref)
    trailer = (
        f"trailer\n<< /Size {total_objects + 1} /Root 1 0 R /Info {info_obj} 0 R "
        f"/ID [<{doc_id.decode('ascii')}><{doc_id.decode('ascii')}>] >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")
    chunks.append(trailer)
    return b"".join(chunks)
