"""Tests for the offline repository quality tools."""

from __future__ import annotations

from pathlib import Path

from tools.scan_secrets import scan_repository


def test_secret_scanner_detects_aws_key(tmp_path: Path) -> None:
    fake_key = "AKIA" + "IOSFODNN7" + "EXAMPLE"
    (tmp_path / "leak.txt").write_text(f"aws_access_key_id = {fake_key}\n", encoding="utf-8")
    findings = scan_repository(tmp_path)
    assert any(name == "aws-access-key" and rel == "leak.txt" for rel, _, name in findings)


def test_secret_scanner_detects_private_key_block(tmp_path: Path) -> None:
    (tmp_path / "key.pem").write_text(
        "-----BEGIN " + "PRIVATE KEY-----\nnot-real\n", encoding="utf-8"
    )
    findings = scan_repository(tmp_path)
    assert any(name == "private-key-block" for _, _, name in findings)


def test_secret_scanner_passes_clean_tree(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("No secrets here.\n", encoding="utf-8")
    assert scan_repository(tmp_path) == []
