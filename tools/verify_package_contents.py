"""Verify that the repository package contains only intended synthetic inputs."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

TOP_LEVEL_FILES = frozenset(
    {
        ".env.example",
        ".gitattributes",
        ".gitignore",
        ".gitleaks.toml",
        "AGENTS.md",
        "LICENSE",
        "README.md",
        "lexground",
        "opencode.jsonc",
        "pyproject.toml",
        "uv.lock",
    }
)
TOP_LEVEL_DIRS = frozenset(
    {".github", ".opencode", "docs", "evals", "src", "tests", "tools", "web"}
)
WEB_ROOT_FILES = frozenset(
    {
        ".env.example",
        "README.md",
        "middleware.ts",
        "next.config.ts",
        "package.json",
        "pnpm-lock.yaml",
        "pnpm-workspace.yaml",
        "postcss.config.mjs",
        "tsconfig.json",
        "vitest.config.ts",
    }
)
WEB_SOURCE_SUFFIXES = frozenset({".ts", ".tsx", ".css", ".md"})
DATASET_NAMES = ("corpus_v1", "golden", "analysis_v1")
REPORT_KINDS = frozenset({"ingestion", "retrieval", "analysis", "security", "demo"})
FORBIDDEN_PARTS = frozenset(
    {
        ".git",
        ".venv",
        ".mypy_cache",
        ".next",
        ".pytest_cache",
        ".ruff_cache",
        ".turbo",
        "__pycache__",
        "build",
        "coverage",
        "data",
        "dist",
        "logs",
        "models",
        "node_modules",
        "qdrant_storage",
    }
)
FORBIDDEN_SUFFIXES = (
    ".db",
    ".db-journal",
    ".db-shm",
    ".db-wal",
    ".key",
    ".log",
    ".p12",
    ".pem",
    ".pfx",
    ".pyc",
    ".sqlite",
    ".sqlite-journal",
    ".sqlite-shm",
    ".sqlite-wal",
    ".sqlite3",
    ".sqlite3-journal",
    ".sqlite3-shm",
    ".sqlite3-wal",
    ".tsbuildinfo",
)


def repository_paths(root: Path = ROOT) -> list[str]:
    """List intended tracked files, or walk a package copy without Git metadata."""
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        if not root.is_dir():
            raise
        return sorted(
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
            and not any(part in FORBIDDEN_PARTS for part in path.relative_to(root).parts)
        )
    paths = {entry for entry in result.stdout.decode("utf-8").split("\0") if entry}
    return sorted(paths)


def _synthetic_dataset_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return (
        len(parts) >= 4
        and parts[0] == "evals"
        and parts[1] == "datasets"
        and parts[2] in DATASET_NAMES
    )


def _allowed_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    if not parts or path.startswith("/") or any(part in {"", ".", ".."} for part in parts):
        return False
    top = parts[0]
    if path in TOP_LEVEL_FILES:
        return True
    if top not in TOP_LEVEL_DIRS:
        return False
    suffix = PurePosixPath(path).suffix
    if top == ".github":
        return len(parts) == 3 and parts[1] == "workflows" and suffix in {".yml", ".yaml"}
    if top == ".opencode":
        return len(parts) == 3 and parts[1] == "agents" and suffix == ".md"
    if top == "docs":
        return suffix == ".md"
    if top == "evals":
        if _synthetic_dataset_path(path):
            return suffix in {".pdf", ".json"}
        if parts[1] in {"queries", "analysis"}:
            return len(parts) == 3 and suffix in {".json", ".jsonl"}
        if parts[1] == "reports":
            return (
                len(parts) == 4
                and parts[2] in REPORT_KINDS
                and parts[3] != ""
                and suffix == ".json"
            )
        return False
    if top == "src":
        return len(parts) >= 3 and parts[1] == "lexground" and suffix == ".py"
    if top == "tests":
        return suffix == ".py"
    if top == "tools":
        return suffix == ".py" or path == "tools/pdf-worker.Dockerfile"
    if top == "web":
        if len(parts) == 2:
            return parts[1] in WEB_ROOT_FILES
        return (
            len(parts) >= 3
            and parts[1] in {"app", "components", "lib", "tests"}
            and suffix in WEB_SOURCE_SUFFIXES
        )
    return False


def verify_paths(root: Path, paths: list[str]) -> list[str]:
    """Return content-free findings for unexpected or unsafe package paths."""
    errors: list[str] = []
    for path in sorted(set(paths)):
        if not _allowed_path(path):
            errors.append(f"unexpected package path: {path}")
            continue
        parts = PurePosixPath(path).parts
        if any(part in FORBIDDEN_PARTS for part in parts):
            errors.append(f"forbidden runtime/cache path: {path}")
            continue
        name = parts[-1]
        if (
            name == ".DS_Store"
            or (
                (name == ".env" or name.startswith(".env."))
                and path not in {".env.example", "web/.env.example"}
            )
            or name.endswith(FORBIDDEN_SUFFIXES)
        ):
            errors.append(f"forbidden local/secret path: {path}")
            continue
        source = root / path
        if source.is_symlink() or not source.is_file():
            errors.append(f"missing or symlinked package file: {path}")
            continue
        try:
            head = source.read_bytes()[:1024]
        except OSError:
            errors.append(f"unreadable package file: {path}")
            continue
        if name.endswith(".pdf"):
            parts_set = set(parts)
            if (
                "datasets" not in parts_set
                or "pdfs" not in parts_set
                or not head.startswith(b"%PDF-")
            ):
                errors.append(f"unexpected PDF input: {path}")
        elif b"\x00" in head:
            errors.append(f"unexpected binary file: {path}")
    return errors


def verify_synthetic_datasets(root: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Regenerate every checked-in fixture and require byte-identical contents."""
    from tools.gen_analysis_fixtures import build_fixtures
    from tools.gen_corpus import generate_corpus
    from tools.gen_golden import build_golden

    errors: list[str] = []
    summary: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="lexground-package-") as temporary:
        generated_root = Path(temporary)
        generate_corpus(42, "corpus_v1", generated_root / "corpus_v1")
        build_golden(generated_root / "golden")
        build_fixtures(generated_root / "analysis_v1")
        for name in DATASET_NAMES:
            expected_root = generated_root / name
            actual_root = root / "evals" / "datasets" / name
            expected = {
                path.relative_to(expected_root).as_posix(): path.read_bytes()
                for path in sorted(expected_root.rglob("*"))
                if path.is_file()
            }
            actual = (
                {
                    path.relative_to(actual_root).as_posix(): path.read_bytes()
                    for path in sorted(actual_root.rglob("*"))
                    if path.is_file()
                }
                if actual_root.is_dir()
                else {}
            )
            if expected != actual:
                errors.append(
                    f"synthetic dataset differs from generator output: evals/datasets/{name}"
                )
            summary[name] = {
                "files": len(expected),
                "pdfs": sum(path.endswith(".pdf") for path in expected),
                "byte_identical": expected == actual,
            }
    return summary, errors


def verify_repository(root: Path = ROOT) -> dict[str, Any]:
    """Verify package file selection and synthetic dataset provenance."""
    paths = repository_paths(root)
    errors = verify_paths(root, paths)
    datasets, dataset_errors = verify_synthetic_datasets(root)
    errors.extend(dataset_errors)
    return {
        "status": "passed" if not errors else "failed",
        "file_count": len(paths),
        "pdf_count": sum(path.endswith(".pdf") for path in paths),
        "datasets": datasets,
        "errors": errors,
    }


def copy_package(root: Path, destination: Path) -> list[str]:
    """Copy only intended repository files into a clean directory."""
    paths = repository_paths(root)
    errors = verify_paths(root, paths)
    if errors:
        raise ValueError("The package contents failed verification.")
    for path in paths:
        source = root / path
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return paths


def main() -> int:
    report = verify_repository()
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["status"] != "passed":
        print(f"package verification failed: {len(report['errors'])} finding(s)", file=sys.stderr)
        return 1
    print(
        f"package verification passed: {report['file_count']} files, "
        f"{report['pdf_count']} synthetic PDFs",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
