"""Tests for intended package-file and synthetic-input verification."""

from __future__ import annotations

from pathlib import Path

from tools import verify_package_contents as package


def test_current_repository_contains_only_intended_synthetic_inputs() -> None:
    report = package.verify_repository()
    assert report["status"] == "passed"
    assert report["errors"] == []
    assert report["file_count"] > 100
    assert report["pdf_count"] == 21
    assert set(report["datasets"]) == {"corpus_v1", "golden", "analysis_v1"}
    assert all(entry["byte_identical"] for entry in report["datasets"].values())


def test_repository_paths_includes_launcher_and_new_tools() -> None:
    paths = package.repository_paths()
    assert "lexground" in paths
    assert "LICENSE" in paths
    assert "docs/THIRD_PARTY_NOTICES.md" in paths
    assert "tools/launch.py" in paths
    assert "tools/verify_clean_install.py" in paths
    assert "tools/report_demo.py" in paths
    assert "tools/check_js_licenses.py" in paths
    assert "evals/reports/demo/r7_demo.json" in paths
    assert "evals/reports/demo/v0_1_1.json" in paths
    assert "evals/reports/security/r7_js_licenses.json" in paths
    assert "evals/reports/security/v0_1_1_js_licenses.json" in paths
    assert "evals/reports/security/v0_1_1_audits.json" in paths
    assert "web/package.json" in paths
    assert "web/middleware.ts" in paths
    assert "web/.env.example" in paths


def test_verify_paths_allows_release_docs_and_demo_reports() -> None:
    for path in (
        "LICENSE",
        "docs/THIRD_PARTY_NOTICES.md",
        "docs/adr/0017-r7-portfolio-release.md",
        "tools/report_demo.py",
        "tools/check_js_licenses.py",
        "evals/reports/demo/r7_demo.json",
        "evals/reports/security/r7_js_licenses.json",
    ):
        assert package._allowed_path(path), path

    for path in (
        "LICENSE.txt",
        "evals/reports/demo/notes.txt",
        "evals/reports/unexpected/r7_demo.json",
        "evals/reports/demo/nested/r7_demo.json",
        "tools/check_js_licenses.sh",
        "web/node_modules/react/LICENSE",
    ):
        assert not package._allowed_path(path), path


def test_verify_paths_allows_web_sources_and_rejects_web_artifacts(tmp_path: Path) -> None:
    for path in (
        "web/README.md",
        "web/.env.example",
        "web/package.json",
        "web/pnpm-workspace.yaml",
        "web/middleware.ts",
        "web/app/page.tsx",
        "web/lib/security.ts",
        "web/tests/unit/security.test.ts",
    ):
        assert package._allowed_path(path), path

    for path in (
        "web/.env.local",
        "web/.env",
        "web/node_modules/react/index.js",
        "web/.next/server/app.js",
        "web/coverage/index.html",
        "web/next-env.d.ts",
        "web/tsconfig.tsbuildinfo",
        "web/pnpm-lock.yaml.bak",
        "web/public/remote.js",
    ):
        assert not package._allowed_path(path), path


def test_verify_paths_rejects_runtime_secret_and_unexpected_files(tmp_path: Path) -> None:
    allowed = tmp_path / "README.md"
    allowed.write_text("# Synthetic documentation\n", encoding="utf-8")
    assert package.verify_paths(tmp_path, ["README.md"]) == []

    for path in (
        ".env",
        "data/local.sqlite",
        "src/lexground/__pycache__/config.cpython-313.pyc",
        "notes.txt",
        "evals/unrelated.pdf",
        "tools/../outside.py",
        "docs/private.key",
        ".DS_Store",
    ):
        errors = package.verify_paths(tmp_path, [path])
        assert errors, f"expected package rejection for {path}"


def test_verify_paths_rejects_binary_or_non_pdf_content(tmp_path: Path) -> None:
    binary = tmp_path / "docs" / "binary.md"
    binary.parent.mkdir()
    binary.write_bytes(b"text\x00binary")
    assert any("binary" in error for error in package.verify_paths(tmp_path, ["docs/binary.md"]))

    fake_pdf = tmp_path / "evals" / "datasets" / "golden" / "pdfs" / "fake.pdf"
    fake_pdf.parent.mkdir(parents=True)
    fake_pdf.write_bytes(b"not a PDF")
    errors = package.verify_paths(tmp_path, ["evals/datasets/golden/pdfs/fake.pdf"])
    assert any("PDF" in error for error in errors)


def test_verify_paths_rejects_symlinks(tmp_path: Path) -> None:
    target = tmp_path / "README.md"
    target.write_text("synthetic\n", encoding="utf-8")
    link = tmp_path / "AGENTS.md"
    link.symlink_to(target)
    errors = package.verify_paths(tmp_path, ["AGENTS.md"])
    assert any("symlink" in error for error in errors)


def test_repository_paths_falls_back_without_git_metadata(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("synthetic docs\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "note.md").write_text("synthetic note\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "ignored.py").write_text("ignored\n", encoding="utf-8")
    assert package.repository_paths(tmp_path) == ["README.md", "docs/note.md"]
