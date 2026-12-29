"""Tests for transactional SQLite persistence and generated-file storage."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from lexground.config import Settings
from lexground.models import ErrorCode, IngestedDocument, IngestError
from lexground.pdf import sha256_hex
from lexground.service import LexGroundService
from lexground.storage import (
    DB_FILENAME,
    SCHEMA_VERSION,
    SQLiteStore,
    contained_storage_path,
)
from tests.pdf_test_utils import make_pdf_bytes, write_pdf


def _settings(data_dir: Path) -> Settings:
    return Settings(environment="test", data_dir=data_dir)


def _error_code(exc_info: pytest.ExceptionInfo[IngestError]) -> ErrorCode:
    return exc_info.value.code


def test_contained_storage_path_accepts_generated_name_and_rejects_escape(
    tmp_path: Path,
) -> None:
    root = tmp_path / "documents"
    root.mkdir()
    good = contained_storage_path(root, f"{'a' * 64}.pdf")
    assert good == root.resolve() / f"{'a' * 64}.pdf"
    assert good.parent == root.resolve()

    for bad in (
        "",
        ".",
        "..",
        "../escape.pdf",
        "..\\escape.pdf",
        "nested/file.pdf",
        "nested\\file.pdf",
        "bad\x00name.pdf",
    ):
        with pytest.raises(IngestError) as exc_info:
            contained_storage_path(root, bad)
        assert _error_code(exc_info) is ErrorCode.PATH_ESCAPE
        assert exc_info.value.message == "Generated storage path escaped the storage directory."
        assert str(tmp_path) not in exc_info.value.message

    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"outside")
    link = root / "evil.pdf"
    link.symlink_to(outside)
    with pytest.raises(IngestError) as exc_info:
        contained_storage_path(root, "evil.pdf")
    assert _error_code(exc_info) is ErrorCode.PATH_ESCAPE


def test_store_persists_provenance_schema_permissions_and_relations(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    settings = _settings(data_dir)
    service = LexGroundService(settings)
    pdf_path = write_pdf(
        tmp_path / "contract.pdf",
        [["Provenance page one"], ["Provenance page two"]],
        title="Provenance Agreement",
    )

    document = service.ingest_file(pdf_path)
    assert document.sha256 == sha256_hex(pdf_path.read_bytes())
    assert document.doc_id == f"doc_{document.sha256}"
    stored_path = data_dir / "documents" / f"{document.sha256}.pdf"
    assert stored_path.is_file()
    assert stored_path.read_bytes() == pdf_path.read_bytes()
    assert (data_dir.stat().st_mode & 0o777) == 0o700
    assert ((data_dir / "documents").stat().st_mode & 0o777) == 0o700
    assert ((data_dir / DB_FILENAME).stat().st_mode & 0o777) == 0o600
    assert (stored_path.stat().st_mode & 0o777) == 0o600
    assert not list((data_dir / "documents").glob(".tmp-*"))

    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        connection.row_factory = sqlite3.Row
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert {"documents", "pages"} <= tables
        foreign_keys = connection.execute("PRAGMA foreign_key_list(pages)").fetchall()
        assert any(row["table"] == "documents" and row["from"] == "doc_id" for row in foreign_keys)
        doc_row = connection.execute(
            "SELECT * FROM documents WHERE doc_id = ?",
            (document.doc_id,),
        ).fetchone()
        assert doc_row is not None
        assert doc_row["sha256"] == document.sha256
        assert doc_row["stored_filename"] == f"{document.sha256}.pdf"
        assert doc_row["parser_name"] == "pypdfium2"
        assert doc_row["parser_version"] == document.parser.version
        assert doc_row["page_count"] == 2
        assert doc_row["original_filename"] == "contract.pdf"
        assert doc_row["title"] == "Provenance Agreement"
        page_rows = connection.execute(
            "SELECT * FROM pages WHERE doc_id = ? ORDER BY page_no",
            (document.doc_id,),
        ).fetchall()
        assert [row["text"] for row in page_rows] == [
            "Provenance page one",
            "Provenance page two",
        ]
        assert [row["char_start"] for row in page_rows] == [
            document.pages[0].char_start,
            document.pages[1].char_start,
        ]
        assert [row["char_end"] for row in page_rows] == [
            document.pages[0].char_end,
            document.pages[1].char_end,
        ]

        connection.execute("PRAGMA foreign_keys = ON")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO pages (doc_id, page_no, text, char_start, char_end)
                VALUES ('doc_missing', 1, 'orphan', 0, 6)
                """
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO documents (
                    doc_id, sha256, original_filename, stored_filename,
                    file_size_bytes, page_count, parser_name, parser_version,
                    pdfium_version, ingested_at
                ) VALUES (
                    'doc_bad', ?, 'bad.pdf', 'wrong.pdf', 1, 1,
                    'pypdfium2', '1.0', '1.0', '2026-01-01T00:00:00+00:00'
                )
                """,
                ("f" * 64,),
            )
    finally:
        connection.close()

    loaded = service.get_document(document.doc_id)
    assert loaded is not None
    assert loaded.model_dump(mode="json") == document.model_dump(mode="json")
    store = SQLiteStore(data_dir)
    assert store.get_document("doc_" + "0" * 64) is None
    assert store.get_by_sha256(document.sha256) == document
    assert store.get_by_sha256("0" * 64) is None


def test_idempotent_reingest_returns_identical_record_without_duplicates(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    service = LexGroundService(_settings(data_dir))
    pdf_path = write_pdf(tmp_path / "original.pdf", [["Idempotent text"]])
    copied_path = tmp_path / "renamed-copy.pdf"
    copied_path.write_bytes(pdf_path.read_bytes())

    first = service.ingest_file(pdf_path)
    stored_path = data_dir / "documents" / f"{first.sha256}.pdf"
    stored_mtime = stored_path.stat().st_mtime_ns
    second = service.ingest_file(pdf_path)
    third = service.ingest_file(copied_path)

    assert second.model_dump(mode="json") == first.model_dump(mode="json")
    assert third.model_dump(mode="json") == first.model_dump(mode="json")
    assert third.metadata.original_filename == "original.pdf"
    assert stored_path.stat().st_mtime_ns == stored_mtime
    assert stored_path.read_bytes() == pdf_path.read_bytes()

    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        assert connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 1
    finally:
        connection.close()


def test_fresh_stores_differ_only_in_timestamp(tmp_path: Path) -> None:
    pdf_path = write_pdf(tmp_path / "deterministic.pdf", [["Deterministic page"]])
    first_service = LexGroundService(_settings(tmp_path / "first-data"))
    second_service = LexGroundService(_settings(tmp_path / "second-data"))
    first = first_service.ingest_file(pdf_path)
    second = second_service.ingest_file(pdf_path)
    assert first.sha256 == second.sha256
    assert first.doc_id == second.doc_id
    assert first.pages == second.pages
    assert first.text == second.text
    assert first.metadata == second.metadata
    assert first.parser == second.parser
    assert first.model_dump(exclude={"ingested_at"}) == second.model_dump(exclude={"ingested_at"})


def test_existing_generated_file_is_never_overwritten(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    pdf_path = write_pdf(tmp_path / "contract.pdf", [["Original content"]])
    pdf_bytes = pdf_path.read_bytes()
    sha = sha256_hex(pdf_bytes)
    documents_dir = data_dir / "documents"
    documents_dir.mkdir(parents=True)
    target = documents_dir / f"{sha}.pdf"
    target.write_bytes(b"tampered existing bytes")

    service = LexGroundService(_settings(data_dir))
    with pytest.raises(IngestError) as exc_info:
        service.ingest_file(pdf_path)
    assert _error_code(exc_info) is ErrorCode.STORAGE_ERROR
    assert target.read_bytes() == b"tampered existing bytes"
    assert str(data_dir) not in exc_info.value.message
    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        assert connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 0
    finally:
        connection.close()
    assert not list(documents_dir.glob(".tmp-*"))


def test_database_failure_rolls_back_rows_and_removes_new_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    service = LexGroundService(_settings(data_dir))
    pdf_path = write_pdf(tmp_path / "rollback.pdf", [["Rollback page"], ["Second page"]])
    pdf_bytes = pdf_path.read_bytes()
    sha = sha256_hex(pdf_bytes)
    target = data_dir / "documents" / f"{sha}.pdf"
    original_insert = SQLiteStore._insert_document

    def failing_insert(
        self: SQLiteStore,
        connection: sqlite3.Connection,
        document: IngestedDocument,
    ) -> None:
        original_insert(self, connection, document)
        raise sqlite3.OperationalError("injected database failure")

    monkeypatch.setattr(SQLiteStore, "_insert_document", failing_insert)
    with pytest.raises(IngestError) as exc_info:
        service.ingest_file(pdf_path)
    assert _error_code(exc_info) is ErrorCode.STORAGE_ERROR
    assert not target.exists()
    assert not list((data_dir / "documents").glob(".tmp-*"))
    store = SQLiteStore(data_dir)
    assert store.get_by_sha256(sha) is None
    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        assert connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 0
    finally:
        connection.close()


def test_corrupt_or_missing_stored_file_fails_closed(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    service = LexGroundService(_settings(data_dir))
    pdf_path = write_pdf(tmp_path / "contract.pdf", [["Stored copy integrity"]])
    document = service.ingest_file(pdf_path)
    stored_path = data_dir / "documents" / f"{document.sha256}.pdf"

    stored_path.write_bytes(b"corrupted stored file")
    with pytest.raises(IngestError) as exc_info:
        service.ingest_file(pdf_path)
    assert _error_code(exc_info) is ErrorCode.STORAGE_ERROR
    assert stored_path.read_bytes() == b"corrupted stored file"

    stored_path.unlink()
    with pytest.raises(IngestError) as exc_info:
        service.ingest_file(pdf_path)
    assert _error_code(exc_info) is ErrorCode.STORAGE_ERROR
    assert not stored_path.exists()


def test_symlinked_documents_dir_escaping_data_dir_is_rejected(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    outside = tmp_path / "outside"
    outside.mkdir()
    data_dir.mkdir()
    (data_dir / "documents").symlink_to(outside, target_is_directory=True)
    service = LexGroundService(_settings(data_dir))
    pdf_path = write_pdf(tmp_path / "contract.pdf", [["Escape attempt"]])

    with pytest.raises(IngestError) as exc_info:
        service.ingest_file(pdf_path)
    assert _error_code(exc_info) is ErrorCode.PATH_ESCAPE
    assert list(outside.iterdir()) == []
    assert not (data_dir / DB_FILENAME).exists()


def test_symlinked_generated_file_escaping_storage_dir_is_rejected(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    documents_dir = data_dir / "documents"
    documents_dir.mkdir(parents=True)
    pdf_path = write_pdf(tmp_path / "contract.pdf", [["Symlink escape attempt"]])
    sha = sha256_hex(pdf_path.read_bytes())
    outside_target = tmp_path / "escaped.pdf"
    (documents_dir / f"{sha}.pdf").symlink_to(outside_target)
    service = LexGroundService(_settings(data_dir))

    with pytest.raises(IngestError) as exc_info:
        service.ingest_file(pdf_path)
    assert _error_code(exc_info) is ErrorCode.PATH_ESCAPE
    assert not outside_target.exists()


def test_original_filename_is_sanitized_metadata_only(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    service = LexGroundService(_settings(data_dir))
    pdf_path = write_pdf(tmp_path / "dir\\client contract.pdf", [["Sanitized name page"]])
    pdf_bytes = pdf_path.read_bytes()
    sha = sha256_hex(pdf_bytes)

    document = service.ingest_file(pdf_path)
    assert document.metadata.original_filename == "dir_client contract.pdf"
    assert document.metadata.original_filename != pdf_path.name
    stored_files = list((data_dir / "documents").iterdir())
    assert stored_files == [data_dir / "documents" / f"{sha}.pdf"]
    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        row = connection.execute(
            "SELECT original_filename, stored_filename FROM documents"
        ).fetchone()
    finally:
        connection.close()
    assert row == ("dir_client contract.pdf", f"{sha}.pdf")


def test_corrupted_database_record_fails_closed_on_read(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    service = LexGroundService(_settings(data_dir))
    pdf_path = write_pdf(tmp_path / "contract.pdf", [["Page one"], ["Page two"]])
    document = service.ingest_file(pdf_path)

    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        # The page-count invariant spans tables; SQLite CHECKs cannot enforce it,
        # so the typed model validator must fail closed when loading the record.
        connection.execute(
            "UPDATE documents SET page_count = 3 WHERE doc_id = ?",
            (document.doc_id,),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(IngestError) as exc_info:
        service.get_document(document.doc_id)
    assert _error_code(exc_info) is ErrorCode.STORAGE_ERROR
    assert "tampered" not in exc_info.value.message


def test_tampered_parser_name_fails_closed_on_read(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    service = LexGroundService(_settings(data_dir))
    pdf_path = write_pdf(tmp_path / "contract.pdf", [["Parser provenance check"]])
    document = service.ingest_file(pdf_path)

    connection = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        connection.execute(
            "UPDATE documents SET parser_name = 'tampered-parser' WHERE doc_id = ?",
            (document.doc_id,),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(IngestError) as exc_info:
        service.get_document(document.doc_id)
    assert _error_code(exc_info) is ErrorCode.STORAGE_ERROR


def test_store_rejects_path_traversal_in_generated_name(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "data")
    with pytest.raises(IngestError) as exc_info:
        store.stored_document_path("../outside")
    assert _error_code(exc_info) is ErrorCode.PATH_ESCAPE
    assert not (tmp_path / "outside.pdf").exists()
    # A valid PDF request can be built independently; bytes intentionally not persisted here.
    assert make_pdf_bytes([["unused"]]).startswith(b"%PDF-")
