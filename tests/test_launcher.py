"""Tests for the local launcher and cached PDF sandbox setup."""

from __future__ import annotations

from pathlib import Path

import pytest
from tools import launch

from lexground.config import Settings
from lexground.models import ErrorCode, IngestError
from lexground.pdf_sandbox import WORKER_FILES

IMAGE_ID = "sha256:" + "a" * 64
OTHER_IMAGE_ID = "sha256:" + "b" * 64


def _fake_repository(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    package = root / "src" / "lexground"
    package.mkdir(parents=True)
    for name in WORKER_FILES:
        (package / name).write_text("# synthetic worker file\n", encoding="utf-8")
    (root / "tools").mkdir()
    (root / "tools" / "pdf-worker.Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    (root / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    return root


def test_launcher_builds_once_then_reuses_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _fake_repository(tmp_path)
    monkeypatch.setenv("LEXGROUND_PDF_SANDBOX_MODE", "required")
    monkeypatch.delenv("LEXGROUND_PDF_SANDBOX_IMAGE_ID", raising=False)
    calls: list[str | None] = []

    def builder(settings: Settings, target: str | None) -> str:
        assert settings.pdf_sandbox_mode == "required"
        calls.append(target)
        return IMAGE_ID

    env: dict[str, str] = {}
    launch.configure_sandbox_environment(root, env, build_image=builder)
    assert env["LEXGROUND_PDF_SANDBOX_IMAGE_ID"] == IMAGE_ID
    assert calls == [None]

    second: dict[str, str] = {}
    launch.configure_sandbox_environment(root, second, build_image=builder)
    assert second["LEXGROUND_PDF_SANDBOX_IMAGE_ID"] == IMAGE_ID
    assert calls == [None]
    cache = launch.cache_path(root)
    assert cache.is_file()
    assert cache.stat().st_mode & 0o777 == 0o600


def test_launcher_rebuilds_when_sandbox_inputs_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _fake_repository(tmp_path)
    monkeypatch.setenv("LEXGROUND_PDF_SANDBOX_MODE", "required")
    monkeypatch.delenv("LEXGROUND_PDF_SANDBOX_IMAGE_ID", raising=False)
    built: list[str] = [IMAGE_ID, OTHER_IMAGE_ID]

    def builder(settings: Settings, target: str | None) -> str:
        return built.pop(0)

    env: dict[str, str] = {}
    launch.configure_sandbox_environment(root, env, build_image=builder)
    (root / "uv.lock").write_text("version = 2\n", encoding="utf-8")
    rebuilt: dict[str, str] = {}
    launch.configure_sandbox_environment(root, rebuilt, build_image=builder)
    assert rebuilt["LEXGROUND_PDF_SANDBOX_IMAGE_ID"] == OTHER_IMAGE_ID


def test_launcher_respects_explicit_image_and_process_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _fake_repository(tmp_path)

    def builder(settings: Settings, target: str | None) -> str:
        raise AssertionError("builder must not run")

    monkeypatch.setenv("LEXGROUND_PDF_SANDBOX_MODE", "required")
    monkeypatch.setenv("LEXGROUND_PDF_SANDBOX_IMAGE_ID", IMAGE_ID)
    env: dict[str, str] = {}
    launch.configure_sandbox_environment(root, env, build_image=builder)
    assert env["LEXGROUND_PDF_SANDBOX_IMAGE_ID"] == IMAGE_ID

    monkeypatch.delenv("LEXGROUND_PDF_SANDBOX_IMAGE_ID")
    monkeypatch.setenv("LEXGROUND_PDF_SANDBOX_MODE", "process-only")
    process_env: dict[str, str] = {}
    launch.configure_sandbox_environment(root, process_env, build_image=builder)
    assert "LEXGROUND_PDF_SANDBOX_IMAGE_ID" not in process_env


def test_launcher_reports_content_free_build_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _fake_repository(tmp_path)
    monkeypatch.setenv("LEXGROUND_PDF_SANDBOX_MODE", "required")
    monkeypatch.delenv("LEXGROUND_PDF_SANDBOX_IMAGE_ID", raising=False)

    def builder(settings: Settings, target: str | None) -> str:
        raise ValueError("synthetic build failure")

    with pytest.raises(IngestError) as failed:
        launch.configure_sandbox_environment(root, {}, build_image=builder)
    assert failed.value.code is ErrorCode.PDF_SANDBOX_UNAVAILABLE


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ([], False),
        (["--help"], False),
        (["ingest", "--help"], False),
        (["--version"], False),
        (["config-check"], False),
        (["pdf-sandbox-check"], True),
        (["ingest", "sample.pdf"], True),
        (["demo"], True),
    ],
)
def test_launcher_skips_build_for_metadata_commands(args: list[str], expected: bool) -> None:
    assert launch._should_build_sandbox(args) is expected
