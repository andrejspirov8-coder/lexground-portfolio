"""Offline test helpers for building deterministic PDF fixtures."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.actions import JavaScript
from tools.pdf_writer import build_pdf


def make_pdf_bytes(
    pages: list[list[str]],
    *,
    title: str = "Synthetic Test Agreement",
    author: str = "LexGround tests",
    subject: str = "Synthetic offline fixture",
    keywords: str = "synthetic, test",
) -> bytes:
    """Return deterministic PDF bytes for the supplied text pages."""
    return build_pdf(
        pages=pages,
        title=title,
        author=author,
        subject=subject,
        keywords=keywords,
    )


def write_pdf(path: Path, pages: list[list[str]], **kwargs: str) -> Path:
    """Write a synthetic PDF fixture and return its path."""
    path.write_bytes(make_pdf_bytes(pages, **kwargs))
    return path


def make_encrypted_pdf_bytes(*, user_password: str = "secret") -> bytes:
    """Return a password-protected PDF using pypdf (test-only)."""
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt(user_password=user_password, owner_password="owner-password")
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def make_pdf_with_active_content(base_pdf: bytes) -> bytes:
    """Add JavaScript and an attachment to a valid PDF (test-only)."""
    reader = PdfReader(BytesIO(base_pdf))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_open_action(JavaScript("app.alert('synthetic javascript should never run');"))
    writer.add_attachment("synthetic-note.txt", b"attachment payload")
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
