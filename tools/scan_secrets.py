#!/usr/bin/env python3
"""Offline secret scanner for the LexGround repository (R0 baseline).

This is a defence-in-depth check for obvious committed secrets. It is not a
replacement for a dedicated scanner (for example gitleaks) and is expanded in
R5. The scanner never prints matched secret values.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        "data",
        "dist",
        "build",
        "node_modules",
    }
)

MAX_FILE_BYTES = 2_000_000

# (name, compiled regex)
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private-key-block",
        re.compile(r"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----"),
    ),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    (
        "openai-style-key",
        re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{20,}\b"),
    ),
    ("anthropic-style-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "assigned-secret",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b"
            r"\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']"
        ),
    ),
)

ALLOWED_PLACEHOLDERS = frozenset(
    {
        "changeme",
        "placeholder",
        "example",
        "your-api-key-here",
        "development",
        "test",
    }
)


def _is_text_file(path: Path) -> bool:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return False
        chunk = path.read_bytes()[:1024]
    except OSError:
        return False
    return b"\x00" not in chunk


def _iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.name in {"uv.lock"}:
            continue
        files.append(path)
    return files


def scan_file(path: Path, root: Path) -> list[tuple[str, int, str]]:
    """Return (relative_path, line_no, pattern_name) findings for one file."""
    findings: list[tuple[str, int, str]] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return findings
    relative = path.relative_to(root).as_posix()
    for line_no, line in enumerate(lines, start=1):
        lowered = line.lower()
        for name, pattern in PATTERNS:
            match = pattern.search(line)
            if not match:
                continue
            if name == "assigned-secret":
                value = match.group(0).split("=", 1)[-1].split(":", 1)[-1].strip(" \"'")
                if value.lower() in ALLOWED_PLACEHOLDERS:
                    continue
            # Avoid flagging obvious documentation references to env variables.
            if name == "assigned-secret" and "os.environ" in lowered:
                continue
            findings.append((relative, line_no, name))
    return findings


def scan_repository(root: Path = ROOT) -> list[tuple[str, int, str]]:
    """Scan all tracked candidates in the repository tree."""
    findings: list[tuple[str, int, str]] = []
    for path in _iter_files(root):
        if not _is_text_file(path):
            continue
        findings.extend(scan_file(path, root))
    return findings


def main() -> int:
    findings = scan_repository()
    if findings:
        for relative, line_no, name in findings:
            print(f"{relative}:{line_no}: possible secret ({name})")
        print(f"secret scan failed: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print("secret scan passed: 0 findings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
