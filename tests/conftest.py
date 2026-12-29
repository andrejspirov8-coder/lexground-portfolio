"""Shared pytest fixtures."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Isolate tests from ambient env vars and any local .env file."""
    for key in list(os.environ):
        if key.upper().startswith("LEXGROUND_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LEXGROUND_PDF_SANDBOX_MODE", "process-only")
    monkeypatch.chdir(tmp_path)
    yield
