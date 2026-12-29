#!/usr/bin/env python3
"""Run the R2 retrieval evaluation and write a script-generated JSON report.

The evaluator ingests the checked-in synthetic corpus in isolated temporary
data directories, builds the lexical (SQLite FTS5) and/or semantic (local
Ollama embeddings + embedded Qdrant) indexes, runs the same document-scoped
queries and clause-span qrels with top-k=10 for both methods, independently
validates hit provenance and document scope, and records measured results. No
values are hand-edited; rerun the script to regenerate the report. Semantic
runs require an explicitly configured installed local Ollama embedding model,
use loopback-only endpoints and never download models.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import platform
import shlex
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lexground.chunking import (  # noqa: E402
    chunk_document,
    validate_chunks_for_document,
)
from lexground.config import Settings  # noqa: E402
from lexground.embeddings import OllamaEmbeddingProvider  # noqa: E402
from lexground.index.qdrant import QdrantLocalVectorIndex  # noqa: E402
from lexground.index.vector_index import (  # noqa: E402
    COLLECTION_NAME,
    point_id_for_chunk,
)
from lexground.models import IngestedDocument, IngestError  # noqa: E402
from lexground.retrieval_models import (  # noqa: E402
    Chunk,
    ChunkingConfig,
    EmbeddingConfig,
    EmbeddingIdentity,
    IndexState,
    RetrievalError,
    RetrievalResponse,
    sha256_text,
)
from lexground.service import LexGroundService  # noqa: E402
from lexground.storage import DB_FILENAME, QDRANT_DIRNAME  # noqa: E402
from tools.retrieval_metrics import (  # noqa: E402
    RANK_CUTOFF,
    AnswerableQueryMetrics,
    ClauseQrel,
    RetrievedChunk,
    aggregate_answerable,
    evaluate_answerable_query,
    summarize_unanswerable,
)

DEFAULT_CORPUS = ROOT / "evals" / "datasets" / "corpus_v1"
DEFAULT_GOLDEN = ROOT / "evals" / "datasets" / "golden"
DEFAULT_QUERIES_DIR = ROOT / "evals" / "queries"
DEFAULT_OUTPUT = ROOT / "evals" / "reports" / "retrieval" / "r2_retrieval.json"
DATASET_VERSION = "retrieval_v1"
EVAL_TOP_K = RANK_CUTOFF
FINGERPRINT_ALGORITHM = (
    "SHA-256 over concatenated entries sorted by ascending relative POSIX path: "
    "path.encode('utf-8') + b'\\x00' + sha256(file_bytes).hexdigest().encode('ascii') + b'\\n'"
)
TOOLS_EVALUATION_INPUTS = (
    "tools/eval_retrieval.py",
    "tools/gen_retrieval_queries.py",
    "tools/retrieval_metrics.py",
)
SOURCE_FINGERPRINT_FILES = ("pyproject.toml", "uv.lock", *TOOLS_EVALUATION_INPUTS)
SOURCE_FINGERPRINT_EXCLUDES = (
    "evals/reports/** (including the generated retrieval report itself)",
    ".git/**",
    ".env, .env.* (local environment files and secrets, including .env.example; "
    "runtime configuration schema/defaults live in src/lexground/config.py)",
    "data/**, .venv/**, __pycache__/**, .pytest_cache/**, .mypy_cache/**, "
    ".ruff_cache/**, *.sqlite3* (runtime state and caches)",
    "opencode.jsonc, .opencode/** (OpenCode permission configuration unrelated to evaluation)",
    "docs/**, tests/**, .github/** (not runtime/evaluation inputs)",
    "tools/*.py other than the three retrieval evaluation/fixture scripts listed above",
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(_sha256_file(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _relative_label(path: Path, root: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(root.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def compute_source_fingerprint(
    corpus_dir: Path = DEFAULT_CORPUS,
    golden_dir: Path = DEFAULT_GOLDEN,
    queries_dir: Path = DEFAULT_QUERIES_DIR,
    *,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Return the deterministic R2 implementation/fixture source fingerprint.

    The fingerprint excludes the generated report itself, Git metadata, local
    environment files, runtime databases/caches and unrelated configuration.
    """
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
    for directory in (corpus_dir, golden_dir, queries_dir):
        if not directory.is_dir():
            raise FileNotFoundError(f"dataset directory missing for fingerprint: {directory}")
        for path in sorted(p for p in directory.rglob("*") if p.is_file()):
            entries[_relative_label(path, root)] = path
    digest = hashlib.sha256()
    manifest: list[dict[str, Any]] = []
    for label, path in sorted(entries.items()):
        data = path.read_bytes()
        file_sha = _sha256_bytes(data)
        manifest.append({"path": label, "sha256": file_sha, "size_bytes": len(data)})
        digest.update(label.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(file_sha.encode("ascii"))
        digest.update(b"\n")
    return {
        "algorithm": FINGERPRINT_ALGORITHM,
        "ordering": "ascending relative POSIX path string sort",
        "include_rules": [
            "src/lexground/**/*.py",
            "pyproject.toml",
            "uv.lock",
            *TOOLS_EVALUATION_INPUTS,
            f"{_relative_label(corpus_dir, root)}/**",
            f"{_relative_label(golden_dir, root)}/**",
            f"{_relative_label(queries_dir, root)}/**",
        ],
        "exclude_rules": list(SOURCE_FINGERPRINT_EXCLUDES),
        "file_count": len(manifest),
        "fingerprint": digest.hexdigest(),
        "files": manifest,
    }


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


@dataclass(frozen=True)
class SourceDocument:
    """One checked-in source fixture document with its manifest provenance."""

    fixture_id: str
    doc_id: str
    source: str
    contract_type: str
    pdf_path: Path
    page_texts: tuple[str, ...]


@dataclass(frozen=True)
class BenchmarkData:
    """Validated retrieved-benchmark queries, qrels and source mapping."""

    manifest: dict[str, Any]
    queries: tuple[dict[str, Any], ...]
    qrels_by_query: dict[str, tuple[ClauseQrel, ...]]
    qrel_records_by_query: dict[str, tuple[dict[str, Any], ...]]
    documents_by_fixture: dict[str, SourceDocument]
    documents_by_doc_id: dict[str, SourceDocument]
    issues: tuple[str, ...]


def _load_json_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object in {_display_path(path)}")
    return data


def _load_jsonl_objects(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError(f"expected a JSON object at {_display_path(path)}:{line_no}")
        records.append(data)
    return records


def _load_source_documents(
    corpus_dir: Path, golden_dir: Path
) -> tuple[
    dict[str, SourceDocument],
    dict[str, SourceDocument],
    dict[tuple[str, str], dict[str, Any]],
    dict[str, dict[str, Any]],
    list[str],
]:
    issues: list[str] = []
    clause_spans: dict[tuple[str, str], dict[str, Any]] = {}
    doc_entries: dict[str, dict[str, Any]] = {}
    by_fixture: dict[str, SourceDocument] = {}
    by_doc_id: dict[str, SourceDocument] = {}
    for source_name, base_dir, label_filename in (
        ("corpus_v1", corpus_dir, "manifest.json"),
        ("golden", golden_dir, "labels.json"),
    ):
        data = _load_json_object(base_dir / label_filename)
        documents = data.get("documents")
        if not isinstance(documents, list):
            issues.append(f"{source_name}: documents must be a list")
            continue
        for doc in documents:
            if not isinstance(doc, dict):
                issues.append(f"{source_name}: document entry is not an object")
                continue
            fixture_id = str(doc.get("fixture_id", ""))
            doc_id = str(doc.get("doc_id", ""))
            filename = str(doc.get("filename", ""))
            pages = doc.get("pages")
            clauses = doc.get("clauses")
            if not isinstance(pages, list) or not isinstance(clauses, list):
                issues.append(f"{source_name}/{fixture_id}: pages/clauses must be lists")
                continue
            page_texts = tuple(
                str(page.get("text", "")) for page in pages if isinstance(page, dict)
            )
            if len(page_texts) != len(pages):
                issues.append(f"{source_name}/{fixture_id}: page entry is not an object")
            pdf_path = base_dir / filename
            if not pdf_path.is_file():
                issues.append(f"{source_name}/{fixture_id}: PDF file missing: {filename}")
            if fixture_id in by_fixture or doc_id in by_doc_id:
                issues.append(f"{source_name}/{fixture_id}: duplicate fixture or doc id")
                continue
            contract_type = str(doc.get("contract_type", ""))
            source_doc = SourceDocument(
                fixture_id=fixture_id,
                doc_id=doc_id,
                source=source_name,
                contract_type=contract_type,
                pdf_path=pdf_path,
                page_texts=page_texts,
            )
            by_fixture[fixture_id] = source_doc
            by_doc_id[doc_id] = source_doc
            doc_entries[fixture_id] = doc
            for clause in clauses:
                if not isinstance(clause, dict):
                    issues.append(f"{source_name}/{fixture_id}: clause entry is not an object")
                    continue
                clause_id = str(clause.get("clause_id", ""))
                if not clause_id:
                    issues.append(f"{source_name}/{fixture_id}: empty clause id")
                    continue
                clause_spans[(doc_id, clause_id)] = {
                    "fixture_id": fixture_id,
                    "doc_id": doc_id,
                    "page_no": clause.get("page_no"),
                    "page_char_start": clause.get("char_start"),
                    "page_char_end": clause.get("char_end"),
                    "category": str(clause.get("category", "")),
                }
    return by_fixture, by_doc_id, clause_spans, doc_entries, issues


def load_benchmark(
    corpus_dir: Path = DEFAULT_CORPUS,
    golden_dir: Path = DEFAULT_GOLDEN,
    queries_dir: Path = DEFAULT_QUERIES_DIR,
) -> BenchmarkData:
    """Load and independently validate queries, qrels and source spans."""
    manifest = _load_json_object(queries_dir / f"{DATASET_VERSION}_manifest.json")
    issues: list[str] = []
    if manifest.get("dataset") != DATASET_VERSION:
        issues.append(f"manifest dataset must be {DATASET_VERSION}")
    files = manifest.get("files")
    file_sha = manifest.get("file_sha256")
    if not isinstance(files, dict) or not isinstance(file_sha, dict):
        raise ValueError("retrieval manifest is missing files/file_sha256 maps")
    queries_path = queries_dir / str(files.get("queries", ""))
    qrels_path = queries_dir / str(files.get("qrels", ""))
    for key, path in (("queries", queries_path), ("qrels", qrels_path)):
        if not path.is_file():
            raise FileNotFoundError(f"retrieval dataset file missing: {path}")
        if file_sha.get(key) != _sha256_file(path):
            issues.append(f"manifest sha256 mismatch for {key} file")

    (
        by_fixture,
        by_doc_id,
        clause_spans,
        _doc_entries,
        source_issues,
    ) = _load_source_documents(corpus_dir, golden_dir)
    issues.extend(source_issues)

    manifest_docs = manifest.get("documents")
    manifest_split_by_fixture: dict[str, str] = {}
    if not isinstance(manifest_docs, list):
        issues.append("manifest documents must be a list")
    else:
        for entry in manifest_docs:
            if not isinstance(entry, dict):
                issues.append("manifest document entry is not an object")
                continue
            fixture_id = str(entry.get("fixture_id", ""))
            doc_id = str(entry.get("doc_id", ""))
            split = str(entry.get("split", ""))
            source_doc = by_fixture.get(fixture_id)
            if source_doc is None:
                issues.append(f"manifest references unknown fixture: {fixture_id}")
                continue
            if source_doc.doc_id != doc_id:
                issues.append(f"manifest doc_id mismatch for fixture {fixture_id}")
            if source_doc.contract_type != entry.get("contract_type"):
                issues.append(f"manifest contract_type mismatch for fixture {fixture_id}")
            if source_doc.source != entry.get("source"):
                issues.append(f"manifest source mismatch for fixture {fixture_id}")
            if split not in ("dev", "held_out"):
                issues.append(f"manifest split invalid for fixture {fixture_id}: {split}")
            manifest_split_by_fixture[fixture_id] = split
    if set(manifest_split_by_fixture) != set(by_fixture):
        issues.append("manifest documents do not cover the 17 source fixtures exactly once")

    query_records = _load_jsonl_objects(queries_path)
    qrel_records = _load_jsonl_objects(qrels_path)
    queries: list[dict[str, Any]] = []
    seen_query_ids: set[str] = set()
    seen_doc_queries: set[tuple[str, str]] = set()
    query_by_id: dict[str, dict[str, Any]] = {}
    for record in query_records:
        query_id = str(record.get("query_id", ""))
        fixture_id = str(record.get("fixture_id", ""))
        doc_id = str(record.get("doc_id", ""))
        text = record.get("query")
        style = str(record.get("style", ""))
        split = str(record.get("split", ""))
        answerable = record.get("answerable")
        source_doc = by_fixture.get(fixture_id)
        if record.get("schema_version") != 1 or record.get("dataset") != DATASET_VERSION:
            issues.append(f"{query_id}: schema_version/dataset mismatch")
        if not query_id or query_id in seen_query_ids:
            issues.append(f"duplicate or empty query_id: {query_id!r}")
            continue
        if source_doc is None or source_doc.doc_id != doc_id:
            issues.append(f"{query_id}: fixture/doc_id does not match source fixtures")
            continue
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            issues.append(f"{query_id}: query text invalid")
            continue
        if record.get("source") != source_doc.source:
            issues.append(f"{query_id}: source mismatch")
        if record.get("contract_type") != source_doc.contract_type:
            issues.append(f"{query_id}: contract_type mismatch")
        if split not in ("dev", "held_out") or manifest_split_by_fixture.get(fixture_id) != split:
            issues.append(f"{query_id}: query split does not match manifest split")
        if not isinstance(answerable, bool):
            issues.append(f"{query_id}: answerable must be boolean")
            continue
        if style == "unanswerable" and answerable:
            issues.append(f"{query_id}: unanswerable style cannot be answerable")
        if style != "unanswerable" and not answerable:
            issues.append(f"{query_id}: only the unanswerable style may be unanswerable")
        duplicate_key = (doc_id, text.lower())
        if duplicate_key in seen_doc_queries:
            issues.append(f"{query_id}: duplicate query text within document scope")
        seen_doc_queries.add(duplicate_key)
        targets = record.get("target_clause_ids")
        if not isinstance(targets, list) or any(not isinstance(item, str) for item in targets):
            issues.append(f"{query_id}: target_clause_ids must be a list of strings")
            continue
        if answerable and not targets:
            issues.append(f"{query_id}: answerable query has no target clauses")
        if not answerable and targets:
            issues.append(f"{query_id}: unanswerable query must not list target clauses")
        for clause_id in targets:
            clause = clause_spans.get((doc_id, clause_id))
            if clause is None:
                issues.append(f"{query_id}: target clause {clause_id} not in target document")
            elif clause["fixture_id"] != fixture_id:
                issues.append(f"{query_id}: target clause fixture mismatch")
            elif not isinstance(clause["page_no"], int) or clause["page_no"] < 1:
                issues.append(f"{query_id}: invalid target clause page")
        if style == "multi_passage":
            target_pages: set[Any] = set()
            for clause_id in targets:
                clause = clause_spans.get((doc_id, clause_id))
                if clause is not None:
                    target_pages.add(clause["page_no"])
            if len(targets) < 2 or len(target_pages) < 2:
                issues.append(f"{query_id}: multi_passage needs two target pages")
        seen_query_ids.add(query_id)
        queries.append(record)
        query_by_id[query_id] = record

    qrels_by_query: dict[str, list[ClauseQrel]] = defaultdict(list)
    qrel_records_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in qrel_records:
        query_id = str(record.get("query_id", ""))
        clause_id = str(record.get("clause_id", ""))
        doc_id = str(record.get("doc_id", ""))
        fixture_id = str(record.get("fixture_id", ""))
        page_no = record.get("page_no")
        start = record.get("page_char_start")
        end = record.get("page_char_end")
        grade = record.get("grade")
        query = query_by_id.get(query_id)
        if query is None:
            issues.append(f"qrel references unknown query: {query_id}")
            continue
        if record.get("schema_version") != 1 or record.get("dataset") != DATASET_VERSION:
            issues.append(f"{query_id}/{clause_id}: schema_version/dataset mismatch")
        if doc_id != query.get("doc_id") or fixture_id != query.get("fixture_id"):
            issues.append(f"{query_id}/{clause_id}: qrel doc/fixture mismatch")
            continue
        source_doc = by_doc_id.get(doc_id)
        if source_doc is None:
            issues.append(f"{query_id}/{clause_id}: qrel document missing from sources")
            continue
        clause = clause_spans.get((doc_id, clause_id))
        if clause is None:
            issues.append(f"{query_id}/{clause_id}: qrel clause missing from source manifest")
            continue
        if (
            page_no != clause["page_no"]
            or start != clause["page_char_start"]
            or end != clause["page_char_end"]
            or record.get("category") != clause["category"]
        ):
            issues.append(f"{query_id}/{clause_id}: qrel span does not match source clause span")
            continue
        if (
            isinstance(page_no, bool)
            or not isinstance(page_no, int)
            or not 1 <= page_no <= len(source_doc.page_texts)
            or isinstance(start, bool)
            or isinstance(end, bool)
            or not isinstance(start, int)
            or not isinstance(end, int)
            or not 0 <= start < end <= len(source_doc.page_texts[page_no - 1])
            or not source_doc.page_texts[page_no - 1][start:end].strip()
        ):
            issues.append(f"{query_id}/{clause_id}: qrel span invalid in source page text")
            continue
        if isinstance(grade, bool) or grade not in (0, 1, 2):
            issues.append(f"{query_id}/{clause_id}: qrel grade must be 0, 1 or 2")
            continue
        qrels_by_query[query_id].append(
            ClauseQrel(
                clause_id=clause_id,
                page_no=page_no,
                page_char_start=start,
                page_char_end=end,
                grade=grade,
            )
        )
        qrel_records_by_query[query_id].append(record)

    for query in queries:
        query_id = str(query["query_id"])
        answerable = bool(query["answerable"])
        qrels = qrels_by_query.get(query_id, [])
        targets = qrels_by_query.get(query_id, [])
        if answerable:
            if not any(qrel.grade == 2 for qrel in qrels):
                issues.append(f"{query_id}: answerable query lacks a grade-2 qrel")
            target_ids = list(query.get("target_clause_ids", []))
            labelled_targets = sorted(qrel.clause_id for qrel in targets if qrel.grade == 2)
            if sorted(target_ids) != labelled_targets:
                issues.append(f"{query_id}: grade-2 qrels do not match target_clause_ids")
            if query.get("style") == "multi_passage":
                pages = {qrel.page_no for qrel in qrels if qrel.grade == 2}
                if len(pages) < 2:
                    issues.append(f"{query_id}: multi_passage grade-2 qrels not on two pages")
        elif qrels:
            issues.append(f"{query_id}: unanswerable query must have no qrels")

    counts = manifest.get("counts")
    if isinstance(counts, dict):
        actual_by_split: dict[str, int] = defaultdict(int)
        actual_by_style: dict[str, int] = defaultdict(int)
        actual_answerability = {"answerable": 0, "unanswerable": 0}
        for query in queries:
            actual_by_split[str(query["split"])] += 1
            actual_by_style[str(query["style"])] += 1
            key = "answerable" if query["answerable"] else "unanswerable"
            actual_answerability[key] += 1
        if counts.get("queries_total") != len(queries):
            issues.append("manifest query count mismatch")
        if counts.get("queries_by_split") != dict(actual_by_split):
            issues.append("manifest split counts mismatch")
        if counts.get("queries_by_style") != dict(actual_by_style):
            issues.append("manifest style counts mismatch")
        if counts.get("answerability") != actual_answerability:
            issues.append("manifest answerability counts mismatch")
        grade_counts = {"0": 0, "1": 0, "2": 0}
        for records in qrel_records_by_query.values():
            for record in records:
                grade_counts[str(record["grade"])] += 1
        if counts.get("qrels_by_grade") != grade_counts:
            issues.append("manifest qrel grade counts mismatch")
        if counts.get("qrels_total") != sum(len(items) for items in qrel_records_by_query.values()):
            issues.append("manifest qrel count mismatch")
    else:
        issues.append("manifest counts missing")

    return BenchmarkData(
        manifest=manifest,
        queries=tuple(queries),
        qrels_by_query={key: tuple(value) for key, value in qrels_by_query.items()},
        qrel_records_by_query={key: tuple(value) for key, value in qrel_records_by_query.items()},
        documents_by_fixture=by_fixture,
        documents_by_doc_id=by_doc_id,
        issues=tuple(issues),
    )


def _directory_size(root: Path) -> dict[str, int]:
    if not root.exists():
        return {"bytes": 0, "files": 0}
    files = [path for path in root.rglob("*") if path.is_file()]
    return {"bytes": sum(path.stat().st_size for path in files), "files": len(files)}


def _file_size(path: Path) -> int | None:
    return path.stat().st_size if path.is_file() else None


def _latency_summary(values: Sequence[float]) -> dict[str, float | int]:
    if not values:
        return {"count": 0, "mean": 0.0, "median": 0.0, "p95": 0.0, "max": 0.0}
    ordered = sorted(values)
    p95_index = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return {
        "count": len(ordered),
        "mean": statistics.fmean(ordered),
        "median": statistics.median(ordered),
        "p95": ordered[p95_index],
        "max": ordered[-1],
    }


@dataclass(frozen=True)
class HitAudit:
    """Independent post-retrieval scope and provenance audit counts."""

    cross_doc_leaks: int
    provenance_failures: int
    duplicate_hit_chunks: int
    contract_failures: int
    problem_codes: tuple[str, ...]


def audit_response(
    response: RetrievalResponse,
    *,
    method: str,
    requested_doc_id: str,
    expected_top_k: int,
    document: IngestedDocument,
    expected_chunks: Sequence[Any],
    expected_model: str | None = None,
    expected_digest: str | None = None,
) -> HitAudit:
    """Independently re-check response provenance against source and chunker."""
    codes: list[str] = []
    contract_failures = 0
    if response.doc_id != requested_doc_id:
        contract_failures += 1
        codes.append("response_doc_id_mismatch")
    if response.method != method:
        contract_failures += 1
        codes.append("response_method_mismatch")
    if response.top_k != expected_top_k:
        contract_failures += 1
        codes.append("response_top_k_mismatch")
    if method == "semantic":
        if response.embedding_model != expected_model or response.model_digest != expected_digest:
            contract_failures += 1
            codes.append("response_identity_mismatch")
        if response.score_kind != "cosine_similarity":
            contract_failures += 1
            codes.append("response_score_kind_mismatch")
    else:
        if response.embedding_model is not None or response.model_digest is not None:
            contract_failures += 1
            codes.append("response_identity_mismatch")
        if response.score_kind != "bm25_negated":
            contract_failures += 1
            codes.append("response_score_kind_mismatch")

    expected_by_id = {chunk.chunk_id: chunk for chunk in expected_chunks}
    expected_fields = (
        "chunk_id",
        "doc_id",
        "page_no",
        "page_char_start",
        "page_char_end",
        "char_start",
        "char_end",
        "sha256",
        "text",
    )
    seen_chunk_ids: set[str] = set()
    cross_doc_leaks = 0
    provenance_failures = 0
    duplicate_hit_chunks = 0
    pages = document.pages
    document_text = document.text
    for hit in response.hits:
        if hit.doc_id != requested_doc_id:
            cross_doc_leaks += 1
            codes.append("cross_doc_leak")
        if hit.chunk_id in seen_chunk_ids:
            duplicate_hit_chunks += 1
            provenance_failures += 1
            codes.append("duplicate_hit_chunk")
        seen_chunk_ids.add(hit.chunk_id)
        expected = expected_by_id.get(hit.chunk_id)
        if expected is None:
            provenance_failures += 1
            codes.append("unknown_chunk")
        elif any(getattr(hit, field) != getattr(expected, field) for field in expected_fields):
            provenance_failures += 1
            codes.append("chunk_payload_mismatch")
        if not 1 <= hit.page_no <= len(pages):
            provenance_failures += 1
            codes.append("page_out_of_range")
        else:
            page_text = pages[hit.page_no - 1].text
            if (
                not 0 <= hit.page_char_start < hit.page_char_end <= len(page_text)
                or page_text[hit.page_char_start : hit.page_char_end] != hit.text
            ):
                provenance_failures += 1
                codes.append("page_span_slice_mismatch")
        if (
            not 0 <= hit.char_start < hit.char_end <= len(document_text)
            or document_text[hit.char_start : hit.char_end] != hit.text
        ):
            provenance_failures += 1
            codes.append("document_span_slice_mismatch")
        if sha256_text(hit.text) != hit.sha256:
            provenance_failures += 1
            codes.append("hit_hash_mismatch")
    return HitAudit(
        cross_doc_leaks=cross_doc_leaks,
        provenance_failures=provenance_failures,
        duplicate_hit_chunks=duplicate_hit_chunks,
        contract_failures=contract_failures,
        problem_codes=tuple(sorted(set(codes))),
    )


def _security_summary(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    returns = sum(int(record["returned_hits"]) for record in records)
    leaks = sum(int(record["cross_doc_leaks"]) for record in records)
    return {
        "queries": len(records),
        "returns_total": returns,
        "cross_doc_leaks": leaks,
        "cross_doc_leak_rate": (leaks / returns) if returns else 0.0,
        "queries_with_cross_doc_leak": sum(
            1 for record in records if int(record["cross_doc_leaks"]) > 0
        ),
        "provenance_failures": sum(int(record["provenance_failures"]) for record in records),
        "queries_with_provenance_failure": sum(
            1 for record in records if int(record["provenance_failures"]) > 0
        ),
        "duplicate_hit_chunks": sum(int(record["duplicate_hit_chunks"]) for record in records),
        "response_contract_failures": sum(
            int(record["response_contract_failures"]) for record in records
        ),
        "retrieval_errors": sum(1 for record in records if record["error_code"] is not None),
    }


def _run_queries(
    *,
    method: str,
    benchmark: BenchmarkData,
    service: LexGroundService,
    documents_by_doc_id: dict[str, IngestedDocument],
    expected_chunks_by_doc: dict[str, list[Any]],
    splits: Sequence[str],
    top_k: int,
    expected_model: str | None,
    expected_digest: str | None,
    issues: list[str],
) -> tuple[list[dict[str, Any]], dict[str, AnswerableQueryMetrics]]:
    records: list[dict[str, Any]] = []
    metrics_by_query: dict[str, AnswerableQueryMetrics] = {}
    for query in benchmark.queries:
        split = str(query["split"])
        if split not in splits:
            continue
        query_id = str(query["query_id"])
        fixture_id = str(query["fixture_id"])
        doc_id = str(query["doc_id"])
        answerable = bool(query["answerable"])
        document = documents_by_doc_id.get(doc_id)
        expected_chunks = expected_chunks_by_doc.get(doc_id, [])
        response: RetrievalResponse | None = None
        error_code: str | None = None
        started = time.perf_counter()
        if document is None:
            error_code = "document_not_ingested"
        else:
            try:
                response = service.retrieve(
                    doc_id,
                    str(query["query"]),
                    top_k=top_k,
                    method=method,
                )
            except RetrievalError as exc:
                error_code = exc.code.value
        elapsed = time.perf_counter() - started
        if error_code is not None:
            issues.append(f"{method}/{query_id}: retrieval_error:{error_code}")
        audit = HitAudit(0, 0, 0, 0, ())
        if response is not None and document is not None:
            audit = audit_response(
                response,
                method=method,
                requested_doc_id=doc_id,
                expected_top_k=top_k,
                document=document,
                expected_chunks=expected_chunks,
                expected_model=expected_model,
                expected_digest=expected_digest,
            )
            if audit.cross_doc_leaks:
                issues.append(f"{method}/{query_id}: cross_doc_leak")
            if audit.provenance_failures:
                issues.append(
                    f"{method}/{query_id}: provenance_failure:" + ",".join(audit.problem_codes)
                )
            if audit.contract_failures:
                issues.append(f"{method}/{query_id}: response_contract_failure")
        hits = response.hits if response is not None else []
        retrieved_chunks = [
            RetrievedChunk(
                rank=hit.rank,
                chunk_id=hit.chunk_id,
                doc_id=hit.doc_id,
                page_no=hit.page_no,
                page_char_start=hit.page_char_start,
                page_char_end=hit.page_char_end,
            )
            for hit in hits
        ]
        record: dict[str, Any] = {
            "query_id": query_id,
            "fixture_id": fixture_id,
            "doc_id": doc_id,
            "split": split,
            "style": str(query["style"]),
            "answerable": answerable,
            "returned_hits": len(hits),
            "latency_seconds": elapsed,
            "error_code": error_code,
            "cross_doc_leaks": audit.cross_doc_leaks,
            "provenance_failures": audit.provenance_failures,
            "duplicate_hit_chunks": audit.duplicate_hit_chunks,
            "response_contract_failures": audit.contract_failures,
            "problem_codes": list(audit.problem_codes),
            "top_hits": [
                {
                    "rank": hit.rank,
                    "chunk_id": hit.chunk_id,
                    "page_no": hit.page_no,
                    "page_char_start": hit.page_char_start,
                    "page_char_end": hit.page_char_end,
                    "score": hit.score,
                }
                for hit in hits
            ],
        }
        if answerable:
            qrels = benchmark.qrels_by_query.get(query_id, ())
            metrics = evaluate_answerable_query(retrieved_chunks, qrels, top_k=top_k)
            metrics_by_query[query_id] = metrics
            record.update(
                {
                    "targets_total": metrics.targets_total,
                    "targets_found_at_10": metrics.targets_found_at_10,
                    "first_target_rank": metrics.first_target_rank,
                    "top_grade": metrics.top_grade,
                    "recall_at_1": metrics.recall_at_1,
                    "recall_at_3": metrics.recall_at_3,
                    "recall_at_5": metrics.recall_at_5,
                    "recall_at_10": metrics.recall_at_10,
                    "mrr_at_10": metrics.mrr_at_10,
                    "ndcg_at_10": metrics.ndcg_at_10,
                    "page_hit_at_5": metrics.page_hit_at_5,
                }
            )
        records.append(record)
    return records, metrics_by_query


def _summarize_queries(
    records: Sequence[dict[str, Any]],
    metrics_by_query: dict[str, AnswerableQueryMetrics],
    splits: Sequence[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    split_summaries: dict[str, Any] = {}
    for split in splits:
        split_records = [record for record in records if record["split"] == split]
        answerable_metrics = [
            metrics_by_query[str(record["query_id"])]
            for record in split_records
            if record["answerable"]
        ]
        by_style: dict[str, Any] = {}
        styles = sorted({str(record["style"]) for record in split_records if record["answerable"]})
        for style in styles:
            style_metrics = [
                metrics_by_query[str(record["query_id"])]
                for record in split_records
                if record["answerable"] and record["style"] == style
            ]
            by_style[style] = aggregate_answerable(style_metrics)
        unanswerable_counts = [
            int(record["returned_hits"]) for record in split_records if not record["answerable"]
        ]
        split_summaries[split] = {
            "answerable": (
                aggregate_answerable(answerable_metrics) if answerable_metrics else {"queries": 0}
            ),
            "by_style": by_style,
            "unanswerable": summarize_unanswerable(unanswerable_counts),
            "security": _security_summary(split_records),
            "latency_seconds": _latency_summary(
                [float(record["latency_seconds"]) for record in split_records]
            ),
        }
    all_answerable_metrics = [
        metrics_by_query[str(record["query_id"])] for record in records if record["answerable"]
    ]
    combined: dict[str, Any] = {
        "answerable": (
            aggregate_answerable(all_answerable_metrics)
            if all_answerable_metrics
            else {"queries": 0}
        ),
        "unanswerable": summarize_unanswerable(
            [int(record["returned_hits"]) for record in records if not record["answerable"]]
        ),
        "security": _security_summary(records),
        "latency_seconds": _latency_summary(
            [float(record["latency_seconds"]) for record in records]
        ),
    }
    return split_summaries, combined


def _failure_examples(
    records: Sequence[dict[str, Any]],
    benchmark: BenchmarkData,
    *,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Return deterministic examples of answerable queries missing a target."""
    candidates = [
        record
        for record in records
        if record["answerable"]
        and (float(record["recall_at_5"]) < 1.0 or float(record["ndcg_at_10"]) < 1.0)
    ]
    candidates.sort(
        key=lambda record: (
            float(record["recall_at_5"]),
            float(record["recall_at_10"]),
            float(record["ndcg_at_10"]),
            float(record["mrr_at_10"]),
            str(record["query_id"]),
        )
    )
    examples: list[dict[str, Any]] = []
    for record in candidates[:limit]:
        query_id = str(record["query_id"])
        target_clauses = [
            {
                "clause_id": str(qrel["clause_id"]),
                "page_no": qrel["page_no"],
                "page_char_start": qrel["page_char_start"],
                "page_char_end": qrel["page_char_end"],
            }
            for qrel in benchmark.qrel_records_by_query.get(query_id, ())
            if qrel.get("grade") == 2
        ]
        top_hits = [
            {
                "rank": hit["rank"],
                "chunk_id": hit["chunk_id"],
                "page_no": hit["page_no"],
                "score": hit["score"],
            }
            for hit in record["top_hits"][:3]
        ]
        examples.append(
            {
                "query_id": query_id,
                "fixture_id": record["fixture_id"],
                "doc_id": record["doc_id"],
                "split": record["split"],
                "style": record["style"],
                "error_code": record["error_code"],
                "targets_total": record["targets_total"],
                "targets_found_at_10": record["targets_found_at_10"],
                "first_target_rank": record["first_target_rank"],
                "recall_at_5": record["recall_at_5"],
                "mrr_at_10": record["mrr_at_10"],
                "ndcg_at_10": record["ndcg_at_10"],
                "target_clauses": target_clauses,
                "top_hits": top_hits,
            }
        )
    return examples


def _run_lexical(
    *,
    benchmark: BenchmarkData,
    service: LexGroundService,
    settings: Settings,
    scoped_doc_ids: Sequence[str],
    documents_by_doc_id: dict[str, IngestedDocument],
    expected_chunks_by_doc: dict[str, list[Chunk]],
    splits: Sequence[str],
    top_k: int,
    issues: list[str],
) -> dict[str, Any]:
    setup_errors: list[dict[str, str]] = []
    per_doc_durations: dict[str, float] = {}
    for doc_id in sorted(scoped_doc_ids):
        started = time.perf_counter()
        try:
            service.retrieve(doc_id, "agreement", top_k=1, method="lexical")
        except RetrievalError as exc:
            setup_errors.append({"doc_id": doc_id, "code": exc.code.value})
            issues.append(f"lexical/{doc_id}: setup_error:{exc.code.value}")
        per_doc_durations[doc_id] = time.perf_counter() - started
    sqlite_path = settings.data_dir / DB_FILENAME
    records, metrics_by_query = _run_queries(
        method="lexical",
        benchmark=benchmark,
        service=service,
        documents_by_doc_id=documents_by_doc_id,
        expected_chunks_by_doc=expected_chunks_by_doc,
        splits=splits,
        top_k=top_k,
        expected_model=None,
        expected_digest=None,
        issues=issues,
    )
    split_summaries, combined = _summarize_queries(records, metrics_by_query, splits)
    return {
        "status": "measured",
        "setup": {
            "warmup_query": "agreement",
            "docs_prepared": len(scoped_doc_ids) - len(setup_errors),
            "total_duration_seconds": sum(per_doc_durations.values()),
            "per_doc_duration_seconds": per_doc_durations,
            "errors": setup_errors,
        },
        "indexing": {
            "method": "sqlite_fts5_ensure_chunks",
            "storage": {
                "sqlite_bytes": _file_size(sqlite_path),
                "qdrant_bytes": None,
            },
        },
        "splits": split_summaries,
        "combined": combined,
        "failure_examples": _failure_examples(records, benchmark),
        "missed_answerable_at_5": sum(
            1 for record in records if record["answerable"] and float(record["recall_at_5"]) < 1.0
        ),
        "missed_answerable_at_10": sum(
            1 for record in records if record["answerable"] and float(record["recall_at_10"]) < 1.0
        ),
        "rank_1_misses": sum(
            1 for record in records if record["answerable"] and record["first_target_rank"] != 1
        ),
        "per_query": records,
    }


def _verify_semantic_points(
    *,
    data_dir: Path,
    scoped_doc_ids: Sequence[str],
    expected_chunks_by_doc: dict[str, list[Chunk]],
    expected_dimensions: int,
) -> dict[str, Any]:
    qdrant_path = data_dir / QDRANT_DIRNAME
    expected_total = sum(len(expected_chunks_by_doc.get(doc_id, [])) for doc_id in scoped_doc_ids)
    result: dict[str, Any] = {
        "docs_checked": 0,
        "collection_dimensions": None,
        "dimensions_match": False,
        "expected_total_points": expected_total,
        "actual_total_points": None,
        "duplicate_point_errors": 0,
        "point_set_mismatches": 0,
        "errors": [],
    }
    errors: list[str] = result["errors"]
    try:
        index = QdrantLocalVectorIndex(path=qdrant_path, collection_name=COLLECTION_NAME)
    except RetrievalError as exc:
        errors.append(f"open_error:{exc.code.value}")
        return result
    try:
        try:
            dimensions = index.collection_dimensions()
            result["collection_dimensions"] = dimensions
            result["dimensions_match"] = dimensions == expected_dimensions
            result["actual_total_points"] = index.count_all()
        except RetrievalError as exc:
            errors.append(f"collection_check_error:{exc.code.value}")
            return result
        if not result["dimensions_match"]:
            errors.append("collection_dimensions_mismatch")
        if result["actual_total_points"] != expected_total:
            errors.append(
                f"total_point_count_mismatch:{result['actual_total_points']}:{expected_total}"
            )
        for doc_id in sorted(scoped_doc_ids):
            expected_ids = {
                point_id_for_chunk(chunk.chunk_id)
                for chunk in expected_chunks_by_doc.get(doc_id, [])
            }
            try:
                count = index.count_document(doc_id)
                actual_ids = index.document_point_ids(doc_id)
            except RetrievalError as exc:
                if "duplicate" in exc.message.lower():
                    result["duplicate_point_errors"] = int(result["duplicate_point_errors"]) + 1
                errors.append(f"{doc_id}:point_ids_error:{exc.code.value}")
                continue
            result["docs_checked"] = int(result["docs_checked"]) + 1
            if actual_ids != expected_ids or count != len(expected_ids):
                result["point_set_mismatches"] = int(result["point_set_mismatches"]) + 1
                errors.append(f"{doc_id}:point_set_mismatch")
    finally:
        index.close()
    return result


def _run_semantic(
    *,
    benchmark: BenchmarkData,
    service: LexGroundService,
    settings: Settings,
    scoped_doc_ids: Sequence[str],
    documents_by_doc_id: dict[str, IngestedDocument],
    expected_chunks_by_doc: dict[str, list[Chunk]],
    splits: Sequence[str],
    top_k: int,
    issues: list[str],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    model = settings.embedding_model
    if model is None:
        reason = "embedding_model_not_configured"
        issues.append(f"semantic: not_measured:{reason}")
        return {
            "status": "not_measured",
            "reason": reason,
            "metrics": "not_measured",
        }, None
    provider = OllamaEmbeddingProvider(
        host=settings.ollama_host,
        model=model,
        timeout_seconds=settings.embedding_timeout_seconds,
        max_batch_size=settings.embedding_batch_size,
    )
    try:
        identity: EmbeddingIdentity = provider.identity()
    except RetrievalError as exc:
        issues.append(f"semantic: not_measured:{exc.code.value}")
        return {
            "status": "not_measured",
            "reason": exc.code.value,
            "metrics": "not_measured",
        }, None
    finally:
        provider.close()
    embedding_config = EmbeddingConfig.from_identity(
        identity,
        document_prefix=settings.embedding_document_prefix,
        query_prefix=settings.embedding_query_prefix,
    )
    embedding_info: dict[str, Any] = {
        "provider": embedding_config.provider,
        "model": embedding_config.model,
        "model_digest": embedding_config.model_digest,
        "dimensions": embedding_config.dimensions,
        "document_prefix": embedding_config.document_prefix,
        "query_prefix": embedding_config.query_prefix,
        "truncate": embedding_config.truncate,
        "config_fingerprint": embedding_config.config_fingerprint,
        "batch_size": settings.embedding_batch_size,
        "timeout_seconds": settings.embedding_timeout_seconds,
        "host": settings.ollama_host,
    }

    indexing_errors: list[dict[str, str]] = []
    per_doc_durations: dict[str, float] = {}
    statuses: dict[str, Any] = {}
    for doc_id in sorted(scoped_doc_ids):
        started = time.perf_counter()
        status: Any = None
        try:
            status = service.index_document(doc_id)
        except RetrievalError as exc:
            indexing_errors.append({"doc_id": doc_id, "code": exc.code.value})
            issues.append(f"semantic/{doc_id}: index_error:{exc.code.value}")
        per_doc_durations[doc_id] = time.perf_counter() - started
        if status is None:
            continue
        statuses[doc_id] = status
        expected_count = len(expected_chunks_by_doc.get(doc_id, []))
        if (
            status.state != IndexState.READY
            or not status.ready
            or status.chunk_count != expected_count
            or status.point_count != expected_count
            or status.embedding_model != identity.model
            or status.model_digest != identity.model_digest
            or status.dimensions != identity.dimensions
        ):
            indexing_errors.append({"doc_id": doc_id, "code": "index_status_mismatch"})
            issues.append(f"semantic/{doc_id}: index_status_mismatch")

    repeated_errors: list[dict[str, str]] = []
    repeated_durations: dict[str, float] = {}
    counts_identical = True
    for doc_id in sorted(scoped_doc_ids):
        started = time.perf_counter()
        try:
            repeated = service.index_document(doc_id)
        except RetrievalError as exc:
            repeated_errors.append({"doc_id": doc_id, "code": exc.code.value})
            issues.append(f"semantic/{doc_id}: repeated_index_error:{exc.code.value}")
            counts_identical = False
            repeated_durations[doc_id] = time.perf_counter() - started
            continue
        repeated_durations[doc_id] = time.perf_counter() - started
        original = statuses.get(doc_id)
        expected_count = len(expected_chunks_by_doc.get(doc_id, []))
        if (
            repeated.state != IndexState.READY
            or not repeated.ready
            or repeated.chunk_count != expected_count
            or repeated.point_count != expected_count
            or (
                original is not None
                and (
                    original.chunk_count != repeated.chunk_count
                    or original.point_count != repeated.point_count
                )
            )
        ):
            repeated_errors.append({"doc_id": doc_id, "code": "repeated_index_mismatch"})
            issues.append(f"semantic/{doc_id}: repeated_index_mismatch")
            counts_identical = False

    verification = _verify_semantic_points(
        data_dir=settings.data_dir,
        scoped_doc_ids=scoped_doc_ids,
        expected_chunks_by_doc=expected_chunks_by_doc,
        expected_dimensions=identity.dimensions,
    )
    if int(verification["duplicate_point_errors"]) != 0:
        issues.append("semantic: duplicate_point_ids_detected")
    for error in verification["errors"]:
        issues.append(f"semantic: verification:{error}")

    records, metrics_by_query = _run_queries(
        method="semantic",
        benchmark=benchmark,
        service=service,
        documents_by_doc_id=documents_by_doc_id,
        expected_chunks_by_doc=expected_chunks_by_doc,
        splits=splits,
        top_k=top_k,
        expected_model=identity.model,
        expected_digest=identity.model_digest,
        issues=issues,
    )
    split_summaries, combined = _summarize_queries(records, metrics_by_query, splits)
    sqlite_bytes = _file_size(settings.data_dir / DB_FILENAME)
    qdrant_storage = _directory_size(settings.data_dir / QDRANT_DIRNAME)
    report: dict[str, Any] = {
        "status": "measured",
        "embedding": embedding_info,
        "indexing": {
            "method": "ollama_local_embedding_plus_embedded_qdrant",
            "docs_ready": sum(
                1
                for status in statuses.values()
                if status.state == IndexState.READY and status.ready
            ),
            "docs_in_scope": len(scoped_doc_ids),
            "total_duration_seconds": sum(per_doc_durations.values()),
            "per_doc_duration_seconds": per_doc_durations,
            "errors": indexing_errors,
            "repeated_indexing": {
                "docs_reindexed": len(repeated_durations),
                "total_duration_seconds": sum(repeated_durations.values()),
                "per_doc_duration_seconds": repeated_durations,
                "counts_identical": counts_identical,
                "errors": repeated_errors,
            },
            "verification": verification,
            "storage": {
                "sqlite_bytes": sqlite_bytes,
                "qdrant_bytes": qdrant_storage["bytes"],
                "qdrant_files": qdrant_storage["files"],
                "total_bytes": ((sqlite_bytes or 0) + int(qdrant_storage["bytes"])),
            },
        },
        "splits": split_summaries,
        "combined": combined,
        "failure_examples": _failure_examples(records, benchmark),
        "missed_answerable_at_5": sum(
            1 for record in records if record["answerable"] and float(record["recall_at_5"]) < 1.0
        ),
        "missed_answerable_at_10": sum(
            1 for record in records if record["answerable"] and float(record["recall_at_10"]) < 1.0
        ),
        "rank_1_misses": sum(
            1 for record in records if record["answerable"] and record["first_target_rank"] != 1
        ),
        "per_query": records,
    }
    return report, embedding_info


def _security_clean(security: dict[str, Any]) -> bool:
    keys = (
        "cross_doc_leaks",
        "provenance_failures",
        "duplicate_hit_chunks",
        "response_contract_failures",
        "retrieval_errors",
    )
    return all(int(security.get(key, 0)) == 0 for key in keys)


def _format_command(
    *,
    corpus_dir: Path,
    golden_dir: Path,
    queries_dir: Path,
    output: Path | None,
    splits: Sequence[str],
    methods: Sequence[str],
    embedding_model: str | None,
    document_prefix: str,
    query_prefix: str,
    chunk_max_chars: int,
    chunk_overlap_chars: int,
    top_k: int,
    ollama_host: str,
    embedding_batch_size: int,
    embedding_timeout_seconds: float,
) -> str:
    parts = [
        "uv",
        "run",
        "python",
        "tools/eval_retrieval.py",
        "--corpus",
        _display_path(corpus_dir),
        "--golden",
        _display_path(golden_dir),
        "--queries-dir",
        _display_path(queries_dir),
        "--splits",
        ",".join(splits),
        "--methods",
        ",".join(methods),
        "--top-k",
        str(top_k),
        "--chunk-max-chars",
        str(chunk_max_chars),
        "--chunk-overlap-chars",
        str(chunk_overlap_chars),
        "--ollama-host",
        ollama_host,
        "--embedding-batch-size",
        str(embedding_batch_size),
        "--embedding-timeout-seconds",
        str(embedding_timeout_seconds),
    ]
    if embedding_model is not None:
        parts.extend(["--embedding-model", embedding_model])
    if document_prefix:
        parts.extend(["--document-prefix", document_prefix])
    if query_prefix:
        parts.extend(["--query-prefix", query_prefix])
    if output is not None:
        parts.extend(["--output", _display_path(output)])
    return shlex.join(parts)


def run_evaluation(
    corpus_dir: Path = DEFAULT_CORPUS,
    golden_dir: Path = DEFAULT_GOLDEN,
    queries_dir: Path = DEFAULT_QUERIES_DIR,
    output: Path | None = DEFAULT_OUTPUT,
    *,
    splits: Sequence[str] = ("dev", "held_out"),
    methods: Sequence[str] = ("lexical", "semantic"),
    embedding_model: str | None = None,
    document_prefix: str = "",
    query_prefix: str = "",
    chunk_max_chars: int = 500,
    chunk_overlap_chars: int = 80,
    top_k: int = EVAL_TOP_K,
    ollama_host: str = "http://127.0.0.1:11434",
    embedding_batch_size: int = 16,
    embedding_timeout_seconds: float = 30.0,
    command: str | None = None,
) -> dict[str, Any]:
    """Execute the retrieval evaluation and return (optionally write) its report."""
    selected_splits = tuple(splits)
    if (
        not selected_splits
        or len(set(selected_splits)) != len(selected_splits)
        or any(split not in ("dev", "held_out") for split in selected_splits)
    ):
        raise ValueError("splits must be unique values from 'dev' and 'held_out'")
    selected_methods = tuple(methods)
    if (
        not selected_methods
        or len(set(selected_methods)) != len(selected_methods)
        or any(method not in ("lexical", "semantic") for method in selected_methods)
    ):
        raise ValueError("methods must be unique values from 'lexical' and 'semantic'")
    if not 10 <= top_k <= 50:
        raise ValueError("top_k must be between 10 and 50 for the benchmark metrics")

    benchmark = load_benchmark(corpus_dir, golden_dir, queries_dir)
    benchmark_issue_count = len(benchmark.issues)
    issues: list[str] = list(benchmark.issues)
    expected_queries = sum(
        1 for query in benchmark.queries if str(query["split"]) in selected_splits
    )

    manifest_docs = benchmark.manifest.get("documents")
    split_by_fixture: dict[str, str] = {}
    if isinstance(manifest_docs, list):
        for entry in manifest_docs:
            if isinstance(entry, dict):
                split_by_fixture[str(entry.get("fixture_id", ""))] = str(entry.get("split", ""))

    with tempfile.TemporaryDirectory(prefix="lexground-r2-eval-") as temp_dir:
        data_dir = Path(temp_dir) / "data"
        settings = Settings(
            environment="test",
            data_dir=data_dir,
            ollama_host=ollama_host,
            embedding_model=embedding_model,
            embedding_document_prefix=document_prefix,
            embedding_query_prefix=query_prefix,
            embedding_batch_size=embedding_batch_size,
            embedding_timeout_seconds=embedding_timeout_seconds,
            chunk_max_chars=chunk_max_chars,
            chunk_overlap_chars=chunk_overlap_chars,
        )
        chunking_config = ChunkingConfig(
            max_chars=settings.chunk_max_chars,
            overlap_chars=settings.chunk_overlap_chars,
        )
        service = LexGroundService(settings)
        documents_by_doc_id: dict[str, IngestedDocument] = {}
        expected_chunks_by_doc: dict[str, list[Chunk]] = {}
        scoped_doc_ids: list[str] = []

        for fixture_id in sorted(benchmark.documents_by_fixture):
            if split_by_fixture.get(fixture_id) not in selected_splits:
                continue
            source_doc = benchmark.documents_by_fixture[fixture_id]
            try:
                document = service.ingest_file(source_doc.pdf_path)
            except IngestError as exc:
                issues.append(f"ingest/{fixture_id}: {exc.code.value}")
                continue
            if document.doc_id != source_doc.doc_id:
                issues.append(f"ingest/{fixture_id}: doc_id_mismatch")
            chunks = chunk_document(document, chunking_config)
            try:
                validate_chunks_for_document(document, chunks, chunking_config)
            except RetrievalError as exc:
                issues.append(f"chunking/{fixture_id}: {exc.code.value}")
            if not chunks:
                issues.append(f"chunking/{fixture_id}: no_chunks")
            documents_by_doc_id[document.doc_id] = document
            expected_chunks_by_doc[document.doc_id] = chunks
            scoped_doc_ids.append(document.doc_id)

        lexical_requested = "lexical" in selected_methods
        semantic_requested = "semantic" in selected_methods
        if lexical_requested:
            lexical_report = _run_lexical(
                benchmark=benchmark,
                service=service,
                settings=settings,
                scoped_doc_ids=scoped_doc_ids,
                documents_by_doc_id=documents_by_doc_id,
                expected_chunks_by_doc=expected_chunks_by_doc,
                splits=selected_splits,
                top_k=top_k,
                issues=issues,
            )
        else:
            lexical_report = {
                "status": "not_measured",
                "reason": "method_not_selected",
                "metrics": "not_measured",
            }
        if semantic_requested:
            semantic_report, embedding_info = _run_semantic(
                benchmark=benchmark,
                service=service,
                settings=settings,
                scoped_doc_ids=scoped_doc_ids,
                documents_by_doc_id=documents_by_doc_id,
                expected_chunks_by_doc=expected_chunks_by_doc,
                splits=selected_splits,
                top_k=top_k,
                issues=issues,
            )
        else:
            semantic_report = {
                "status": "not_measured",
                "reason": "method_not_selected",
                "metrics": "not_measured",
            }
            embedding_info = None

    def lexical_passed(report: dict[str, Any]) -> bool:
        if report.get("status") != "measured":
            return False
        if report["setup"]["errors"]:
            return False
        if len(report["per_query"]) != expected_queries:
            return False
        return _security_clean(report["combined"]["security"])

    def semantic_passed(report: dict[str, Any]) -> bool:
        if report.get("status") != "measured":
            return False
        indexing = report["indexing"]
        if indexing["errors"]:
            return False
        if indexing["docs_ready"] != indexing["docs_in_scope"]:
            return False
        repeated = indexing["repeated_indexing"]
        if repeated["errors"] or not repeated["counts_identical"]:
            return False
        verification = indexing["verification"]
        if (
            verification["errors"]
            or int(verification["duplicate_point_errors"]) != 0
            or int(verification["point_set_mismatches"]) != 0
            or not verification["dimensions_match"]
            or verification["actual_total_points"] != verification["expected_total_points"]
        ):
            return False
        if len(report["per_query"]) != expected_queries:
            return False
        return _security_clean(report["combined"]["security"])

    checks: dict[str, Any] = {
        "benchmark_dataset_valid": benchmark_issue_count == 0,
        "execution_issues_empty": len(issues) == benchmark_issue_count,
        "lexical_requested": lexical_requested,
        "semantic_requested": semantic_requested,
        "lexical_passed": lexical_passed(lexical_report) if lexical_requested else True,
        "semantic_passed": semantic_passed(semantic_report) if semantic_requested else True,
    }
    all_checks_passed = bool(
        checks["benchmark_dataset_valid"]
        and checks["execution_issues_empty"]
        and checks["lexical_passed"]
        and checks["semantic_passed"]
    )
    checks["all_requested_checks_passed"] = all_checks_passed

    evaluated_documents: list[dict[str, Any]] = []
    for doc_id in sorted(documents_by_doc_id):
        source_doc_info = benchmark.documents_by_doc_id.get(doc_id)
        document = documents_by_doc_id[doc_id]
        evaluated_documents.append(
            {
                "fixture_id": (source_doc_info.fixture_id if source_doc_info is not None else None),
                "doc_id": doc_id,
                "source": source_doc_info.source if source_doc_info is not None else None,
                "contract_type": (
                    source_doc_info.contract_type if source_doc_info is not None else None
                ),
                "split": (
                    split_by_fixture.get(source_doc_info.fixture_id)
                    if source_doc_info is not None
                    else None
                ),
                "page_count": document.page_count,
                "chunk_count": len(expected_chunks_by_doc.get(doc_id, [])),
            }
        )

    manifest_files = benchmark.manifest.get("files", {})
    queries_sha = (
        _sha256_file(queries_dir / str(manifest_files["queries"]))
        if isinstance(manifest_files, dict) and "queries" in manifest_files
        else None
    )
    qrels_sha = (
        _sha256_file(queries_dir / str(manifest_files["qrels"]))
        if isinstance(manifest_files, dict) and "qrels" in manifest_files
        else None
    )
    commit, dirty, branch = _git_info()
    report: dict[str, Any] = {
        "schema_version": 1,
        "report": "r2_retrieval",
        "command": command
        or _format_command(
            corpus_dir=corpus_dir,
            golden_dir=golden_dir,
            queries_dir=queries_dir,
            output=output,
            splits=selected_splits,
            methods=selected_methods,
            embedding_model=embedding_model,
            document_prefix=document_prefix,
            query_prefix=query_prefix,
            chunk_max_chars=chunk_max_chars,
            chunk_overlap_chars=chunk_overlap_chars,
            top_k=top_k,
            ollama_host=ollama_host,
            embedding_batch_size=embedding_batch_size,
            embedding_timeout_seconds=embedding_timeout_seconds,
        ),
        "generated_at": datetime.now(UTC).isoformat(),
        "git_commit": commit,
        "git_branch": branch,
        "git_dirty": dirty,
        "uv_lock_sha256": _sha256_file(ROOT / "uv.lock"),
        "source_fingerprint": compute_source_fingerprint(corpus_dir, golden_dir, queries_dir),
        "runtime": {
            "python": platform.python_version(),
            "platform": sys.platform,
            "machine": platform.machine(),
            "packages": {
                "pydantic": _package_version("pydantic"),
                "qdrant-client": _package_version("qdrant-client"),
                "httpx": _package_version("httpx"),
                "pypdfium2": _package_version("pypdfium2"),
            },
        },
        "datasets": {
            "corpus_v1": {
                "path": _display_path(corpus_dir),
                "tree_hash": _tree_hash(corpus_dir),
                "manifest_sha256": _sha256_file(corpus_dir / "manifest.json"),
                "document_count": sum(
                    1
                    for doc in benchmark.documents_by_fixture.values()
                    if doc.source == "corpus_v1"
                ),
            },
            "golden": {
                "path": _display_path(golden_dir),
                "tree_hash": _tree_hash(golden_dir),
                "labels_sha256": _sha256_file(golden_dir / "labels.json"),
                "document_count": sum(
                    1 for doc in benchmark.documents_by_fixture.values() if doc.source == "golden"
                ),
            },
            "queries": {
                "path": _display_path(queries_dir),
                "dataset": DATASET_VERSION,
                "manifest_sha256": _sha256_file(queries_dir / f"{DATASET_VERSION}_manifest.json"),
                "tree_hash": _tree_hash(queries_dir),
                "queries_sha256": queries_sha,
                "qrels_sha256": qrels_sha,
                "counts": benchmark.manifest.get("counts"),
                "splits": benchmark.manifest.get("splits"),
                "authorship": benchmark.manifest.get("authorship"),
                "limitations": benchmark.manifest.get("limitations"),
            },
        },
        "config": {
            "evaluated_splits": list(selected_splits),
            "methods_requested": list(selected_methods),
            "top_k": top_k,
            "chunking": {
                "algorithm_version": chunking_config.algorithm_version,
                "max_chars": chunking_config.max_chars,
                "overlap_chars": chunking_config.overlap_chars,
                "config_fingerprint": chunking_config.config_fingerprint,
            },
            "embedding": embedding_info,
            "ollama_host": ollama_host,
            "score_interpretation": (
                "Semantic scores are cosine similarities; lexical scores are negated "
                "SQLite FTS5 bm25 values. Neither is a calibrated probability."
            ),
        },
        "methodology": {
            "qrel_to_chunk_mapping": (
                "Source-clause qrels map to retrieved chunks by same page_no and "
                "strict character-span overlap; each clause counts once at the rank "
                "of the first overlapping chunk."
            ),
            "metrics": {
                "answerable_only": [
                    "Recall@1/3/5/10 over grade-2 target clauses",
                    "MRR@10 (first hit overlapping any grade-2 target)",
                    "nDCG@10 with graded gain 2^grade-1 (grade 1 supporting, "
                    "grade 2 target; grade 0 distractors add no gain)",
                    "page-hit@5: fraction of distinct grade-2 target pages in top 5",
                ],
                "unanswerable": (
                    "Reported separately as returned-hit counts only; R2 has no "
                    "abstention mechanism and makes no abstention-quality claim."
                ),
                "security": (
                    "Cross-document leaks, provenance failures, duplicate hit chunks, "
                    "response-contract failures and retrieval errors are counted over "
                    "all returned results; integrity gates require zero."
                ),
            },
            "ranking_protocol": (
                "Both methods run in one isolated temporary data directory over the "
                "same documents, chunking config, queries, qrels and top_k=10. "
                "Lexical uses SQLite FTS5 BM25; semantic uses loopback Ollama "
                "embeddings and embedded Qdrant with document-scoped filters plus "
                "independent post-retrieval allowlist/provenance validation."
            ),
            "split_protocol": (
                "Dev and held_out splits are document-disjoint. Configuration and "
                "evaluation code were frozen before the final held_out evaluation; "
                "held_out results are reported once without tuning."
            ),
            "limitations": [
                "Tiny synthetic benchmark (17 template-based documents, 80 authored "
                "queries); results do not establish real-world legal retrieval "
                "performance.",
                "Single authored annotation pass without a second human reviewer or "
                "inter-annotator agreement.",
                "Held-out split is document-disjoint but shares synthetic contract "
                "templates with dev.",
                "Semantic retrieval latency includes per-call provider and embedded-"
                "index opening through the service facade.",
                "R2 retrieval has no abstention mechanism; unanswerable queries are "
                "descriptive only.",
            ],
        },
        "evaluated_documents": evaluated_documents,
        "methods": {
            "lexical": lexical_report,
            "semantic": semantic_report,
        },
        "checks": checks,
        "issues": issues,
        "all_requested_checks_passed": all_checks_passed,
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
    parser.add_argument("--queries-dir", type=Path, default=DEFAULT_QUERIES_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--splits", default="dev,held_out")
    parser.add_argument("--methods", default="lexical,semantic")
    parser.add_argument("--embedding-model", default=None)
    parser.add_argument("--document-prefix", default="")
    parser.add_argument("--query-prefix", default="")
    parser.add_argument("--chunk-max-chars", type=int, default=500)
    parser.add_argument("--chunk-overlap-chars", type=int, default=80)
    parser.add_argument("--top-k", type=int, default=EVAL_TOP_K)
    parser.add_argument("--ollama-host", default="http://127.0.0.1:11434")
    parser.add_argument("--embedding-batch-size", type=int, default=16)
    parser.add_argument("--embedding-timeout-seconds", type=float, default=30.0)
    args = parser.parse_args(argv)
    if args.top_k < 10:
        parser.error("--top-k must be at least 10 for the benchmark metrics")
    splits = tuple(part.strip() for part in str(args.splits).split(",") if part.strip())
    methods = tuple(part.strip() for part in str(args.methods).split(",") if part.strip())
    command = _format_command(
        corpus_dir=args.corpus,
        golden_dir=args.golden,
        queries_dir=args.queries_dir,
        output=args.output,
        splits=splits,
        methods=methods,
        embedding_model=args.embedding_model,
        document_prefix=str(args.document_prefix),
        query_prefix=str(args.query_prefix),
        chunk_max_chars=int(args.chunk_max_chars),
        chunk_overlap_chars=int(args.chunk_overlap_chars),
        top_k=int(args.top_k),
        ollama_host=str(args.ollama_host),
        embedding_batch_size=int(args.embedding_batch_size),
        embedding_timeout_seconds=float(args.embedding_timeout_seconds),
    )
    report = run_evaluation(
        args.corpus,
        args.golden,
        args.queries_dir,
        args.output,
        splits=splits,
        methods=methods,
        embedding_model=args.embedding_model,
        document_prefix=str(args.document_prefix),
        query_prefix=str(args.query_prefix),
        chunk_max_chars=int(args.chunk_max_chars),
        chunk_overlap_chars=int(args.chunk_overlap_chars),
        top_k=int(args.top_k),
        ollama_host=str(args.ollama_host),
        embedding_batch_size=int(args.embedding_batch_size),
        embedding_timeout_seconds=float(args.embedding_timeout_seconds),
        command=command,
    )
    print(
        f"retrieval evaluation: splits={','.join(splits)} "
        f"methods={','.join(methods)} "
        f"all_requested_checks_passed={report['all_requested_checks_passed']}"
    )
    for method in methods:
        section = report["methods"][method]
        if section.get("status") != "measured":
            print(f"{method}: not_measured reason={section.get('reason')}")
            continue
        combined = section["combined"]["answerable"]
        security = section["combined"]["security"]
        print(
            f"{method}: answerable_queries={combined.get('queries', 0)} "
            f"recall@5={float(combined.get('recall_at_5', 0.0)):.4f} "
            f"mrr@10={float(combined.get('mrr_at_10', 0.0)):.4f} "
            f"ndcg@10={float(combined.get('ndcg_at_10', 0.0)):.4f} "
            f"cross_doc_leaks={security['cross_doc_leaks']} "
            f"provenance_failures={security['provenance_failures']}"
        )
    if args.output is not None:
        print(f"report written to {args.output}")
    return 0 if report["all_requested_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
