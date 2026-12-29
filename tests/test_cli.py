"""Smoke tests for the R0 CLI."""

from __future__ import annotations

import sys

import pytest

from lexground import __version__
from lexground.cli import main


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "lexground" in capsys.readouterr().out


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: lexground" in capsys.readouterr().out


def test_config_check_ok(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["config-check"]) == 0
    assert "configuration ok" in capsys.readouterr().out


def test_config_check_rejects_invalid_env(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LEXGROUND_ENVIRONMENT", "invalid")
    assert main(["config-check"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("invalid configuration: ")
    assert "Traceback" not in captured.err


def test_module_entrypoint_help() -> None:
    """``python -m lexground --help`` works through the module entry point."""
    import subprocess

    result = subprocess.run(
        [sys.executable, "-m", "lexground", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "usage: lexground" in result.stdout
