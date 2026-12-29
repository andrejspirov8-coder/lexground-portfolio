"""Offline tests for the R6A CLI ``serve`` command (no real server)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from lexground.cli import build_parser, main


def _configure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXGROUND_ENVIRONMENT", "test")
    monkeypatch.setenv("LEXGROUND_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LEXGROUND_PDF_SANDBOX_MODE", "process-only")
    monkeypatch.delenv("LEXGROUND_API_ALLOWED_ORIGINS", raising=False)


def _capture_run(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_run(app: Any, **kwargs: Any) -> None:
        calls.append({"app": app, **kwargs})

    monkeypatch.setattr("uvicorn.run", fake_run)
    return calls


def test_serve_parser_defaults() -> None:
    args = build_parser().parse_args(["serve"])
    assert args.command == "serve"
    assert args.host == "127.0.0.1"
    assert args.port == 8000


def test_serve_invokes_uvicorn_on_loopback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(tmp_path, monkeypatch)
    calls = _capture_run(monkeypatch)
    assert main(["serve"]) == 0
    assert len(calls) == 1
    call = calls[0]
    assert call["host"] == "127.0.0.1"
    assert call["port"] == 8000
    assert call["app"].state.settings.data_dir == tmp_path / "data"


def test_serve_accepts_explicit_loopback_host_and_port(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(tmp_path, monkeypatch)
    calls = _capture_run(monkeypatch)
    assert main(["serve", "--host", "localhost", "--port", "8123"]) == 0
    assert calls[0]["host"] == "localhost"
    assert calls[0]["port"] == 8123


@pytest.mark.parametrize(
    "host",
    ["0.0.0.0", "::", "192.168.1.10", "example.com", "127.0.0.1.evil.example", "127.0.0.1:8000"],
)
def test_serve_rejects_non_loopback_host(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    host: str,
) -> None:
    _configure(tmp_path, monkeypatch)
    calls = _capture_run(monkeypatch)
    assert main(["serve", "--host", host]) == 2
    assert calls == []
    captured = capsys.readouterr()
    assert captured.out == ""
    payload = json.loads(captured.err)
    assert payload["error"]["code"] == "invalid_configuration"
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("port", ["0", "65536", "-1"])
def test_serve_rejects_invalid_port(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    port: str,
) -> None:
    _configure(tmp_path, monkeypatch)
    calls = _capture_run(monkeypatch)
    assert main(["serve", "--port", port]) == 2
    assert calls == []
    captured = capsys.readouterr()
    assert json.loads(captured.err)["error"]["code"] == "invalid_configuration"


def test_serve_rejects_invalid_configuration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure(tmp_path, monkeypatch)
    monkeypatch.setenv("LEXGROUND_ENVIRONMENT", "not-an-environment")
    calls = _capture_run(monkeypatch)
    assert main(["serve"]) == 2
    assert calls == []
    captured = capsys.readouterr()
    assert json.loads(captured.err)["error"]["code"] == "invalid_configuration"


def test_serve_rejects_non_integer_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["serve", "--port", "abc"])
    assert exc.value.code == 2
