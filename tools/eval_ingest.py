#!/usr/bin/env python3
"""Run the offline R1 ingestion evaluation and write a JSON evidence report.

The report is generated from observed execution against the checked-in
corpus_v1 and golden datasets: it ingests every PDF through the public service
facade, verifies SQLite provenance, idempotent re-ingestion, manifest/label
agreement and an independent ``pypdf`` comparison. No values are hand-edited;
rerun the script to regenerate it.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import shlex
import sqlite3
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pypdfium2 as pdfium  # type: ignore[import-untyped]  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from lexground.config import Settings  # noqa: E402
from lexground.pdf import normalize_text, sha256_hex  # noqa: E402
from lexground.service import LexGroundService  # noqa: E402
from lexground.storage import DB_FILENAME  # noqa: E402

DEFAULT_CORPUS = ROOT / "evals" / "datasets" / "corpus_v1"
DEFAULT_GOLDEN = ROOT / "evals" / "datasets" / "golden"
DEFAULT_OUTPUT = ROOT / "evals" / "reports" / "ingestion" / "r1_ingest.json"
EXPECTED_CORPUS_COUNTS = {
    "nda": 2,
    "msa": 3,
    "saas": 3,
    "employment": 2,
    "lease": 2,
}
FINGERPRINT_ALGORITHM = (
    "SHA-256 over concatenated entries sorted by ascending relative POSIX path: "
    "path.encode('utf-8') + b'\\x00' + sha256(file_bytes).hexdigest().encode('ascii') + b'\\n'"
)
TOOLS_EVALUATION_INPUTS = (
    "tools/eval_ingest.py",
    "tools/gen_corpus.py",
    "tools/gen_golden.py",
    "tools/pdf_writer.py",
)
SOURCE_FINGERPRINT_FILES = ("pyproject.toml", "uv.lock", *TOOLS_EVALUATION_INPUTS)
SOURCE_FINGERPRINT_EXCLUDES = (
    "evals/reports/** (including the generated evaluation report itself)",
    ".git/**",
    ".env, .env.* (local environment files and secrets, including .env.example; "
    "runtime configuration schema/defaults live in src/lexground/config.py)",
    "data/**, .venv/**, __pycache__/**, .pytest_cache/**, .mypy_cache/**, "
    ".ruff_cache/**, *.sqlite3* (runtime state and caches)",
    "opencode.jsonc, .opencode/** (OpenCode permission configuration unrelated to evaluation)",
    "docs/**, tests/**, .github/** (not runtime/evaluation inputs)",
    "tools/*.py other than the four evaluation/fixture scripts listed above",
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _relative_label(path: Path, root: Path) -> str:
    """Return a repository-relative POSIX path when possible, else absolute."""
    resolved = path.resolve()
    try:
        return resolved.relative_to(root.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def _source_fingerprint_entries(
    root: Path, corpus_dir: Path, golden_dir: Path
) -> list[tuple[str, Path]]:
    """Collect evaluated implementation and fixture inputs in deterministic order."""
    entries: dict[str, Path] = {}
    source_root = root / "src" / "lexground"
    for path in sorted(source_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        entries[_relative_label(path, root)] = path
    for relative in SOURCE_FINGERPRINT_FILES:
        path = root / relative
        if not path.is_file():
            raise FileNotFoundError(f"required source fingerprint input missing: {relative}")
        entries[relative] = path
    for dataset_dir in (corpus_dir, golden_dir):
        if not dataset_dir.is_dir():
            raise FileNotFoundError(f"dataset directory missing for fingerprint: {dataset_dir}")
        for path in sorted(p for p in dataset_dir.rglob("*") if p.is_file()):
            entries[_relative_label(path, root)] = path
    return sorted(entries.items(), key=lambda item: item[0])


def compute_source_fingerprint(
    corpus_dir: Path = DEFAULT_CORPUS,
    golden_dir: Path = DEFAULT_GOLDEN,
    *,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Return the deterministic R1 implementation/fixture source fingerprint.

    The fingerprint excludes the generated report itself, Git metadata, local
    environment files, runtime databases/caches and unrelated OpenCode settings.
    """
    entries = _source_fingerprint_entries(root, corpus_dir, golden_dir)
    digest = hashlib.sha256()
    manifest: list[dict[str, Any]] = []
    for label, path in entries:
        data = path.read_bytes()
        file_sha = _sha256_bytes(data)
        manifest.append({"path": label, "sha256": file_sha, "size_bytes": len(data)})
        digest.update(label.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(file_sha.encode("ascii"))
        digest.update(b"\n")
    corpus_label = _relative_label(corpus_dir, root)
    golden_label = _relative_label(golden_dir, root)
    include_rules = [
        "src/lexground/**/*.py",
        "pyproject.toml",
        "uv.lock",
        *TOOLS_EVALUATION_INPUTS,
        f"{corpus_label}/**",
        f"{golden_label}/**",
    ]
    return {
        "algorithm": FINGERPRINT_ALGORITHM,
        "ordering": "ascending relative POSIX path string sort",
        "include_rules": include_rules,
        "exclude_rules": list(SOURCE_FINGERPRINT_EXCLUDES),
        "file_count": len(manifest),
        "fingerprint": digest.hexdigest(),
        "files": manifest,
    }


def _tree_hash(root: Path) -> str:
    """Hash all files under root by sorted relative path and file bytes."""
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(_sha256_file(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _git_info() -> tuple[str, bool, str]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        branch = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return commit, bool(status.strip()), branch
    except (OSError, subprocess.CalledProcessError):
        return "unknown", True, "unknown"


def _package_version(name: str) -> str:
    return importlib.metadata.version(name)


def _load_dataset_labels(base: Path, label_filename: str) -> dict[str, Any]:
    data = json.loads((base / label_filename).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("dataset labels must be a JSON object")
    return data


def _validate_dataset_structure(
    dataset_name: str,
    base: Path,
    data: dict[str, Any],
) -> tuple[list[str], dict[str, int]]:
    issues: list[str] = []
    stats = {
        "documents_declared": 0,
        "pages_declared": 0,
        "clauses_declared": 0,
        "documents_manifest_spans_valid": 0,
        "documents_clause_spans_valid": 0,
    }
    documents = data.get("documents")
    if not isinstance(documents, list):
        return [f"{dataset_name}: documents must be a list"], stats
    stats["documents_declared"] = len(documents)
    seen_ids: set[str] = set()
    seen_sha: set[str] = set()
    type_counts: dict[str, int] = {}
    for doc in documents:
        if not isinstance(doc, dict):
            issues.append(f"{dataset_name}: document entry is not an object")
            continue
        fixture_id = str(doc.get("fixture_id", "<missing>"))
        contract_type = str(doc.get("contract_type", "<missing>"))
        type_counts[contract_type] = type_counts.get(contract_type, 0) + 1
        pages = doc.get("pages")
        clauses = doc.get("clauses")
        if not isinstance(pages, list) or not isinstance(clauses, list):
            issues.append(f"{dataset_name}/{fixture_id}: pages/clauses must be lists")
            continue
        if doc.get("page_count") != len(pages):
            issues.append(f"{dataset_name}/{fixture_id}: page_count does not match pages")
        doc_text = "\n".join(str(page.get("text", "")) for page in pages)
        offset = 0
        page_spans_valid = True
        for page_no, page in enumerate(pages, start=1):
            if page.get("page_no") != page_no:
                issues.append(f"{dataset_name}/{fixture_id}: page_no is not sequential")
                page_spans_valid = False
            start = page.get("char_start")
            end = page.get("char_end")
            text = str(page.get("text", ""))
            if start != offset or end != start + len(text):
                issues.append(f"{dataset_name}/{fixture_id}/page{page_no}: bad page span")
                page_spans_valid = False
            elif doc_text[start:end] != text:
                issues.append(f"{dataset_name}/{fixture_id}/page{page_no}: page slice mismatch")
                page_spans_valid = False
            offset += len(text) + 1
        if page_spans_valid:
            stats["documents_manifest_spans_valid"] += 1
        stats["pages_declared"] += len(pages)
        stats["clauses_declared"] += len(clauses)
        clauses_valid = True
        for clause in clauses:
            page_no = clause.get("page_no")
            start = clause.get("char_start")
            end = clause.get("char_end")
            if not isinstance(page_no, int) or not 1 <= page_no <= len(pages):
                issues.append(f"{dataset_name}/{fixture_id}: clause page_no out of range")
                clauses_valid = False
                continue
            page_text = str(pages[page_no - 1].get("text", ""))
            if (
                not isinstance(start, int)
                or not isinstance(end, int)
                or not 0 <= start < end <= len(page_text)
                or not page_text[start:end].strip()
            ):
                issues.append(f"{dataset_name}/{fixture_id}: invalid clause span")
                clauses_valid = False
        if clauses_valid:
            stats["documents_clause_spans_valid"] += 1
        sha = doc.get("sha256")
        doc_id = doc.get("doc_id")
        if not isinstance(sha, str) or len(sha) != 64:
            issues.append(f"{dataset_name}/{fixture_id}: invalid sha256 in labels")
        elif sha in seen_sha:
            issues.append(f"{dataset_name}/{fixture_id}: duplicate sha256")
        else:
            seen_sha.add(sha)
        if not isinstance(doc_id, str) or doc_id != f"doc_{sha}":
            issues.append(f"{dataset_name}/{fixture_id}: doc_id does not match sha256")
        elif doc_id in seen_ids:
            issues.append(f"{dataset_name}/{fixture_id}: duplicate doc_id")
        else:
            seen_ids.add(doc_id)
        if doc.get("page_count") is not None and not 6 <= int(doc["page_count"]) <= 10:
            issues.append(f"{dataset_name}/{fixture_id}: page_count outside 6..10")
        pdf_path = base / str(doc.get("filename", ""))
        if not pdf_path.is_file():
            issues.append(f"{dataset_name}/{fixture_id}: PDF file missing")
    if dataset_name == "corpus_v1":
        if type_counts != EXPECTED_CORPUS_COUNTS:
            issues.append(
                f"corpus_v1: contract type counts {type_counts} != {EXPECTED_CORPUS_COUNTS}"
            )
        if stats["documents_declared"] != 12:
            issues.append("corpus_v1: expected 12 generated contracts")
    elif dataset_name == "golden":
        if stats["documents_declared"] != 5 or any(count != 1 for count in type_counts.values()):
            issues.append(f"golden: expected 5 documents, one per type; got {type_counts}")
        if set(type_counts) != set(EXPECTED_CORPUS_COUNTS):
            issues.append(f"golden: unexpected contract types {sorted(type_counts)}")
    return issues, stats


def _sqlite_snapshot(db_path: Path, doc_id: str) -> dict[str, Any]:
    connection = sqlite3.connect(db_path)
    try:
        connection.row_factory = sqlite3.Row
        document_row = connection.execute(
            "SELECT * FROM documents WHERE doc_id = ?",
            (doc_id,),
        ).fetchone()
        page_rows = connection.execute(
            """
            SELECT page_no, text, char_start, char_end
            FROM pages WHERE doc_id = ? ORDER BY page_no
            """,
            (doc_id,),
        ).fetchall()
        return {
            "document": dict(document_row) if document_row is not None else None,
            "pages": [dict(row) for row in page_rows],
        }
    finally:
        connection.close()


def _evaluate_document(
    *,
    dataset_name: str,
    base: Path,
    doc: dict[str, Any],
    service: LexGroundService,
    data_dir: Path,
    stats: dict[str, int],
    discrepancies: list[dict[str, Any]],
    issues: list[str],
) -> dict[str, Any]:
    fixture_id = str(doc.get("fixture_id", "<missing>"))
    pdf_path = base / str(doc.get("filename", ""))
    pdf_bytes = pdf_path.read_bytes()
    expected_sha = str(doc.get("sha256", ""))
    expected_doc_id = str(doc.get("doc_id", ""))
    expected_pages = doc.get("pages", [])
    expected_texts = [str(page.get("text", "")) for page in expected_pages]
    expected_clauses = doc.get("clauses", [])

    actual_sha = _sha256_bytes(pdf_bytes)
    if actual_sha == expected_sha:
        stats["documents_file_sha256_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: file SHA-256 mismatch")

    document = service.ingest_file(pdf_path)
    stats["documents_ingested"] += 1
    stats["pages_ingested"] += document.page_count

    if document.sha256 == expected_sha and document.doc_id == expected_doc_id:
        stats["documents_sha256_and_id_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: ingested sha256/doc_id mismatch")

    if document.page_count == len(expected_pages):
        stats["documents_page_count_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: page count mismatch")

    pypdfium2_pages = [page.text for page in document.pages]
    if pypdfium2_pages == expected_texts:
        stats["documents_pypdfium2_matched_labels"] += 1
        stats["documents_page_text_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: pypdfium2 page text differs from labels")

    offsets_ok = True
    for page, expected_page in zip(document.pages, expected_pages, strict=False):
        if (
            page.page_no != expected_page.get("page_no")
            or page.char_start != expected_page.get("char_start")
            or page.char_end != expected_page.get("char_end")
            or document.text[page.char_start : page.char_end] != page.text
        ):
            offsets_ok = False
            break
    if offsets_ok and document.page_count == len(expected_pages):
        stats["documents_offsets_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: page offsets mismatch")

    parser_ok = (
        document.parser.name == "pypdfium2"
        and bool(document.parser.version)
        and bool(document.parser.pdfium_version)
    )
    if parser_ok:
        stats["documents_parser_metadata_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: parser metadata missing")

    metadata_ok = (
        document.metadata.original_filename == pdf_path.name
        and document.metadata.file_size_bytes == len(pdf_bytes)
        and document.metadata.title == doc.get("title")
    )
    if metadata_ok:
        stats["documents_metadata_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: metadata mismatch")

    clause_valid = True
    for clause in expected_clauses:
        page_no = int(clause["page_no"])
        start = int(clause["char_start"])
        end = int(clause["char_end"])
        page_text = document.pages[page_no - 1].text if 1 <= page_no <= document.page_count else ""
        if not 0 <= start < end <= len(page_text) or not page_text[start:end].strip():
            clause_valid = False
            break
        if page_text[start:end] != expected_texts[page_no - 1][start:end]:
            clause_valid = False
            break
    if clause_valid:
        stats["documents_clauses_valid"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: clause spans invalid against extracted text")

    stored_copy = service.get_document(document.doc_id)
    sqlite_ok = stored_copy is not None and stored_copy.model_dump(
        mode="json"
    ) == document.model_dump(mode="json")
    db_path = data_dir / DB_FILENAME
    snapshot = _sqlite_snapshot(db_path, document.doc_id)
    document_row = snapshot["document"]
    stored_file = data_dir / "documents" / f"{document.sha256}.pdf"
    if (
        isinstance(document_row, dict)
        and document_row.get("sha256") == document.sha256
        and document_row.get("stored_filename") == f"{document.sha256}.pdf"
        and document_row.get("parser_name") == "pypdfium2"
        and document_row.get("parser_version") == document.parser.version
        and document_row.get("page_count") == document.page_count
        and document_row.get("original_filename") == pdf_path.name
        and len(snapshot["pages"]) == document.page_count
        and stored_file.is_file()
        and sha256_hex(stored_file.read_bytes()) == document.sha256
        and (stored_file.stat().st_mode & 0o777) == 0o600
    ):
        stats["sqlite_provenance_checks_passed"] += 1
    else:
        sqlite_ok = False
        issues.append(f"{dataset_name}/{fixture_id}: SQLite provenance mismatch")
    if sqlite_ok:
        stats["documents_sqlite_provenance_matched"] += 1

    first_dump = document.model_dump(mode="json")
    before_snapshot = _sqlite_snapshot(db_path, document.doc_id)
    before_counts = (before_snapshot["document"], len(before_snapshot["pages"]))
    second = service.ingest_file(pdf_path)
    after_snapshot = _sqlite_snapshot(db_path, document.doc_id)
    after_counts = (after_snapshot["document"], len(after_snapshot["pages"]))
    idempotent_ok = (
        second.model_dump(mode="json") == first_dump
        and before_counts == after_counts
        and stored_file.is_file()
        and sha256_hex(stored_file.read_bytes()) == document.sha256
    )
    if idempotent_ok:
        stats["documents_idempotent_reingest_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: idempotent re-ingest changed result")

    pypdf_reader = PdfReader(BytesIO(pdf_bytes))
    pypdf_pages = [normalize_text(page.extract_text() or "") for page in pypdf_reader.pages]
    pypdf_page_count_ok = len(pypdf_pages) == len(expected_texts)
    pypdf_text_ok = pypdf_pages == expected_texts
    if pypdf_page_count_ok:
        stats["documents_pypdf_page_count_matched"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: pypdf page count mismatch")
    if pypdf_text_ok:
        stats["documents_pypdf_matched_labels"] += 1
    else:
        issues.append(f"{dataset_name}/{fixture_id}: pypdf text differs from labels")
    if pypdf_pages != pypdfium2_pages:
        first_diff = next(
            (
                index
                for index, (left, right) in enumerate(
                    zip(pypdf_pages, pypdfium2_pages, strict=False)
                )
                if left != right
            ),
            0,
        )
        discrepancies.append(
            {
                "dataset": dataset_name,
                "fixture_id": fixture_id,
                "kind": "pypdf_vs_pypdfium2_text_mismatch",
                "first_differing_page": first_diff + 1,
                "pypdfium2_excerpt": (
                    pypdfium2_pages[first_diff][:160] if first_diff < len(pypdfium2_pages) else ""
                ),
                "pypdf_excerpt": (
                    pypdf_pages[first_diff][:160] if first_diff < len(pypdf_pages) else ""
                ),
            }
        )

    return {
        "dataset": dataset_name,
        "fixture_id": fixture_id,
        "contract_type": doc.get("contract_type"),
        "doc_id": document.doc_id,
        "sha256": document.sha256,
        "page_count": document.page_count,
        "clauses": len(expected_clauses),
        "checks": {
            "sha256_and_id": document.sha256 == expected_sha and document.doc_id == expected_doc_id,
            "page_count": document.page_count == len(expected_pages),
            "pypdfium2_matches_labels": pypdfium2_pages == expected_texts,
            "offsets": offsets_ok,
            "clauses": clause_valid,
            "metadata": metadata_ok,
            "sqlite_provenance": sqlite_ok,
            "idempotent_reingest": idempotent_ok,
            "pypdf_matches_labels": pypdf_text_ok,
        },
    }


def _display_path(path: Path) -> str:
    """Render a path relative to the repository when possible."""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def _format_command(corpus_dir: Path, golden_dir: Path, output: Path | None) -> str:
    """Record the actual arguments used for this evaluation run."""
    parts = [
        "uv",
        "run",
        "python",
        "tools/eval_ingest.py",
        "--corpus",
        _display_path(corpus_dir),
        "--golden",
        _display_path(golden_dir),
    ]
    if output is not None:
        parts.extend(["--output", _display_path(output)])
    return shlex.join(parts)


def run_evaluation(
    corpus_dir: Path,
    golden_dir: Path,
    output: Path | None,
    *,
    command: str | None = None,
) -> dict[str, Any]:
    corpus_data = _load_dataset_labels(corpus_dir, "manifest.json")
    golden_data = _load_dataset_labels(golden_dir, "labels.json")
    issues: list[str] = []
    discrepancies: list[dict[str, Any]] = []
    stats: dict[str, int] = {
        "documents_ingested": 0,
        "pages_ingested": 0,
        "documents_file_sha256_matched": 0,
        "documents_sha256_and_id_matched": 0,
        "documents_page_count_matched": 0,
        "documents_page_text_matched": 0,
        "documents_offsets_matched": 0,
        "documents_parser_metadata_matched": 0,
        "documents_metadata_matched": 0,
        "documents_clauses_valid": 0,
        "sqlite_provenance_checks_passed": 0,
        "documents_sqlite_provenance_matched": 0,
        "documents_idempotent_reingest_matched": 0,
        "documents_pypdf_page_count_matched": 0,
        "documents_pypdf_matched_labels": 0,
        "documents_pypdfium2_matched_labels": 0,
    }
    dataset_stats: dict[str, dict[str, int]] = {}
    for dataset_name, base, data, _label_file in (
        ("corpus_v1", corpus_dir, corpus_data, "manifest.json"),
        ("golden", golden_dir, golden_data, "labels.json"),
    ):
        structure_issues, structure_stats = _validate_dataset_structure(dataset_name, base, data)
        issues.extend(structure_issues)
        dataset_stats[dataset_name] = structure_stats

    evaluated_documents: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="lexground-r1-eval-") as temp_dir:
        data_dir = Path(temp_dir)
        settings = Settings(environment="test", data_dir=data_dir)
        service = LexGroundService(settings)
        for dataset_name, base, data in (
            ("corpus_v1", corpus_dir, corpus_data),
            ("golden", golden_dir, golden_data),
        ):
            documents = data.get("documents")
            if not isinstance(documents, list):
                continue
            for doc in documents:
                if not isinstance(doc, dict):
                    continue
                evaluated_documents.append(
                    _evaluate_document(
                        dataset_name=dataset_name,
                        base=base,
                        doc=doc,
                        service=service,
                        data_dir=data_dir,
                        stats=stats,
                        discrepancies=discrepancies,
                        issues=issues,
                    )
                )
        db_path = data_dir / DB_FILENAME
        connection = sqlite3.connect(db_path)
        try:
            document_rows = int(connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
            page_rows = int(connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0])
            integrity = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
            journal_mode = str(connection.execute("PRAGMA journal_mode").fetchone()[0])
        finally:
            connection.close()
        stored_files = [path for path in (data_dir / "documents").glob("*") if path.is_file()]
        temp_files = [
            path.name for path in (data_dir / "documents").glob(".tmp-*") if path.exists()
        ]
        documents_expected = int(dataset_stats["corpus_v1"]["documents_declared"]) + int(
            dataset_stats["golden"]["documents_declared"]
        )
        pages_expected = int(dataset_stats["corpus_v1"]["pages_declared"]) + int(
            dataset_stats["golden"]["pages_declared"]
        )
        db_counts_ok = document_rows == documents_expected and page_rows == pages_expected
        stored_count_ok = len(stored_files) == documents_expected
        integrity_ok = integrity == "ok" and journal_mode == "wal"
        permissions_ok = (
            (data_dir.stat().st_mode & 0o777) == 0o700
            and ((data_dir / "documents").stat().st_mode & 0o777) == 0o700
            and (db_path.stat().st_mode & 0o777) == 0o600
        )
        if not db_counts_ok:
            issues.append(
                f"SQLite row counts mismatch: documents={document_rows}, pages={page_rows}"
            )
        if not stored_count_ok:
            issues.append(f"stored PDF file count mismatch: {len(stored_files)}")
        if not integrity_ok:
            issues.append(
                "SQLite integrity/WAL check failed: "
                f"integrity={integrity}, journal_mode={journal_mode}"
            )
        if not permissions_ok:
            issues.append("data/storage permissions are not restrictive")
        if temp_files:
            issues.append(f"temporary storage files left behind: {temp_files}")

    total_documents = stats["documents_ingested"]
    expected_checks = {
        "documents_file_sha256_matched": total_documents,
        "documents_sha256_and_id_matched": total_documents,
        "documents_page_count_matched": total_documents,
        "documents_page_text_matched": total_documents,
        "documents_offsets_matched": total_documents,
        "documents_parser_metadata_matched": total_documents,
        "documents_metadata_matched": total_documents,
        "documents_clauses_valid": total_documents,
        "documents_sqlite_provenance_matched": total_documents,
        "documents_idempotent_reingest_matched": total_documents,
        "documents_pypdf_page_count_matched": total_documents,
        "documents_pypdf_matched_labels": total_documents,
        "documents_pypdfium2_matched_labels": total_documents,
    }
    all_document_checks = all(stats[key] == expected for key, expected in expected_checks.items())
    structure_ok = all(
        dataset_stats[name]["documents_manifest_spans_valid"]
        == dataset_stats[name]["documents_declared"]
        and dataset_stats[name]["documents_clause_spans_valid"]
        == dataset_stats[name]["documents_declared"]
        for name in ("corpus_v1", "golden")
    )
    all_checks_passed = (
        all_document_checks
        and structure_ok
        and not issues
        and not discrepancies
        and db_counts_ok
        and stored_count_ok
        and integrity_ok
        and permissions_ok
    )

    commit, dirty, branch = _git_info()
    report: dict[str, Any] = {
        "schema_version": 1,
        "report": "r1_ingest",
        "command": command or _format_command(corpus_dir, golden_dir, output),
        "generated_at": datetime.now(UTC).isoformat(),
        "git_commit": commit,
        "git_branch": branch,
        "git_dirty": dirty,
        "source_fingerprint": compute_source_fingerprint(corpus_dir, golden_dir),
        "uv_lock_sha256": _sha256_file(ROOT / "uv.lock"),
        "corpus_hash": _tree_hash(corpus_dir),
        "corpus_manifest_sha256": _sha256_file(corpus_dir / "manifest.json"),
        "golden_hash": _tree_hash(golden_dir),
        "golden_labels_sha256": _sha256_file(golden_dir / "labels.json"),
        "datasets": {
            "corpus_v1": {
                "path": "evals/datasets/corpus_v1",
                "corpus_version": corpus_data.get("corpus_version"),
                "seed": corpus_data.get("seed"),
                "hash": _tree_hash(corpus_dir),
                "stats": dataset_stats["corpus_v1"],
            },
            "golden": {
                "path": "evals/datasets/golden",
                "hash": _tree_hash(golden_dir),
                "stats": dataset_stats["golden"],
            },
        },
        "parser_versions": {
            "pypdfium2": _package_version("pypdfium2"),
            "pdfium": str(pdfium.PDFIUM_INFO.version),
            "pypdf": _package_version("pypdf"),
        },
        "runtime": {
            "python": platform.python_version(),
            "platform": sys.platform,
            "machine": platform.machine(),
        },
        "measurements": stats,
        "database": {
            "documents_expected": documents_expected,
            "pages_expected": pages_expected,
            "documents_rows": document_rows,
            "pages_rows": page_rows,
            "stored_pdf_files": len(stored_files),
            "integrity_check": integrity,
            "journal_mode": journal_mode,
            "permissions_ok": permissions_ok,
            "counts_ok": db_counts_ok and stored_count_ok,
        },
        "evaluated_documents": evaluated_documents,
        "discrepancies": discrepancies,
        "issues": issues,
        "all_checks_passed": all_checks_passed,
    }
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    report = run_evaluation(args.corpus, args.golden, args.output)
    measurement = report["measurements"]
    print(
        f"ingestion evaluation: {measurement['documents_ingested']} documents, "
        f"{measurement['pages_ingested']} pages; "
        f"discrepancies={len(report['discrepancies'])} "
        f"issues={len(report['issues'])} "
        f"all_checks_passed={report['all_checks_passed']}"
    )
    print(f"report written to {args.output}")
    return 0 if report["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
