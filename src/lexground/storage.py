"""SQLite persistence and safe generated-file storage for ingested documents."""

from __future__ import annotations

import contextlib
import math
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Literal, cast

from pydantic import ValidationError

from lexground.chunking import chunk_document, validate_chunks_for_document
from lexground.models import (
    DocumentMetadata,
    DocumentSummary,
    ErrorCode,
    IngestedDocument,
    IngestError,
    Page,
    ParserInfo,
)
from lexground.pdf import sha256_hex
from lexground.retrieval_models import (
    Chunk,
    ChunkingConfig,
    DocumentIndexRecord,
    EmbeddingConfig,
    IndexState,
    RetrievalError,
    SecurityEvent,
    VectorIndexMeta,
)

SCHEMA_VERSION = 2
DB_FILENAME = "lexground.sqlite3"
DOCUMENTS_DIRNAME = "documents"
QDRANT_DIRNAME = "qdrant"

_V1_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE documents (
        doc_id TEXT PRIMARY KEY,
        sha256 TEXT NOT NULL UNIQUE
            CHECK(length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
        original_filename TEXT NOT NULL CHECK(length(original_filename) > 0),
        stored_filename TEXT NOT NULL UNIQUE
            CHECK(stored_filename = sha256 || '.pdf'),
        file_size_bytes INTEGER NOT NULL CHECK(file_size_bytes >= 0),
        page_count INTEGER NOT NULL CHECK(page_count >= 1),
        parser_name TEXT NOT NULL CHECK(length(parser_name) > 0),
        parser_version TEXT NOT NULL CHECK(length(parser_version) > 0),
        pdfium_version TEXT,
        title TEXT,
        author TEXT,
        subject TEXT,
        keywords TEXT,
        creator TEXT,
        producer TEXT,
        creation_date TEXT,
        modification_date TEXT,
        ingested_at TEXT NOT NULL CHECK(length(ingested_at) > 0),
        CHECK(doc_id = 'doc_' || sha256)
    )
    """,
    """
    CREATE TABLE pages (
        doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
        page_no INTEGER NOT NULL CHECK(page_no >= 1),
        text TEXT NOT NULL,
        char_start INTEGER NOT NULL CHECK(char_start >= 0),
        char_end INTEGER NOT NULL CHECK(char_end >= char_start),
        PRIMARY KEY (doc_id, page_no),
        CHECK(char_end - char_start = length(text))
    )
    """,
    "CREATE INDEX idx_pages_doc_id ON pages(doc_id)",
)

_V2_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE chunks (
        chunk_id TEXT PRIMARY KEY
            CHECK(length(chunk_id) = 70 AND chunk_id GLOB 'chunk_*'
                  AND substr(chunk_id, 7) NOT GLOB '*[^0-9a-f]*'),
        doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
        ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
        page_no INTEGER NOT NULL CHECK(page_no >= 1),
        page_char_start INTEGER NOT NULL CHECK(page_char_start >= 0),
        page_char_end INTEGER NOT NULL CHECK(page_char_end > page_char_start),
        char_start INTEGER NOT NULL CHECK(char_start >= 0),
        char_end INTEGER NOT NULL CHECK(char_end > char_start),
        text TEXT NOT NULL CHECK(length(text) > 0),
        sha256 TEXT NOT NULL
            CHECK(length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
        chunker_version TEXT NOT NULL CHECK(length(chunker_version) > 0),
        chunk_config_fingerprint TEXT NOT NULL
            CHECK(length(chunk_config_fingerprint) = 64
                  AND chunk_config_fingerprint NOT GLOB '*[^0-9a-f]*'),
        UNIQUE (doc_id, ordinal),
        CHECK(page_char_end - page_char_start = length(text)),
        CHECK(char_end - char_start = length(text))
    )
    """,
    "CREATE INDEX idx_chunks_doc_id ON chunks(doc_id)",
    """
    CREATE VIRTUAL TABLE chunk_fts USING fts5(
        chunk_id UNINDEXED,
        doc_id UNINDEXED,
        page_no UNINDEXED,
        text,
        tokenize = 'unicode61'
    )
    """,
    """
    CREATE TABLE index_state (
        doc_id TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
        state TEXT NOT NULL
            CHECK(state IN ('pending', 'indexing', 'ready', 'failed')),
        chunk_count INTEGER NOT NULL DEFAULT 0 CHECK(chunk_count >= 0),
        embedding_model TEXT,
        model_digest TEXT
            CHECK(model_digest IS NULL
                  OR (length(model_digest) = 64
                      AND model_digest NOT GLOB '*[^0-9a-f]*')),
        dimensions INTEGER CHECK(dimensions IS NULL OR dimensions > 0),
        embedding_config_fingerprint TEXT
            CHECK(embedding_config_fingerprint IS NULL
                  OR (length(embedding_config_fingerprint) = 64
                      AND embedding_config_fingerprint NOT GLOB '*[^0-9a-f]*')),
        chunker_version TEXT,
        chunk_config_fingerprint TEXT
            CHECK(chunk_config_fingerprint IS NULL
                  OR (length(chunk_config_fingerprint) = 64
                      AND chunk_config_fingerprint NOT GLOB '*[^0-9a-f]*')),
        last_error_code TEXT,
        updated_at TEXT NOT NULL CHECK(length(updated_at) > 0),
        indexed_at TEXT
    )
    """,
    """
    CREATE TABLE vector_index_meta (
        id INTEGER PRIMARY KEY CHECK(id = 1),
        collection_name TEXT NOT NULL CHECK(length(collection_name) > 0),
        distance TEXT NOT NULL CHECK(distance = 'Cosine'),
        dimensions INTEGER NOT NULL CHECK(dimensions > 0),
        embedding_model TEXT NOT NULL CHECK(length(embedding_model) > 0),
        model_digest TEXT NOT NULL
            CHECK(length(model_digest) = 64 AND model_digest NOT GLOB '*[^0-9a-f]*'),
        document_prefix TEXT NOT NULL,
        query_prefix TEXT NOT NULL,
        embedding_config_fingerprint TEXT NOT NULL
            CHECK(length(embedding_config_fingerprint) = 64
                  AND embedding_config_fingerprint NOT GLOB '*[^0-9a-f]*'),
        chunker_version TEXT NOT NULL CHECK(length(chunker_version) > 0),
        chunk_max_chars INTEGER NOT NULL CHECK(chunk_max_chars > 0),
        chunk_overlap_chars INTEGER NOT NULL
            CHECK(chunk_overlap_chars >= 0 AND chunk_overlap_chars < chunk_max_chars),
        chunk_config_fingerprint TEXT NOT NULL
            CHECK(length(chunk_config_fingerprint) = 64
                  AND chunk_config_fingerprint NOT GLOB '*[^0-9a-f]*'),
        created_at TEXT NOT NULL CHECK(length(created_at) > 0),
        updated_at TEXT NOT NULL CHECK(length(updated_at) > 0)
    )
    """,
    """
    CREATE TABLE security_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        occurred_at TEXT NOT NULL CHECK(length(occurred_at) > 0),
        event_type TEXT NOT NULL CHECK(length(event_type) > 0),
        doc_id TEXT,
        detail_code TEXT NOT NULL CHECK(length(detail_code) > 0)
    )
    """,
    """
    CREATE TRIGGER security_events_append_only_update
    BEFORE UPDATE ON security_events
    BEGIN
        SELECT RAISE(ABORT, 'security_events is append-only');
    END
    """,
    """
    CREATE TRIGGER security_events_append_only_delete
    BEFORE DELETE ON security_events
    BEGIN
        SELECT RAISE(ABORT, 'security_events is append-only');
    END
    """,
)

