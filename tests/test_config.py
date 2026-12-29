"""Tests for the R0/R1 runtime configuration."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from lexground.config import Settings


def test_defaults_are_local_and_safe() -> None:
    settings = Settings()
    assert settings.environment == "development"
    assert settings.data_dir == Path("data")
    assert settings.ollama_host == "http://127.0.0.1:11434"
    assert settings.max_pdf_bytes == 20 * 1024 * 1024
    assert settings.max_pdf_pages == 300


def test_env_example_documents_ingestion_caps() -> None:
    example = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
    assert "LEXGROUND_MAX_PDF_BYTES=20971520" in example
    assert "LEXGROUND_MAX_PDF_PAGES=300" in example


def test_ingestion_caps_are_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXGROUND_MAX_PDF_BYTES", "1234")
    monkeypatch.setenv("LEXGROUND_MAX_PDF_PAGES", "7")
    settings = Settings()
    assert settings.max_pdf_bytes == 1234
    assert settings.max_pdf_pages == 7


@pytest.mark.parametrize("name", ["LEXGROUND_MAX_PDF_BYTES", "LEXGROUND_MAX_PDF_PAGES"])
@pytest.mark.parametrize("value", ["0", "-1", "", "many"])
def test_invalid_ingestion_caps_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXGROUND_ENVIRONMENT", "test")
    monkeypatch.setenv("LEXGROUND_DATA_DIR", "/tmp/lexground-test-data")
    monkeypatch.setenv("LEXGROUND_OLLAMA_HOST", "http://localhost:11434")
    settings = Settings()
    assert settings.environment == "test"
    assert settings.data_dir == Path("/tmp/lexground-test-data")
    assert settings.ollama_host == "http://localhost:11434"


@pytest.mark.parametrize("value", ["staging", "prod", ""])
def test_invalid_environment_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LEXGROUND_ENVIRONMENT", value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize(
    "value",
    [
        "http://192.168.1.10:11434",
        "https://api.example.com/v1",
        "http://0.0.0.0:11434",
        "ftp://127.0.0.1:11434",
        "not-a-url",
    ],
)
def test_non_loopback_ollama_host_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LEXGROUND_OLLAMA_HOST", value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize(
    "value",
    [
        "http://127.0.0.1:11434",
        "http://localhost:11434",
        "http://[::1]:11434",
    ],
)
def test_loopback_ollama_hosts_accepted(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LEXGROUND_OLLAMA_HOST", value)
    settings = Settings()
    assert settings.ollama_host == value


def test_api_allowed_origins_default_to_local_ui() -> None:
    settings = Settings()
    assert settings.allowed_origins == (
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    )


def test_api_allowed_origins_parse_comma_separated_loopback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "LEXGROUND_API_ALLOWED_ORIGINS",
        " HTTP://127.0.0.1:3000 , http://[::1]:3000 ",
    )
    settings = Settings()
    assert settings.allowed_origins == (
        "http://127.0.0.1:3000",
        "http://[::1]:3000",
    )


@pytest.mark.parametrize(
    "value",
    [
        "",
        "http://127.0.0.1:3000,",
        "http://192.168.1.10:3000",
        "https://ui.example.com",
        "http://127.0.0.1:3000/path",
        "http://127.0.0.1:3000?x=1",
        "http://user:pass@127.0.0.1:3000",
        "null",
        "*",
    ],
)
def test_invalid_api_allowed_origins_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LEXGROUND_API_ALLOWED_ORIGINS", value)
    with pytest.raises(ValidationError):
        Settings()
