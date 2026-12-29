"""Offline tests for the R2 retrieval benchmark dataset and evaluator."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from tools.eval_retrieval import (
    DATASET_VERSION,
    DEFAULT_QUERIES_DIR,
    _tree_hash,
    compute_source_fingerprint,
    load_benchmark,
    run_evaluation,
)

ROOT = Path(__file__).resolve().parent.parent


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rewrite_jsonl(path: Path, mutate: Any) -> None:
    records = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    mutate(records)
    path.write_text(
        "".join(json.dumps(record, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )


def test_checked_in_benchmark_dataset_is_valid_and_versioned() -> None:
    benchmark = load_benchmark()
    assert benchmark.issues == ()
    assert len(benchmark.queries) == 80
    assert len(benchmark.documents_by_fixture) == 17
    assert len(benchmark.documents_by_doc_id) == 17
    split_counts = {"dev": 0, "held_out": 0}
    style_counts: dict[str, int] = {}
    answerable = 0
    unanswerable = 0
    for query in benchmark.queries:
        split_counts[str(query["split"])] += 1
        style_counts[str(query["style"])] = style_counts.get(str(query["style"]), 0) + 1
        if query["answerable"]:
            answerable += 1
            qrels = benchmark.qrels_by_query[str(query["query_id"])]
            assert any(qrel.grade == 2 for qrel in qrels)
        else:
            unanswerable += 1
            assert query["style"] == "unanswerable"
            assert str(query["query_id"]) not in benchmark.qrels_by_query
    assert split_counts == {"dev": 40, "held_out": 40}
    assert answerable == 73
    assert unanswerable == 7
    required_styles = {
        "exact_term",
        "paraphrase",
        "defined_term",
        "similar_clause",
        "date_money_notice",
        "negation_exception",
        "multi_passage",
        "unanswerable",
    }
    assert set(style_counts) == required_styles
    assert all(count >= 7 for count in style_counts.values())
    qrel_records = [
        record for records in benchmark.qrel_records_by_query.values() for record in records
    ]
    assert len(qrel_records) == 136
    for record in qrel_records:
        assert "chunk_id" not in record
        assert "chunk_config" not in record
        assert record["page_char_start"] < record["page_char_end"]
    # Multi-passage queries target clauses on distinct pages.
    for query in benchmark.queries:
        if query["style"] == "multi_passage":
            qrels = benchmark.qrels_by_query[str(query["query_id"])]
            target_pages = {qrel.page_no for qrel in qrels if qrel.grade == 2}
            assert len(target_pages) >= 2


def test_checked_in_query_files_match_manifest_hashes() -> None:
    manifest_path = DEFAULT_QUERIES_DIR / f"{DATASET_VERSION}_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["dataset"] == "retrieval_v1"
    assert manifest["counts"]["queries_total"] == 80
    assert manifest["counts"]["qrels_total"] == 136
    assert manifest["file_sha256"]["queries"] == _sha256_file(
        DEFAULT_QUERIES_DIR / manifest["files"]["queries"]
    )
    assert manifest["file_sha256"]["qrels"] == _sha256_file(
        DEFAULT_QUERIES_DIR / manifest["files"]["qrels"]
    )


def test_tampered_retrieval_qrel_span_is_detected(tmp_path: Path) -> None:
    queries_dir = tmp_path / "queries"
    shutil.copytree(DEFAULT_QUERIES_DIR, queries_dir)
    qrels_path = queries_dir / "retrieval_v1_qrels.jsonl"
    manifest_path = queries_dir / "retrieval_v1_manifest.json"

    def mutate(records: list[dict[str, Any]]) -> None:
        records[0]["page_char_end"] = int(records[0]["page_char_end"]) + 1

    _rewrite_jsonl(qrels_path, mutate)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["file_sha256"]["qrels"] = _sha256_file(qrels_path)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    benchmark = load_benchmark(queries_dir=queries_dir)
    assert any("does not match source clause span" in issue for issue in benchmark.issues)


def test_tampered_retrieval_dataset_counts_are_detected(tmp_path: Path) -> None:
    queries_dir = tmp_path / "queries"
    shutil.copytree(DEFAULT_QUERIES_DIR, queries_dir)
    manifest_path = queries_dir / "retrieval_v1_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["counts"]["queries_total"] = 79
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    benchmark = load_benchmark(queries_dir=queries_dir)
    assert "manifest query count mismatch" in benchmark.issues


def test_tampered_queries_file_hash_is_detected(tmp_path: Path) -> None:
    queries_dir = tmp_path / "queries"
    shutil.copytree(DEFAULT_QUERIES_DIR, queries_dir)
    queries_path = queries_dir / "retrieval_v1.jsonl"
    queries_path.write_text(queries_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    benchmark = load_benchmark(queries_dir=queries_dir)
    assert "manifest sha256 mismatch for queries file" in benchmark.issues


def test_source_fingerprint_is_deterministic_and_excludes_generated_reports(
    tmp_path: Path,
) -> None:
    root = tmp_path
    (root / "src" / "lexground").mkdir(parents=True)
    (root / "src" / "lexground" / "retrieve.py").write_text("A\n", encoding="utf-8")
    (root / "tools").mkdir()
    for name in (
        "eval_retrieval.py",
        "gen_retrieval_queries.py",
        "retrieval_metrics.py",
    ):
        (root / "tools" / name).write_text(f"# {name}\n", encoding="utf-8")
    (root / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (root / "uv.lock").write_text("lock\n", encoding="utf-8")
    corpus = root / "evals" / "datasets" / "corpus_v1"
    golden = root / "evals" / "datasets" / "golden"
    queries = root / "evals" / "queries"
    for base, names in (
        (corpus, ("manifest.json", "a.pdf")),
        (golden, ("labels.json", "b.pdf")),
        (queries, ("retrieval_v1.jsonl", "retrieval_v1_qrels.jsonl")),
    ):
        base.mkdir(parents=True)
        for name in names:
            (base / name).write_text(name, encoding="utf-8")
    report_path = root / "evals" / "reports" / "retrieval" / "r2_retrieval.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text("{}", encoding="utf-8")
    (root / "opencode.jsonc").write_text("{}", encoding="utf-8")
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "note.md").write_text("doc", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_x.py").write_text("test", encoding="utf-8")
    (root / "data").mkdir()
    (root / "data" / "lexground.sqlite3").write_text("db", encoding="utf-8")

    first = compute_source_fingerprint(corpus, golden, queries, root=root)
    second = compute_source_fingerprint(corpus, golden, queries, root=root)
    assert first == second
    assert first["file_count"] == len(first["files"])
    paths = {entry["path"] for entry in first["files"]}
    assert paths == {
        "pyproject.toml",
        "uv.lock",
        "src/lexground/retrieve.py",
        "tools/eval_retrieval.py",
        "tools/gen_retrieval_queries.py",
        "tools/retrieval_metrics.py",
        "evals/datasets/corpus_v1/a.pdf",
        "evals/datasets/corpus_v1/manifest.json",
        "evals/datasets/golden/b.pdf",
        "evals/datasets/golden/labels.json",
        "evals/queries/retrieval_v1.jsonl",
        "evals/queries/retrieval_v1_qrels.jsonl",
    }
    report_path.write_text('{"tampered": true}', encoding="utf-8")
    (root / "opencode.jsonc").write_text('{"changed": true}', encoding="utf-8")
    (root / ".env").write_text("SECRET=2\n", encoding="utf-8")
    unchanged = compute_source_fingerprint(corpus, golden, queries, root=root)
    assert unchanged["fingerprint"] == first["fingerprint"]
    (root / "src" / "lexground" / "retrieve.py").write_text("B\n", encoding="utf-8")
    changed = compute_source_fingerprint(corpus, golden, queries, root=root)
    assert changed["fingerprint"] != first["fingerprint"]


def test_run_evaluation_lexical_dev_offline_writes_checks_passing_report(
    tmp_path: Path,
) -> None:
    output = tmp_path / "r2_lexical_dev.json"
    report = run_evaluation(
        splits=("dev",),
        methods=("lexical",),
        output=output,
    )
    assert output.is_file()
    assert json.loads(output.read_text(encoding="utf-8")) == report
    assert report["report"] == "r2_retrieval"
    assert report["config"]["evaluated_splits"] == ["dev"]
    assert report["config"]["embedding"] is None
    assert report["all_requested_checks_passed"] is True
    assert report["all_checks_passed"] is True
    assert report["issues"] == []
    assert report["checks"]["lexical_passed"] is True
    assert report["checks"]["semantic_requested"] is False
    assert report["methods"]["semantic"]["status"] == "not_measured"
    assert report["methods"]["semantic"]["reason"] == "method_not_selected"
    lexical = report["methods"]["lexical"]
    assert lexical["status"] == "measured"
    assert len(lexical["per_query"]) == 40
    assert lexical["combined"]["answerable"]["queries"] == 37
    assert lexical["combined"]["unanswerable"]["queries"] == 3
    security = lexical["combined"]["security"]
    assert security["cross_doc_leaks"] == 0
    assert security["cross_doc_leak_rate"] == 0.0
    assert security["provenance_failures"] == 0
    assert security["duplicate_hit_chunks"] == 0
    assert security["retrieval_errors"] == 0
    assert lexical["setup"]["errors"] == []
    assert lexical["setup"]["docs_prepared"] == 9
    assert lexical["setup"]["total_duration_seconds"] > 0.0
    assert lexical["indexing"]["storage"]["sqlite_bytes"] > 0
    assert lexical["missed_answerable_at_5"] >= 0
    for query_record in lexical["per_query"]:
        assert query_record["cross_doc_leaks"] == 0
        assert query_record["provenance_failures"] == 0
        assert query_record["latency_seconds"] > 0.0
        if query_record["answerable"]:
            assert 0.0 <= query_record["recall_at_5"] <= 1.0
            assert 0.0 <= query_record["ndcg_at_10"] <= 1.0
            assert "chunk_id" in query_record["top_hits"][0] or query_record["top_hits"] == []
            assert all(hit["chunk_id"] for hit in query_record["top_hits"])
    source = report["source_fingerprint"]
    assert source["file_count"] == len(source["files"])
    assert source["files"] == sorted(source["files"], key=lambda entry: entry["path"])
    paths = [entry["path"] for entry in source["files"]]
    assert any(path.startswith("evals/queries/") for path in paths)
    assert "tools/eval_retrieval.py" in paths
    assert not any(path.startswith("evals/reports/") for path in paths)
    assert report["datasets"]["queries"]["counts"]["queries_total"] == 80
    assert report["datasets"]["queries"]["queries_sha256"] == _sha256_file(
        DEFAULT_QUERIES_DIR / "retrieval_v1.jsonl"
    )
    evaluated_by_fixture = {
        document["fixture_id"]: document for document in report["evaluated_documents"]
    }
    assert len(evaluated_by_fixture) == 9
    assert all(document["split"] == "dev" for document in evaluated_by_fixture.values())
    assert "r2q_005" in {record["query_id"] for record in lexical["per_query"]}


def test_run_evaluation_semantic_without_model_reports_not_measured() -> None:
    report = run_evaluation(
        splits=("dev",),
        methods=("semantic",),
        embedding_model=None,
        output=None,
    )
    assert report["all_requested_checks_passed"] is False
    assert report["methods"]["lexical"]["status"] == "not_measured"
    semantic = report["methods"]["semantic"]
    assert semantic["status"] == "not_measured"
    assert semantic["reason"] == "embedding_model_not_configured"
    assert semantic["metrics"] == "not_measured"
    assert "semantic: not_measured:embedding_model_not_configured" in report["issues"]
    assert report["checks"]["semantic_passed"] is False
    assert report["checks"]["execution_issues_empty"] is False


def test_run_evaluation_validates_requested_splits_methods_and_top_k() -> None:
    for kwargs in (
        {"splits": ()},
        {"splits": ("dev", "dev")},
        {"splits": ("test",)},
        {"methods": ()},
        {"methods": ("hybrid",)},
        {"top_k": 5},
    ):
        with pytest.raises(ValueError):
            run_evaluation(output=None, **kwargs)


def test_checked_in_report_paths_are_outside_source_fingerprint() -> None:
    source = compute_source_fingerprint(
        ROOT / "evals/datasets/corpus_v1", ROOT / "evals/datasets/golden", DEFAULT_QUERIES_DIR
    )
    paths = {entry["path"] for entry in source["files"]}
    assert "src/lexground/service.py" in paths
    assert "src/lexground/index/qdrant.py" in paths
    assert not any(path.startswith("evals/reports/") for path in paths)
    assert "tools/eval_ingest.py" not in paths


FROZEN_R2_REPORT_SHA256 = "037b5f9874e90266956f123f6485b94ce8bf8bea811002ad7efdbe5939c51728"
FROZEN_R2_SOURCE_FINGERPRINT = "fe9bc220a244b11317199670b576a91779b8d96e62350b1b5bef84e594019a03"
FROZEN_R2_SOURCE_FILE_COUNT = 43
FROZEN_R2_UV_LOCK_SHA256 = "37a1069c4d1606c360076821979025fe7b242dc1fe37898096a7d90e55962967"
FROZEN_R2_BASE_COMMIT = "d26a82f96fc50efc1a53d59f78c3b4c441a838c3"
FROZEN_R2_APPLICATION_COMMIT = "0dd738b5877ce46f8077b6fa4ee2cf6875c946ca"
FROZEN_R2_DATASET_TREE_HASHES = {
    "evals/datasets/corpus_v1": (
        "672ba4aa531d174ec74ffb0b6d48e7f9e2d0a5a3b035760f439693a5ba91c74d"
    ),
    "evals/datasets/golden": ("434e9b45836aef836ca42ac9a69b04fa08d9c93bbe183e70d1ba104905910e5c"),
    "evals/queries": "19f16fd7fb3c2ba970b80c6af4e1514dc4f9c8dc5cb8c37f29f4bcfa00dea70b",
}
FROZEN_R2_DATASET_FILE_HASHES = {
    "evals/datasets/corpus_v1/manifest.json": (
        "180cf5e97a88c0eea72607bacaf5942d397e77f191590f4ed6e5942dba80df03"
    ),
    "evals/datasets/golden/labels.json": (
        "7ad52095958a3c93a22fba0857cbd93b0a92a0cf09e6cf333a65b24657332a21"
    ),
    "evals/queries/retrieval_v1.jsonl": (
        "9f6277c43e5dab66b63824b5e1b58f4dc0b859c18bbd90510e7794583ffd2d28"
    ),
    "evals/queries/retrieval_v1_qrels.jsonl": (
        "478db2a99b8a6a4930aee08c25bc01313fd7fa0fd66652089a1f21b02d212048"
    ),
    "evals/queries/retrieval_v1_manifest.json": (
        "be416056720319a85b5c4b2128494b9f63eb5e6c1df2fdbe69a40d9d6c51b4fe"
    ),
}


def _git_blob_sha256(commit: str, path: str) -> str | None:
    result = subprocess.run(
        ["git", "show", f"{commit}:{path}"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return hashlib.sha256(result.stdout).hexdigest()


def test_checked_in_report_is_frozen_historical_r2_evidence() -> None:
    # The R2 report is frozen historical evidence generated before R3 existed.
    # R3 changes source/tools/lockfile inputs, so the live tree fingerprint
    # intentionally differs; pin the recorded R2 report, verify its manifest
    # against committed R2 Git blobs and check the R1/R2 datasets are unchanged.
    report_path = ROOT / "evals" / "reports" / "retrieval" / "r2_retrieval.json"
    assert _sha256_file(report_path) == FROZEN_R2_REPORT_SHA256
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["report"] == "r2_retrieval"
    assert report["source_fingerprint"]["fingerprint"] == FROZEN_R2_SOURCE_FINGERPRINT
    assert report["source_fingerprint"]["file_count"] == FROZEN_R2_SOURCE_FILE_COUNT
    files = report["source_fingerprint"]["files"]
    assert len(files) == FROZEN_R2_SOURCE_FILE_COUNT
    assert [entry["path"] for entry in files] == sorted(entry["path"] for entry in files)
    digest = hashlib.sha256()
    for entry in files:
        digest.update(entry["path"].encode("utf-8"))
        digest.update(b"\x00")
        digest.update(entry["sha256"].encode("ascii"))
        digest.update(b"\n")
    assert digest.hexdigest() == FROZEN_R2_SOURCE_FINGERPRINT
    assert report["uv_lock_sha256"] == FROZEN_R2_UV_LOCK_SHA256
    assert report["git_commit"] == FROZEN_R2_BASE_COMMIT
    assert report["git_dirty"] is True
    assert report["all_requested_checks_passed"] is True
    assert report["all_checks_passed"] is True
    assert report["issues"] == []
    for directory, expected in FROZEN_R2_DATASET_TREE_HASHES.items():
        assert _tree_hash(ROOT / directory) == expected, directory
    for relative, expected in FROZEN_R2_DATASET_FILE_HASHES.items():
        assert _sha256_file(ROOT / relative) == expected, relative
    # CI's default depth-1 checkout can validate the pinned report without
    # access to its historical commit. With history, require every blob.
    if (ROOT / ".git").exists() and _git_blob_sha256(
        FROZEN_R2_APPLICATION_COMMIT, "uv.lock"
    ) is not None:
        for entry in files:
            assert (
                _git_blob_sha256(FROZEN_R2_APPLICATION_COMMIT, str(entry["path"]))
                == entry["sha256"]
            ), entry["path"]