_SCHEMA_STATEMENTS: tuple[str, ...] = (*_V1_SCHEMA_STATEMENTS, *_V2_SCHEMA_STATEMENTS)


def contained_storage_path(root: Path, filename: str) -> Path:
    """Resolve a generated filename inside ``root`` or fail closed.

    Generated storage names are SHA-256 hex plus ``.pdf``. Any separator,
    traversal component, or symlink resolution leaving the storage directory
    raises ``path_escape`` without echoing the untrusted value.
    """
    if (
        not filename
        or filename in {".", ".."}
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
    ):
        raise IngestError(
            ErrorCode.PATH_ESCAPE,
            "Generated storage path escaped the storage directory.",
        )
    try:
        root_resolved = root.resolve()
        candidate = (root_resolved / filename).resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise IngestError(
            ErrorCode.PATH_ESCAPE,
            "Generated storage path escaped the storage directory.",
        ) from exc
    if candidate.parent != root_resolved or not candidate.is_relative_to(root_resolved):
        raise IngestError(
            ErrorCode.PATH_ESCAPE,
            "Generated storage path escaped the storage directory.",
        )
    return candidate


class SQLiteStore:
    """Transactional SQLite store for document metadata and page provenance."""

    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._documents_dir = data_dir / DOCUMENTS_DIRNAME
        self._db_path = data_dir / DB_FILENAME

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    @property
    def database_path(self) -> Path:
        return self._db_path

    @property
    def documents_dir(self) -> Path:
        return self._documents_dir

    def _storage_root(self) -> Path:
        """Resolve and validate the generated-document directory.

        The generated documents directory must be a real directory beneath the
        configured data directory; a symlinked or escaping directory fails
        closed with ``path_escape`` before any chmod/mkdir/write occurs.
        """
        try:
            data_root = self._data_dir.resolve(strict=False)
            documents_root = self._documents_dir.resolve(strict=False)
            is_symlink = self._documents_dir.is_symlink()
        except (OSError, RuntimeError) as exc:
            raise IngestError(
                ErrorCode.PATH_ESCAPE,
                "Generated storage path escaped the data directory.",
            ) from exc
        if (
            is_symlink
            or documents_root == data_root
            or not documents_root.is_relative_to(data_root)
        ):
            raise IngestError(
                ErrorCode.PATH_ESCAPE,
                "Generated storage path escaped the data directory.",
            )
        return documents_root

    def stored_document_path(self, sha256: str) -> Path:
        """Return the path-containment-checked generated PDF path."""
        root = self._storage_root()
        candidate = contained_storage_path(root, f"{sha256}.pdf")
        if not candidate.is_relative_to(root):
            raise IngestError(
                ErrorCode.PATH_ESCAPE,
                "Generated storage path escaped the data directory.",
            )
        return candidate

    def _ensure_directories(self) -> None:
        self._storage_root()
        try:
            self._data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(self._data_dir, 0o700)
            self._documents_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._storage_root()
            os.chmod(self._documents_dir, 0o700)
        except OSError as exc:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Storage directory could not be prepared.",
            ) from exc

    def _connect(self) -> sqlite3.Connection:
        self._ensure_directories()
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(self._db_path, isolation_level=None)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = NORMAL")
            connection.execute("PRAGMA busy_timeout = 5000")
            os.chmod(self._db_path, 0o600)
            return connection
        except (sqlite3.Error, OSError) as exc:
            if connection is not None:
                connection.close()
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Database could not be opened.",
            ) from exc

    def _ensure_schema(self, connection: sqlite3.Connection) -> None:
        try:
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if version == SCHEMA_VERSION:
                return
            if version not in {0, 1, SCHEMA_VERSION}:
                raise IngestError(
                    ErrorCode.STORAGE_ERROR,
                    "Unsupported database schema version.",
                )
            connection.execute("BEGIN IMMEDIATE")
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if version == 0:
                for statement in _SCHEMA_STATEMENTS:
                    connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                connection.execute("COMMIT")
            elif version == 1:
                for statement in _V2_SCHEMA_STATEMENTS:
                    connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                connection.execute("COMMIT")
            elif version == SCHEMA_VERSION:
                connection.execute("ROLLBACK")
            else:
                connection.execute("ROLLBACK")
                raise IngestError(
                    ErrorCode.STORAGE_ERROR,
                    "Unsupported database schema version.",
                )
        except IngestError:
            self._rollback_quietly(connection)
            raise
        except sqlite3.Error as exc:
            self._rollback_quietly(connection)
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Database schema initialization failed.",
            ) from exc

    def save_document(self, document: IngestedDocument, pdf_bytes: bytes) -> IngestedDocument:
        """Persist document and generated PDF atomically, idempotently by SHA-256.

        A SQLite transaction covers document and page row insertion. A newly
        created generated PDF file is removed if the transaction fails, so a
        failed ingestion leaves no database rows and no new stored file. An
        existing stored file is never overwritten and must match its hash.
        """
        if sha256_hex(pdf_bytes) != document.sha256:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Document hash does not match input bytes.",
            )
        target = self.stored_document_path(document.sha256)
        connection = self._connect()
        created_file = False
        try:
            self._ensure_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            existing = self._load_by_sha256(connection, document.sha256)
            if existing is not None:
                connection.execute("ROLLBACK")
                self._verify_stored_file(target, existing.sha256)
                return existing
            created_file = self._write_pdf_file(target, pdf_bytes, document.sha256)
            self._insert_document(connection, document)
            connection.execute("COMMIT")
            created_file = False
            return document
        except IngestError:
            self._rollback_quietly(connection)
            if created_file:
                self._remove_file_quietly(target)
            raise
        except (sqlite3.Error, OSError, ValidationError) as exc:
            self._rollback_quietly(connection)
            if created_file:
                self._remove_file_quietly(target)
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Failed to persist ingested document.",
            ) from exc
        finally:
            connection.close()

    def get_document(self, doc_id: str) -> IngestedDocument | None:
        """Load a persisted document with its page provenance, if present."""
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            row = connection.execute(
                "SELECT * FROM documents WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
            if row is None:
                return None
            return self._row_to_document(connection, row)
        except sqlite3.Error as exc:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored document could not be read.",
            ) from exc
        finally:
            connection.close()

    def list_documents(self) -> list[DocumentSummary]:
        """List content-free persisted document summaries in ingestion order."""
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            rows = connection.execute(
                "SELECT * FROM documents ORDER BY ingested_at, doc_id"
            ).fetchall()
            return [self._row_to_summary(row) for row in rows]
        except sqlite3.Error as exc:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored documents could not be read.",
            ) from exc
        finally:
            connection.close()

    def get_by_sha256(self, sha256: str) -> IngestedDocument | None:
        """Load a persisted document by content hash, if present."""
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            return self._load_by_sha256(connection, sha256)
        except sqlite3.Error as exc:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored document could not be read.",
            ) from exc
        finally:
            connection.close()

    def _load_by_sha256(
        self,
        connection: sqlite3.Connection,
        sha256: str,
    ) -> IngestedDocument | None:
        row = connection.execute(
            "SELECT * FROM documents WHERE sha256 = ?",
            (sha256,),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_document(connection, row)

    def _row_to_summary(self, row: sqlite3.Row) -> DocumentSummary:
        try:
            return DocumentSummary(
                doc_id=str(row["doc_id"]),
                sha256=str(row["sha256"]),
                page_count=int(row["page_count"]),
                parser=self._row_parser(row),
                metadata=self._row_metadata(row),
                ingested_at=datetime.fromisoformat(str(row["ingested_at"])),
            )
        except (ValueError, ValidationError) as exc:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored document record is invalid.",
            ) from exc

    def _row_to_document(
        self,
        connection: sqlite3.Connection,
        row: sqlite3.Row,
    ) -> IngestedDocument:
        page_rows = connection.execute(
            """
            SELECT page_no, text, char_start, char_end
            FROM pages
            WHERE doc_id = ?
            ORDER BY page_no
            """,
            (str(row["doc_id"]),),
        ).fetchall()
        try:
            pages = [
                Page(
                    page_no=int(page_row["page_no"]),
                    text=str(page_row["text"]),
                    char_start=int(page_row["char_start"]),
                    char_end=int(page_row["char_end"]),
                )
                for page_row in page_rows
            ]
            return IngestedDocument(
                doc_id=str(row["doc_id"]),
                sha256=str(row["sha256"]),
                page_count=int(row["page_count"]),
                parser=self._row_parser(row),
                metadata=self._row_metadata(row),
                pages=pages,
                text="\n".join(page.text for page in pages),
                ingested_at=datetime.fromisoformat(str(row["ingested_at"])),
            )
        except (ValueError, ValidationError) as exc:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored document record is invalid.",
            ) from exc

    @staticmethod
    def _row_metadata(row: sqlite3.Row) -> DocumentMetadata:
        return DocumentMetadata(
            title=_optional_str(row["title"]),
            author=_optional_str(row["author"]),
            subject=_optional_str(row["subject"]),
            keywords=_optional_str(row["keywords"]),
            creator=_optional_str(row["creator"]),
            producer=_optional_str(row["producer"]),
            creation_date=_optional_str(row["creation_date"]),
            modification_date=_optional_str(row["modification_date"]),
            original_filename=str(row["original_filename"]),
            file_size_bytes=int(row["file_size_bytes"]),
        )

    @staticmethod
    def _row_parser(row: sqlite3.Row) -> ParserInfo:
        return ParserInfo(
            name=cast(Literal["pypdfium2"], str(row["parser_name"])),
            version=str(row["parser_version"]),
            pdfium_version=_optional_str(row["pdfium_version"]),
        )

    def _insert_document(
        self,
        connection: sqlite3.Connection,
        document: IngestedDocument,
    ) -> None:
        metadata = document.metadata
        connection.execute(
            """
            INSERT INTO documents (
                doc_id, sha256, original_filename, stored_filename,
                file_size_bytes, page_count, parser_name, parser_version,
                pdfium_version, title, author, subject, keywords, creator,
                producer, creation_date, modification_date, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document.doc_id,
                document.sha256,
                metadata.original_filename,
                f"{document.sha256}.pdf",
                metadata.file_size_bytes,
                document.page_count,
                document.parser.name,
                document.parser.version,
                document.parser.pdfium_version,
                metadata.title,
                metadata.author,
                metadata.subject,
                metadata.keywords,
                metadata.creator,
                metadata.producer,
                metadata.creation_date,
                metadata.modification_date,
                document.ingested_at.isoformat(),
            ),
        )
        connection.executemany(
            """
            INSERT INTO pages (doc_id, page_no, text, char_start, char_end)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (document.doc_id, page.page_no, page.text, page.char_start, page.char_end)
                for page in document.pages
            ],
        )

    def _write_pdf_file(self, target: Path, data: bytes, sha256: str) -> bool:
        """Write PDF to generated path without overwriting; return True if created."""
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored document path is not a regular file.",
            )
        if target.exists():
            self._verify_stored_file(target, sha256)
            return False
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=target.parent,
                prefix=".tmp-",
                suffix=".pdf",
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp_path, 0o600)
            try:
                os.link(temp_path, target)
            except FileExistsError:
                if target.is_symlink() or not target.is_file():
                    raise IngestError(
                        ErrorCode.STORAGE_ERROR,
                        "Stored document path is not a regular file.",
                    ) from None
                self._verify_stored_file(target, sha256)
                return False
            return True
        except IngestError:
            raise
        except OSError as exc:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Document file could not be stored.",
            ) from exc
        finally:
            if temp_path is not None:
                self._remove_file_quietly(temp_path)

    def _verify_stored_file(self, target: Path, sha256: str) -> None:
        if target.is_symlink() or not target.is_file():
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored document file is missing or not a regular file.",
            )
        try:
            actual = sha256_hex(target.read_bytes())
        except OSError as exc:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored document file could not be read.",
            ) from exc
        if actual != sha256:
            raise IngestError(
                ErrorCode.STORAGE_ERROR,
                "Stored document content does not match database record.",
            )

    def prepare_directories(self) -> None:
        """Create data/document directories with restrictive permissions."""
        self._ensure_directories()

    # ------------------------------------------------------------------
    # R2 retrieval state (chunks, lexical FTS, index lifecycle, metadata)
    # ------------------------------------------------------------------

    def get_index_record(self, doc_id: str) -> DocumentIndexRecord | None:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            return self._read_index_record(connection, doc_id)
        except RetrievalError:
            raise
        except sqlite3.Error as exc:
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Stored index state could not be read.",
            ) from exc
        finally:
            connection.close()

    def list_index_records(self) -> list[DocumentIndexRecord]:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            rows = connection.execute("SELECT * FROM index_state ORDER BY doc_id").fetchall()
            return [self._row_to_index_record(row) for row in rows]
        except RetrievalError:
            raise
        except sqlite3.Error as exc:
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Stored index states could not be read.",
            ) from exc
        finally:
            connection.close()

    def _read_index_record(
        self, connection: sqlite3.Connection, doc_id: str
    ) -> DocumentIndexRecord | None:
        row = connection.execute(
            "SELECT * FROM index_state WHERE doc_id = ?",
            (doc_id,),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_index_record(row)

    def _row_to_index_record(self, row: sqlite3.Row) -> DocumentIndexRecord:
        try:
            indexed_at = _optional_str(row["indexed_at"])
            return DocumentIndexRecord(
                doc_id=str(row["doc_id"]),
                state=IndexState(str(row["state"])),
                chunk_count=int(row["chunk_count"]),
                embedding_model=_optional_str(row["embedding_model"]),
                model_digest=_optional_str(row["model_digest"]),
                dimensions=(int(row["dimensions"]) if row["dimensions"] is not None else None),
                embedding_config_fingerprint=_optional_str(row["embedding_config_fingerprint"]),
                chunker_version=_optional_str(row["chunker_version"]),
                chunk_config_fingerprint=_optional_str(row["chunk_config_fingerprint"]),
                last_error_code=_optional_str(row["last_error_code"]),
                updated_at=datetime.fromisoformat(str(row["updated_at"])),
                indexed_at=(datetime.fromisoformat(indexed_at) if indexed_at is not None else None),
            )
        except (ValueError, ValidationError) as exc:
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Stored index state is invalid.",
            ) from exc

    def get_vector_index_meta(self) -> VectorIndexMeta | None:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            row = connection.execute("SELECT * FROM vector_index_meta WHERE id = 1").fetchone()
            if row is None:
                return None
            try:
                meta = VectorIndexMeta.model_validate(
                    {
                        "collection_name": str(row["collection_name"]),
                        "distance": str(row["distance"]),
                        "dimensions": int(row["dimensions"]),
                        "embedding_model": str(row["embedding_model"]),
                        "model_digest": str(row["model_digest"]),
                        "document_prefix": str(row["document_prefix"]),
                        "query_prefix": str(row["query_prefix"]),
                        "embedding_config_fingerprint": str(row["embedding_config_fingerprint"]),
                        "chunker_version": str(row["chunker_version"]),
                        "chunk_max_chars": int(row["chunk_max_chars"]),
                        "chunk_overlap_chars": int(row["chunk_overlap_chars"]),
                        "chunk_config_fingerprint": str(row["chunk_config_fingerprint"]),
                        "created_at": datetime.fromisoformat(str(row["created_at"])),
                        "updated_at": datetime.fromisoformat(str(row["updated_at"])),
                    }
                )
                meta.embedding_config()
                meta.chunking_config()
                return meta
            except (ValueError, ValidationError) as exc:
                raise RetrievalError(
                    ErrorCode.INDEX_CORRUPT,
                    "Stored vector index metadata is invalid.",
                ) from exc
        except RetrievalError:
            raise
        except sqlite3.Error as exc:
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Stored vector index metadata could not be read.",
            ) from exc
        finally:
            connection.close()

    def save_vector_index_meta(self, meta: VectorIndexMeta) -> None:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO vector_index_meta (
                    id, collection_name, distance, dimensions, embedding_model,
                    model_digest, document_prefix, query_prefix,
                    embedding_config_fingerprint, chunker_version,
                    chunk_max_chars, chunk_overlap_chars, chunk_config_fingerprint,
                    created_at, updated_at
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    meta.collection_name,
                    meta.distance,
                    meta.dimensions,
                    meta.embedding_model,
                    meta.model_digest,
                    meta.document_prefix,
                    meta.query_prefix,
                    meta.embedding_config_fingerprint,
                    meta.chunker_version,
                    meta.chunk_max_chars,
                    meta.chunk_overlap_chars,
                    meta.chunk_config_fingerprint,
                    meta.created_at.isoformat(),
                    meta.updated_at.isoformat(),
                ),
            )
            connection.execute("COMMIT")
        except RetrievalError:
            self._rollback_quietly(connection)
            raise
        except sqlite3.Error as exc:
            self._rollback_quietly(connection)
            raise RetrievalError(
                ErrorCode.INDEX_ERROR,
                "Vector index metadata could not be stored.",
            ) from exc
        finally:
            connection.close()

    def reset_index_tables(self) -> None:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM chunk_fts")
            connection.execute("DELETE FROM chunks")
            connection.execute("DELETE FROM index_state")
            connection.execute("DELETE FROM vector_index_meta")
            connection.execute("COMMIT")
        except RetrievalError:
            self._rollback_quietly(connection)
            raise
        except sqlite3.Error as exc:
            self._rollback_quietly(connection)
            raise RetrievalError(
                ErrorCode.INDEX_ERROR,
                "Index metadata could not be reset.",
            ) from exc
        finally:
            connection.close()

    def set_indexing(
        self,
        doc_id: str,
        *,
        embedding_config: EmbeddingConfig,
        chunking_config: ChunkingConfig,
        now: datetime,
    ) -> None:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO index_state (
                    doc_id, state, chunk_count, embedding_model, model_digest,
                    dimensions, embedding_config_fingerprint, chunker_version,
                    chunk_config_fingerprint, last_error_code, updated_at, indexed_at
                ) VALUES (?, 'indexing', 0, ?, ?, ?, ?, ?, ?, NULL, ?, NULL)
                ON CONFLICT(doc_id) DO UPDATE SET
                    state = 'indexing',
                    chunk_count = 0,
                    embedding_model = excluded.embedding_model,
                    model_digest = excluded.model_digest,
                    dimensions = excluded.dimensions,
                    embedding_config_fingerprint = excluded.embedding_config_fingerprint,
                    chunker_version = excluded.chunker_version,
                    chunk_config_fingerprint = excluded.chunk_config_fingerprint,
                    last_error_code = NULL,
                    updated_at = excluded.updated_at,
                    indexed_at = NULL
                """,
                (
                    doc_id,
                    embedding_config.model,
                    embedding_config.model_digest,
                    embedding_config.dimensions,
                    embedding_config.config_fingerprint,
                    chunking_config.algorithm_version,
                    chunking_config.config_fingerprint,
                    now.isoformat(),
                ),
            )
            connection.execute("COMMIT")
        except RetrievalError:
            self._rollback_quietly(connection)
            raise
        except sqlite3.Error as exc:
            self._rollback_quietly(connection)
            raise RetrievalError(
                ErrorCode.INDEX_ERROR,
                "Document index state could not be set to indexing.",
            ) from exc
        finally:
            connection.close()

    def mark_index_failed(
        self,
        doc_id: str,
        error_code: str,
        *,
        now: datetime,
    ) -> None:
        if not error_code:
            raise RetrievalError(
                ErrorCode.INDEX_ERROR,
                "Index failure code must be non-empty.",
            )
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO index_state (
                    doc_id, state, chunk_count, last_error_code, updated_at,
                    indexed_at
                ) VALUES (?, 'failed', 0, ?, ?, NULL)
                ON CONFLICT(doc_id) DO UPDATE SET
                    state = 'failed',
                    chunk_count = 0,
                    last_error_code = excluded.last_error_code,
                    updated_at = excluded.updated_at,
                    indexed_at = NULL
                """,
                (doc_id, error_code, now.isoformat()),
            )
            connection.execute("COMMIT")
        except RetrievalError:
            self._rollback_quietly(connection)
            raise
        except sqlite3.Error as exc:
            self._rollback_quietly(connection)
            raise RetrievalError(
                ErrorCode.INDEX_ERROR,
                "Document index failure state could not be stored.",
            ) from exc
        finally:
            connection.close()

    def complete_index(
        self,
        doc_id: str,
        chunks: list[Chunk],
        *,
        embedding_config: EmbeddingConfig,
        chunking_config: ChunkingConfig,
        now: datetime,
    ) -> None:
        if not chunks:
            raise RetrievalError(
                ErrorCode.INDEX_ERROR,
                "A document index must contain at least one chunk.",
            )
        for chunk in chunks:
            if (
                chunk.doc_id != doc_id
                or chunk.chunk_config_fingerprint != chunking_config.config_fingerprint
                or chunk.chunker_version != chunking_config.algorithm_version
            ):
                raise RetrievalError(
                    ErrorCode.INDEX_ERROR,
                    "Chunk provenance does not match the index transaction.",
                )
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            self._replace_chunks(connection, doc_id, chunks)
            cursor = connection.execute(
                """
                UPDATE index_state SET
                    state = 'ready',
                    chunk_count = ?,
                    embedding_model = ?,
                    model_digest = ?,
                    dimensions = ?,
                    embedding_config_fingerprint = ?,
                    chunker_version = ?,
                    chunk_config_fingerprint = ?,
                    last_error_code = NULL,
                    updated_at = ?,
                    indexed_at = ?
                WHERE doc_id = ? AND state = 'indexing'
                """,
                (
                    len(chunks),
                    embedding_config.model,
                    embedding_config.model_digest,
                    embedding_config.dimensions,
                    embedding_config.config_fingerprint,
                    chunking_config.algorithm_version,
                    chunking_config.config_fingerprint,
                    now.isoformat(),
                    now.isoformat(),
                    doc_id,
                ),
            )
            if cursor.rowcount != 1:
                raise RetrievalError(
                    ErrorCode.INDEX_ERROR,
                    "Document index is not in an indexing state.",
                )
            connection.execute("COMMIT")
        except RetrievalError:
            self._rollback_quietly(connection)
            raise
        except sqlite3.Error as exc:
            self._rollback_quietly(connection)
            raise RetrievalError(
                ErrorCode.INDEX_ERROR,
                "Document index could not be persisted.",
            ) from exc
        finally:
            connection.close()

    def _replace_chunks(
        self,
        connection: sqlite3.Connection,
        doc_id: str,
        chunks: list[Chunk],
    ) -> None:
        connection.execute("DELETE FROM chunk_fts WHERE doc_id = ?", (doc_id,))
        connection.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
        connection.executemany(
            """
            INSERT INTO chunks (
                chunk_id, doc_id, ordinal, page_no, page_char_start,
                page_char_end, char_start, char_end, text, sha256,
                chunker_version, chunk_config_fingerprint
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    chunk.chunk_id,
                    chunk.doc_id,
                    chunk.ordinal,
                    chunk.page_no,
                    chunk.page_char_start,
                    chunk.page_char_end,
                    chunk.char_start,
                    chunk.char_end,
                    chunk.text,
                    chunk.sha256,
                    chunk.chunker_version,
                    chunk.chunk_config_fingerprint,
                )
                for chunk in chunks
            ],
        )
        connection.executemany(
            """
            INSERT INTO chunk_fts (chunk_id, doc_id, page_no, text)
            VALUES (?, ?, ?, ?)
            """,
            [(chunk.chunk_id, chunk.doc_id, chunk.page_no, chunk.text) for chunk in chunks],
        )

    def _read_chunks(
        self,
        connection: sqlite3.Connection,
        doc_id: str,
    ) -> list[Chunk]:
        rows = connection.execute(
            """
            SELECT chunk_id, doc_id, ordinal, page_no, page_char_start,
                   page_char_end, char_start, char_end, text, sha256,
                   chunker_version, chunk_config_fingerprint
            FROM chunks
            WHERE doc_id = ?
            ORDER BY ordinal
            """,
            (doc_id,),
        ).fetchall()
        chunks: list[Chunk] = []
        for row in rows:
            try:
                chunks.append(
                    Chunk.model_validate(
                        {
                            "chunk_id": str(row["chunk_id"]),
                            "doc_id": str(row["doc_id"]),
                            "ordinal": int(row["ordinal"]),
                            "page_no": int(row["page_no"]),
                            "page_char_start": int(row["page_char_start"]),
                            "page_char_end": int(row["page_char_end"]),
                            "char_start": int(row["char_start"]),
                            "char_end": int(row["char_end"]),
                            "text": str(row["text"]),
                            "sha256": str(row["sha256"]),
                            "chunker_version": str(row["chunker_version"]),
                            "chunk_config_fingerprint": str(row["chunk_config_fingerprint"]),
                        }
                    )
                )
            except (ValueError, ValidationError) as exc:
                raise RetrievalError(
                    ErrorCode.INDEX_CORRUPT,
                    "Stored chunks are invalid.",
                ) from exc
        return chunks

    def get_chunks(self, doc_id: str) -> list[Chunk]:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            return self._read_chunks(connection, doc_id)
        except RetrievalError:
            raise
        except sqlite3.Error as exc:
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Stored chunks could not be read.",
            ) from exc
        finally:
            connection.close()

    def _verify_fts_matches_chunks(
        self,
        connection: sqlite3.Connection,
        doc_id: str,
        chunks: list[Chunk],
    ) -> None:
        rows = connection.execute(
            "SELECT chunk_id, doc_id, page_no, text FROM chunk_fts WHERE doc_id = ?",
            (doc_id,),
        ).fetchall()
        expected = {chunk.chunk_id: (chunk.doc_id, chunk.page_no, chunk.text) for chunk in chunks}
        actual: dict[str, tuple[str, int, str]] = {}
        for row in rows:
            chunk_id = str(row["chunk_id"])
            if chunk_id in actual:
                raise RetrievalError(
                    ErrorCode.INDEX_CORRUPT,
                    "Stored lexical index contains duplicate entries.",
                )
            actual[chunk_id] = (
                str(row["doc_id"]),
                int(row["page_no"]),
                str(row["text"]),
            )
        if actual != expected:
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Stored lexical index is inconsistent with stored chunks.",
            )

    def verify_fts_matches_chunks(self, doc_id: str, chunks: list[Chunk]) -> None:
        """Public verification wrapper used when checking a ready index."""
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            self._verify_fts_matches_chunks(connection, doc_id, chunks)
        except RetrievalError:
            raise
        except sqlite3.Error as exc:
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Lexical index could not be verified.",
            ) from exc
        finally:
            connection.close()

    def ensure_chunks(
        self,
        document: IngestedDocument,
        chunking_config: ChunkingConfig,
    ) -> list[Chunk]:
        """Return verified chunks for lexical retrieval without requiring a model."""
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            record = self._read_index_record(connection, document.doc_id)
            state = record.state if record is not None else IndexState.PENDING
            existing = self._read_chunks(connection, document.doc_id)
            if state is IndexState.INDEXING:
                raise RetrievalError(
                    ErrorCode.INDEX_NOT_READY,
                    "Document index is currently being built.",
                )
            if state is IndexState.READY:
                if record is None or record.chunk_count != len(existing):
                    raise RetrievalError(
                        ErrorCode.INDEX_INCOMPLETE,
                        "Stored index chunks are incomplete.",
                    )
                if record.chunk_config_fingerprint != chunking_config.config_fingerprint:
                    raise RetrievalError(
                        ErrorCode.INDEX_STALE,
                        "Stored chunks use a different chunking configuration.",
                    )
                validate_chunks_for_document(document, existing, chunking_config)
                self._verify_fts_matches_chunks(connection, document.doc_id, existing)
                connection.execute("ROLLBACK")
                return existing
            # pending/failed: reuse valid matching chunks when present.
            if existing and all(
                chunk.chunk_config_fingerprint == chunking_config.config_fingerprint
                for chunk in existing
            ):
                validate_chunks_for_document(document, existing, chunking_config)
                self._verify_fts_matches_chunks(connection, document.doc_id, existing)
                connection.execute("ROLLBACK")
                return existing
            new_chunks = chunk_document(document, chunking_config)
            validate_chunks_for_document(document, new_chunks, chunking_config)
            self._replace_chunks(connection, document.doc_id, new_chunks)
            connection.execute("COMMIT")
            return new_chunks
        except RetrievalError:
            self._rollback_quietly(connection)
            raise
        except sqlite3.Error as exc:
            self._rollback_quietly(connection)
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Stored chunks could not be prepared.",
            ) from exc
        finally:
            connection.close()

    def search_chunk_fts(
        self,
        doc_id: str,
        match_expression: str,
        top_k: int,
    ) -> list[tuple[str, float]]:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            rows = connection.execute(
                """
                SELECT chunk_id, bm25(chunk_fts) AS bm25_score
                FROM chunk_fts
                WHERE chunk_fts MATCH ? AND doc_id = ?
                ORDER BY bm25_score ASC, page_no ASC, chunk_id ASC
                LIMIT ?
                """,
                (match_expression, doc_id, top_k),
            ).fetchall()
            results: list[tuple[str, float]] = []
            for row in rows:
                raw_score = row["bm25_score"]
                if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
                    raise RetrievalError(
                        ErrorCode.INDEX_CORRUPT,
                        "Lexical index returned a malformed score.",
                    )
                score = -float(raw_score)
                if not math.isfinite(score):
                    raise RetrievalError(
                        ErrorCode.INDEX_CORRUPT,
                        "Lexical index returned a non-finite score.",
                    )
                results.append((str(row["chunk_id"]), score))
            return results
        except RetrievalError:
            raise
        except sqlite3.Error as exc:
            raise RetrievalError(
                ErrorCode.INDEX_CORRUPT,
                "Lexical index query failed.",
            ) from exc
        finally:
            connection.close()

    def record_security_event(
        self,
        event_type: str,
        doc_id: str | None,
        detail_code: str,
        *,
        now: datetime,
    ) -> None:
        if not event_type or not detail_code:
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Security event fields must be non-empty.",
            )
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO security_events (occurred_at, event_type, doc_id, detail_code)
                VALUES (?, ?, ?, ?)
                """,
                (now.isoformat(), event_type, doc_id, detail_code),
            )
            connection.execute("COMMIT")
        except RetrievalError:
            self._rollback_quietly(connection)
            raise
        except sqlite3.Error as exc:
            self._rollback_quietly(connection)
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Security event could not be recorded.",
            ) from exc
        finally:
            connection.close()

    def list_security_events(self) -> list[SecurityEvent]:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            rows = connection.execute(
                """
                SELECT event_id, occurred_at, event_type, doc_id, detail_code
                FROM security_events
                ORDER BY event_id
                """
            ).fetchall()
            events: list[SecurityEvent] = []
            for row in rows:
                try:
                    events.append(
                        SecurityEvent(
                            event_id=int(row["event_id"]),
                            occurred_at=datetime.fromisoformat(str(row["occurred_at"])),
                            event_type=str(row["event_type"]),
                            doc_id=_optional_str(row["doc_id"]),
                            detail_code=str(row["detail_code"]),
                        )
                    )
                except (ValueError, ValidationError) as exc:
                    raise RetrievalError(
                        ErrorCode.STORAGE_ERROR,
                        "Stored security event is invalid.",
                    ) from exc
            return events
        except RetrievalError:
            raise
        except sqlite3.Error as exc:
            raise RetrievalError(
                ErrorCode.STORAGE_ERROR,
                "Security events could not be read.",
            ) from exc
        finally:
            connection.close()

    @staticmethod
    def _rollback_quietly(connection: sqlite3.Connection) -> None:
        with contextlib.suppress(sqlite3.Error):
            if connection.in_transaction:
                connection.execute("ROLLBACK")

    @staticmethod
    def _remove_file_quietly(path: Path) -> None:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text or None
