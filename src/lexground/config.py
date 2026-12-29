"""Application configuration for LexGround.

R0/R1 expose validated ingestion settings; R2 adds explicit embedding and
page-bounded chunking settings. Retrieval settings never select a model by
default: ``LEXGROUND_EMBEDDING_MODEL`` must be set explicitly before indexing or
semantic retrieval.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_API_ALLOWED_ORIGINS = "http://127.0.0.1:3000,http://localhost:3000"


def validate_loopback_origin(value: str, *, field_name: str = "origin") -> str:
    """Return a canonical loopback http(s) origin or raise ``ValueError``.

    Only an origin is accepted: credentials, paths other than ``/``, queries and
    fragments are rejected. Local documents must never be transmitted to remote
    model providers.
    """
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"{field_name} must be a loopback http(s) origin (for example http://127.0.0.1:11434)"
        )
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{field_name} must not contain credentials")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError(f"{field_name} must be a loopback origin without path, query or fragment")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"{field_name} contains an invalid port") from exc
    return f"{parsed.scheme}://{parsed.netloc}".lower()


def validate_loopback_host(value: str) -> str:
    """Validate a model host as a loopback HTTP(S) origin."""
    validate_loopback_origin(value, field_name="ollama_host")
    return value


def validate_local_model_name(value: str, *, kind: str) -> str:
    """Validate a local Ollama model tag and reject cloud-tagged models."""
    if not isinstance(value, str):
        raise ValueError(f"{kind} model must be text")
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{kind} model must be non-empty")
    if stripped != value or any(ch.isspace() for ch in value):
        raise ValueError(f"{kind} model tag must be a single token without whitespace")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{kind} model tag contains control characters")
    lowered = value.lower()
    if lowered.endswith((":cloud", "-cloud")):
        raise ValueError(f"cloud {kind} models are not permitted")
    return value


def validate_embedding_model_name(value: str) -> str:
    """Validate a local Ollama embedding model tag and reject cloud tags."""
    return validate_local_model_name(value, kind="embedding")


def validate_generation_model_name(value: str) -> str:
    """Validate a local Ollama generation model tag and reject cloud tags."""
    return validate_local_model_name(value, kind="generation")


def validate_embedding_prefix(value: str) -> str:
    """Validate an embedding prefix without imposing a model-specific default."""
    if len(value) > 128:
        raise ValueError("embedding prefixes must be at most 128 characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("embedding prefixes must not contain control characters")
    return value


class Settings(BaseSettings):
    """Runtime settings loaded from ``LEXGROUND_*`` environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="LEXGROUND_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Literal["development", "test", "production"] = "development"
    data_dir: Path = Path("data")
    ollama_host: str = "http://127.0.0.1:11434"
    max_pdf_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    max_pdf_pages: int = Field(default=300, gt=0)
    pdf_parse_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    pdf_sandbox_mode: Literal["required", "process-only"] = "required"
    pdf_docker_socket: Path = Path("/var/run/docker.sock")
    pdf_sandbox_image_id: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")
    chunk_max_chars: int = Field(default=500, ge=1, le=4000)
    chunk_overlap_chars: int = Field(default=80, ge=0)
    embedding_model: str | None = None
    embedding_document_prefix: str = ""
    embedding_query_prefix: str = ""
    embedding_batch_size: int = Field(default=16, ge=1, le=256)
    embedding_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    generation_model: str | None = None
    generation_provider: Literal["ollama", "omlx"] = "ollama"
    omlx_host: str = "http://127.0.0.1:8000"
    omlx_model_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    generation_timeout_seconds: float = Field(default=60.0, gt=0, le=300)
    generation_temperature: float = Field(default=0.0, ge=0, le=2)
    generation_seed: int = Field(default=0, ge=0, le=2**31 - 1)
    generation_max_predict: int = Field(default=512, ge=1, le=4096)
    generation_num_ctx: int = Field(default=8192, ge=512, le=131072)
    generation_max_retries: int = Field(default=1, ge=0, le=3)
    analysis_top_k: int = Field(default=5, ge=1, le=50)
    analysis_retrieval_method: Literal["semantic", "lexical"] = "semantic"
    analysis_max_context_chars: int = Field(default=8000, ge=100, le=100000)
    analysis_max_prompt_chars: int = Field(default=24000, ge=1000, le=100000)
    analysis_quote_min_words: int = Field(default=8, ge=1, le=100)
    analysis_quote_min_chars: int = Field(default=40, ge=1, le=1000)
    analysis_casefold_matches: bool = False
    api_allowed_origins: str = DEFAULT_API_ALLOWED_ORIGINS

    @field_validator("ollama_host", "omlx_host")
    @classmethod
    def _require_loopback_ollama_host(cls, value: str) -> str:
        return validate_loopback_host(value)

    @field_validator("api_allowed_origins")
    @classmethod
    def _validate_allowed_origins(cls, value: str) -> str:
        parts = [part.strip() for part in value.split(",")]
        if not parts or any(not part for part in parts):
            raise ValueError("api_allowed_origins must list loopback origins separated by commas")
        canonical = [
            validate_loopback_origin(origin, field_name="api_allowed_origins") for origin in parts
        ]
        return ",".join(canonical)

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        """Return the validated CORS/Origin allowlist as canonical origins."""
        return tuple(self.api_allowed_origins.split(","))

    @field_validator("pdf_docker_socket")
    @classmethod
    def _local_docker_socket(cls, value: Path) -> Path:
        if not value.is_absolute() or any(
            ch in "#?%" or ord(ch) < 33 or ord(ch) == 127 for ch in str(value)
        ):
            raise ValueError("pdf_docker_socket must be an absolute local socket path")
        return value

    @field_validator("pdf_sandbox_image_id", mode="before")
    @classmethod
    def _optional_sandbox_image(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("embedding_model")
    @classmethod
    def _validate_optional_embedding_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        return validate_embedding_model_name(value)

    @field_validator("omlx_model_sha256", mode="before")
    @classmethod
    def _optional_model_digest(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("generation_model")
    @classmethod
    def _validate_optional_generation_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        return validate_generation_model_name(value)

    @field_validator("embedding_document_prefix", "embedding_query_prefix")
    @classmethod
    def _validate_optional_prefixes(cls, value: str) -> str:
        return validate_embedding_prefix(value)

    @model_validator(mode="after")
    def _validate_chunk_overlap(self) -> Settings:
        if self.chunk_overlap_chars >= self.chunk_max_chars:
            raise ValueError("chunk_overlap_chars must be smaller than chunk_max_chars")
        if self.analysis_max_context_chars >= self.analysis_max_prompt_chars:
            raise ValueError(
                "analysis_max_context_chars must be smaller than analysis_max_prompt_chars"
            )
        return self
