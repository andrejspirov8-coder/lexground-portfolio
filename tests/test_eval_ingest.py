"""Tests for the script-generated R1 ingestion evaluation report."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from tools.eval_ingest import (
    DEFAULT_CORPUS,
    DEFAULT_GOLDEN,
    DEFAULT_OUTPUT,
    FINGERPRINT_ALGORITHM,
    _sha256_file,
    _tree_hash,
    compute_source_fingerprint,
    run_evaluation,
)

ROOT = Path(__file__).resolve().parent.parent


def test_eval_generates_complete_observed_report(tmp_path: Path) -> None:
    output = tmp_path / "r1_ingest.json"
    report = run_evaluation(DEFAULT_CORPUS, DEFAULT_GOLDEN, output)
    assert output.is_file()
    written = json.loads(output.read_text(encoding="utf-8"))
    assert written == report
    assert report["schema_version"] == 1
    assert report["report"] == "r1_ingest"
    assert report["command"].startswith("uv run python tools/eval_ingest.py")
    assert "--corpus evals/datasets/corpus_v1" in report["command"]
    assert "--golden evals/datasets/golden" in report["command"]
    assert str(output) in report["command"]
    assert report["git_commit"]
    assert isinstance(report["git_dirty"], bool)
    source = report["source_fingerprint"]
    assert source["algorithm"] == FINGERPRINT_ALGORITHM
    assert (
        source["fingerprint"]
        == compute_source_fingerprint(DEFAULT_CORPUS, DEFAULT_GOLDEN)["fingerprint"]
    )
    assert source["file_count"] == len(source["files"])
    manifest_paths = [entry["path"] for entry in source["files"]]
    assert manifest_paths == sorted(manifest_paths)
    for required_path in (
        "src/lexground/config.py",
        "src/lexground/models.py",
        "src/lexground/pdf.py",
        "src/lexground/storage.py",
        "pyproject.toml",
        "uv.lock",
        "tools/eval_ingest.py",
        "tools/gen_corpus.py",
        "tools/gen_golden.py",
        "tools/pdf_writer.py",
        "evals/datasets/corpus_v1/manifest.json",
        "evals/datasets/golden/labels.json",
        "evals/datasets/corpus_v1/pdfs/lease_01.pdf",
        "evals/datasets/golden/pdfs/golden_lease.pdf",
    ):
        assert required_path in manifest_paths
    assert not any(
        path.startswith(("evals/reports/", "opencode", ".env", "docs/", "tests/", "data/", ".git"))
        for path in manifest_paths
    )
    assert "tools/verify_opencode.py" not in manifest_paths
    for entry in source["files"]:
        assert entry["sha256"] == _sha256_file(ROOT / entry["path"])
        assert entry["size_bytes"] == (ROOT / entry["path"]).stat().st_size
    digest = hashlib.sha256()
    for entry in source["files"]:
        digest.update(entry["path"].encode("utf-8"))
        digest.update(b"\x00")
        digest.update(entry["sha256"].encode("ascii"))
        digest.update(b"\n")
    assert digest.hexdigest() == source["fingerprint"]
    assert report["uv_lock_sha256"] == _sha256_file(ROOT / "uv.lock")
    assert report["corpus_hash"] == _tree_hash(DEFAULT_CORPUS)
    assert report["golden_hash"] == _tree_hash(DEFAULT_GOLDEN)
    assert report["corpus_manifest_sha256"] == _sha256_file(DEFAULT_CORPUS / "manifest.json")
    assert report["golden_labels_sha256"] == _sha256_file(DEFAULT_GOLDEN / "labels.json")
    assert report["parser_versions"]["pypdfium2"]
    assert report["parser_versions"]["pdfium"]
    assert report["parser_versions"]["pypdf"]
    assert report["runtime"]["python"].startswith("3.13")

    measurements = report["measurements"]
    assert measurements["documents_ingested"] == 17
    assert measurements["pages_ingested"] == 123
    for key in (
        "documents_file_sha256_matched",
        "documents_sha256_and_id_matched",
        "documents_page_count_matched",
        "documents_page_text_matched",
        "documents_offsets_matched",
        "documents_parser_metadata_matched",
        "documents_metadata_matched",
        "documents_clauses_valid",
        "documents_sqlite_provenance_matched",
        "documents_idempotent_reingest_matched",
        "documents_pypdf_page_count_matched",
        "documents_pypdf_matched_labels",
        "documents_pypdfium2_matched_labels",
    ):
        assert measurements[key] == 17, key

    assert len(report["evaluated_documents"]) == 17
    assert report["discrepancies"] == []
    assert report["issues"] == []
    assert report["all_checks_passed"] is True
    assert report["database"]["documents_rows"] == 17
    assert report["database"]["pages_rows"] == 123
    assert report["database"]["integrity_check"] == "ok"
    assert report["database"]["journal_mode"] == "wal"
    assert report["database"]["permissions_ok"] is True
    assert report["datasets"]["corpus_v1"]["stats"]["documents_declared"] == 12
    assert report["datasets"]["golden"]["stats"]["documents_declared"] == 5


FROZEN_R1_SOURCE_FINGERPRINT = "278f807e3d832c4d0dbb048eeb085f2fc268b26bbe0d1c00e8dec86f37b4f0fb"
FROZEN_R1_SOURCE_FILE_COUNT = 33
FROZEN_R1_UV_LOCK_SHA256 = "10be7673facc63ca9132fb9340111ab6ff64163457d64eccc7f6a1d0a57fd9a2"
FROZEN_R1_REPORT_SHA256 = "dc19f175ac2fbf825ea2a0ee0fd5d2084e1eaf14a3dcffe2b344d562de7245cd"


def test_checked_in_report_is_frozen_historical_r1_evidence() -> None:
    assert DEFAULT_OUTPUT == (ROOT / "evals" / "reports" / "ingestion" / "r1_ingest.json")
    assert _sha256_file(DEFAULT_OUTPUT) == FROZEN_R1_REPORT_SHA256
    report = json.loads(DEFAULT_OUTPUT.read_text(encoding="utf-8"))
    assert report["report"] == "r1_ingest"
    # The R1 report is frozen evidence generated before R2 existed. R2 adds
    # source modules/dependencies, so the live tree fingerprint intentionally
    # differs; verify the historical pin and that R1 datasets are unchanged.
    assert report["source_fingerprint"]["fingerprint"] == FROZEN_R1_SOURCE_FINGERPRINT
    assert report["source_fingerprint"]["file_count"] == FROZEN_R1_SOURCE_FILE_COUNT
    assert len(report["source_fingerprint"]["files"]) == FROZEN_R1_SOURCE_FILE_COUNT
    assert report["uv_lock_sha256"] == FROZEN_R1_UV_LOCK_SHA256
    assert report["git_commit"] == "3cb8102d0e9c1d87978cf31ecb9487ec7f02c7ee"
    assert report["git_dirty"] is True
    current_lock_sha = hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest()
    assert current_lock_sha != FROZEN_R1_UV_LOCK_SHA256
    assert report["corpus_hash"] == _tree_hash(DEFAULT_CORPUS)
    assert report["golden_hash"] == _tree_hash(DEFAULT_GOLDEN)
    assert report["corpus_manifest_sha256"] == _sha256_file(DEFAULT_CORPUS / "manifest.json")
    assert report["golden_labels_sha256"] == _sha256_file(DEFAULT_GOLDEN / "labels.json")
    assert report["discrepancies"] == []
    assert report["issues"] == []
    assert report["all_checks_passed"] is True
    measurements = report["measurements"]
    assert measurements["documents_ingested"] == 17
    assert measurements["pages_ingested"] == 123
    assert measurements["documents_pypdf_matched_labels"] == 17


def test_eval_detects_tampered_manifest_expectations(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus_v1"
    golden = tmp_path / "golden"
    shutil.copytree(DEFAULT_CORPUS, corpus)
    shutil.copytree(DEFAULT_GOLDEN, golden)
    manifest_path = corpus / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["documents"][0]["pages"][0]["text"] += " TAMPERED EXPECTATION"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    report = run_evaluation(corpus, golden, tmp_path / "report.json")
    assert report["all_checks_passed"] is False
    assert str(corpus) in report["command"]
    checked_in = json.loads(DEFAULT_OUTPUT.read_text(encoding="utf-8"))
    assert (
        report["source_fingerprint"]["fingerprint"]
        != checked_in["source_fingerprint"]["fingerprint"]
    )
    tampered_label = manifest_path.resolve().as_posix()
    tampered_entry = next(
        entry for entry in report["source_fingerprint"]["files"] if entry["path"] == tampered_label
    )
    checked_entry = next(
        entry
        for entry in checked_in["source_fingerprint"]["files"]
        if entry["path"].endswith("evals/datasets/corpus_v1/manifest.json")
    )
    assert tampered_entry["sha256"] == _sha256_file(manifest_path)
    assert tampered_entry["sha256"] != checked_entry["sha256"]
    assert report["issues"]
    assert report["measurements"]["documents_page_text_matched"] == 16
    assert report["measurements"]["documents_pypdfium2_matched_labels"] == 16
    # Parser outputs still agree with each other even though labels were altered.
    assert report["discrepancies"] == []


def test_source_fingerprint_is_deterministic_and_excludes_unrelated_files(
    tmp_path: Path,
) -> None:
    root = tmp_path
    (root / "src" / "lexground").mkdir(parents=True)
    (root / "src" / "lexground" / "config.py").write_text("A\n", encoding="utf-8")
    (root / "tools").mkdir()
    for name in ("eval_ingest.py", "gen_corpus.py", "gen_golden.py", "pdf_writer.py"):
        (root / "tools" / name).write_text(f"# {name}\n", encoding="utf-8")
    (root / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (root / "uv.lock").write_text("lock\n", encoding="utf-8")
    corpus = root / "evals" / "datasets" / "corpus_v1"
    golden = root / "evals" / "datasets" / "golden"
    for base, names in (
        (corpus, ("manifest.json", "a.pdf")),
        (golden, ("labels.json", "b.pdf")),
    ):
        base.mkdir(parents=True)
        for name in names:
            (base / name).write_text(name, encoding="utf-8")

    report_path = root / "evals" / "reports" / "ingestion" / "r1_ingest.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text("{}", encoding="utf-8")
    (root / "opencode.jsonc").write_text("{}", encoding="utf-8")
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (root / ".env.example").write_text("PLACEHOLDER=1\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "note.md").write_text("doc", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_x.py").write_text("test", encoding="utf-8")
    (root / "tools" / "verify_opencode.py").write_text("verify", encoding="utf-8")
    (root / "data").mkdir()
    (root / "data" / "lexground.sqlite3").write_text("db", encoding="utf-8")

    first = compute_source_fingerprint(corpus, golden, root=root)
    second = compute_source_fingerprint(corpus, golden, root=root)
    assert first == second
    expected_paths = {
        "pyproject.toml",
        "uv.lock",
        "src/lexground/config.py",
        "tools/eval_ingest.py",
        "tools/gen_corpus.py",
        "tools/gen_golden.py",
        "tools/pdf_writer.py",
        "evals/datasets/corpus_v1/a.pdf",
        "evals/datasets/corpus_v1/manifest.json",
        "evals/datasets/golden/b.pdf",
        "evals/datasets/golden/labels.json",
    }
    assert {entry["path"] for entry in first["files"]} == expected_paths

    report_path.write_text('{"tampered": true}', encoding="utf-8")
    (root / "opencode.jsonc").write_text('{"changed": true}', encoding="utf-8")
    (root / "docs" / "note.md").write_text("changed", encoding="utf-8")
    (root / ".env").write_text("SECRET=2\n", encoding="utf-8")
    (root / "data" / "lexground.sqlite3").write_text("db2", encoding="utf-8")
    excluded_change = compute_source_fingerprint(corpus, golden, root=root)
    assert excluded_change["fingerprint"] == first["fingerprint"]

    (root / "src" / "lexground" / "config.py").write_text("B\n", encoding="utf-8")
    changed = compute_source_fingerprint(corpus, golden, root=root)
    assert changed["fingerprint"] != first["fingerprint"]
