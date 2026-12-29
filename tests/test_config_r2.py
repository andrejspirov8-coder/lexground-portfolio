"""Tests for R2 configuration defaults and validation."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from lexground.config import Settings, validate_embedding_model_name, validate_embedding_prefix


def test_r2_defaults_do_not_select_an_embedding_model() -> None:
    settings = Settings()
    assert settings.embedding_model is None
    assert settings.embedding_document_prefix == ""
    assert settings.embedding_query_prefix == ""
    assert settings.embedding_batch_size == 16
    assert settings.embedding_timeout_seconds == 30.0
    assert settings.chunk_max_chars == 500
    assert settings.chunk_overlap_chars == 80


def test_r2_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXGROUND_EMBEDDING_MODEL", "nomic-embed-text:latest")
    monkeypatch.setenv("LEXGROUND_EMBEDDING_DOCUMENT_PREFIX", "search_document: ")
    monkeypatch.setenv("LEXGROUND_EMBEDDING_QUERY_PREFIX", "search_query: ")
    monkeypatch.setenv("LEXGROUND_EMBEDDING_BATCH_SIZE", "8")
    monkeypatch.setenv("LEXGROUND_EMBEDDING_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("LEXGROUND_CHUNK_MAX_CHARS", "400")
    monkeypatch.setenv("LEXGROUND_CHUNK_OVERLAP_CHARS", "40")
    settings = Settings()
    assert settings.embedding_model == "nomic-embed-text:latest"
    assert settings.embedding_document_prefix == "search_document: "
    assert settings.embedding_query_prefix == "search_query: "
    assert settings.embedding_batch_size == 8
    assert settings.embedding_timeout_seconds == 12.5
    assert settings.chunk_max_chars == 400
    assert settings.chunk_overlap_chars == 40


def test_blank_embedding_model_environment_is_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LEXGROUND_EMBEDDING_MODEL", "")
    assert Settings().embedding_model is None


@pytest.mark.parametrize(
    "model",
    [
        "nomic-embed-text:cloud",
        "NOMIC-EMBED-TEXT-CLOUD",
        "model-cloud",
        "bad tag",
        " leading",
        "tab\tinside",
        "control\x00char",
    ],
)
def test_invalid_embedding_models_rejected(model: str) -> None:
    with pytest.raises(ValueError):
        validate_embedding_model_name(model)


@pytest.mark.parametrize("prefix", ["bad\nprefix", "bad\x00prefix", "x" * 129])
def test_invalid_embedding_prefixes_rejected(prefix: str) -> None:
    with pytest.raises(ValueError):
        validate_embedding_prefix(prefix)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LEXGROUND_EMBEDDING_MODEL", "model:cloud"),
        ("LEXGROUND_EMBEDDING_MODEL", "bad tag"),
        ("LEXGROUND_EMBEDDING_DOCUMENT_PREFIX", "line\nbreak"),
        ("LEXGROUND_EMBEDDING_QUERY_PREFIX", "line\nbreak"),
        ("LEXGROUND_EMBEDDING_BATCH_SIZE", "0"),
        ("LEXGROUND_EMBEDDING_BATCH_SIZE", "257"),
        ("LEXGROUND_EMBEDDING_TIMEOUT_SECONDS", "0"),
        ("LEXGROUND_EMBEDDING_TIMEOUT_SECONDS", "301"),
        ("LEXGROUND_CHUNK_MAX_CHARS", "0"),
        ("LEXGROUND_CHUNK_MAX_CHARS", "4001"),
        ("LEXGROUND_CHUNK_OVERLAP_CHARS", "-1"),
    ],
)
def test_invalid_r2_environment_values_rejected(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    value: str,
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


def test_chunk_overlap_must_be_smaller_than_chunk_size() -> None:
    for max_chars, overlap in ((10, 10), (10, 11), (500, 500)):
        with pytest.raises(ValidationError):
            Settings(chunk_max_chars=max_chars, chunk_overlap_chars=overlap)
    assert Settings(chunk_max_chars=10, chunk_overlap_chars=9).chunk_overlap_chars == 9


def test_env_example_documents_r2_placeholders() -> None:
    example = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
    assert "LEXGROUND_EMBEDDING_MODEL=" in example
    assert "LEXGROUND_CHUNK_MAX_CHARS=" in example
