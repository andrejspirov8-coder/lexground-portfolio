"""Local Ollama embedding adapter and embedding response validation.

The adapter uses a direct HTTP client so the transport controls are explicit:
loopback-only endpoint, no environment proxies, no redirect following, finite
connect/request timeouts, bounded batches and ``truncate=false``. It never logs
document or query text and maps provider failures to structured error codes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Protocol

import httpx

from lexground.config import validate_embedding_model_name, validate_loopback_host
from lexground.models import ErrorCode
from lexground.retrieval_models import EmbeddingIdentity, RetrievalError

_CONTEXT_LENGTH_MARKERS = (
    "context length",
    "context window",
    "maximum context",
    "input length",
    "too long",
    "truncate",
)


class EmbeddingProvider(Protocol):
    """Minimal embedding provider interface used by the indexing service."""

    @property
    def model(self) -> str: ...

    def identity(self) -> EmbeddingIdentity: ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...

    def close(self) -> None: ...


def validate_embedding_vectors(
    vectors: object,
    *,
    expected_count: int,
    expected_dimensions: int,
) -> list[list[float]]:
    """Validate embedding count, dimensions and finiteness, failing closed."""
    if not isinstance(vectors, (list, tuple)):
        raise RetrievalError(
            ErrorCode.EMBEDDING_INVALID_RESPONSE,
            "Embedding provider returned a malformed vector list.",
        )
    if len(vectors) != expected_count:
        raise RetrievalError(
            ErrorCode.EMBEDDING_INVALID_RESPONSE,
            "Embedding provider returned the wrong number of vectors.",
        )
    validated: list[list[float]] = []
    for vector in vectors:
        if not isinstance(vector, (list, tuple)):
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Embedding provider returned a malformed vector.",
            )
        if not vector:
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Embedding provider returned an empty vector.",
            )
        if len(vector) != expected_dimensions:
            raise RetrievalError(
                ErrorCode.EMBEDDING_DIMENSION_MISMATCH,
                "Embedding vector dimension does not match the indexed model dimension.",
            )
        row: list[float] = []
        for value in vector:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise RetrievalError(
                    ErrorCode.EMBEDDING_INVALID_RESPONSE,
                    "Embedding vector contains a non-numeric value.",
                )
            number = float(value)
            if not math.isfinite(number):
                raise RetrievalError(
                    ErrorCode.EMBEDDING_INVALID_RESPONSE,
                    "Embedding vector contains a non-finite value.",
                )
            row.append(number)
        validated.append(row)
    return validated


class OllamaEmbeddingProvider:
    """Hardened local Ollama ``/api/embed`` adapter."""

    def __init__(
        self,
        *,
        host: str,
        model: str,
        timeout_seconds: float,
        max_batch_size: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._host = validate_loopback_host(host)
        self._model = validate_embedding_model_name(model)
        if timeout_seconds <= 0:
            raise ValueError("embedding timeout must be positive")
        if not 1 <= max_batch_size <= 256:
            raise ValueError("embedding batch size must be between 1 and 256")
        self._timeout_seconds = timeout_seconds
        self._max_batch_size = max_batch_size
        self._identity: EmbeddingIdentity | None = None
        self._closed = False
        effective_transport = transport or httpx.HTTPTransport(trust_env=False, retries=0)
        self._client = httpx.Client(
            base_url=self._host.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 5.0)),
            follow_redirects=False,
            trust_env=False,
            transport=effective_transport,
            headers={"Accept": "application/json"},
        )

    @property
    def model(self) -> str:
        return self._model

    def __enter__(self) -> OllamaEmbeddingProvider:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._client.close()

    def _require_client(self) -> httpx.Client:
        if self._closed:
            raise RetrievalError(
                ErrorCode.EMBEDDING_UNAVAILABLE,
                "Embedding provider is closed.",
            )
        return self._client

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, object] | None = None,
    ) -> dict[str, Any]:
        client = self._require_client()
        try:
            response = client.request(method, path, json=payload)
        except httpx.TimeoutException as exc:
            raise RetrievalError(
                ErrorCode.EMBEDDING_TIMEOUT,
                "Embedding provider request timed out.",
            ) from exc
        except httpx.ConnectError as exc:
            raise RetrievalError(
                ErrorCode.EMBEDDING_UNAVAILABLE,
                "Embedding provider is unavailable on the loopback endpoint.",
            ) from exc
        except httpx.HTTPError as exc:
            raise RetrievalError(
                ErrorCode.EMBEDDING_PROVIDER_ERROR,
                "Embedding provider request failed.",
            ) from exc
        if 300 <= response.status_code < 400:
            raise RetrievalError(
                ErrorCode.EMBEDDING_REDIRECT_BLOCKED,
                "Embedding provider returned a redirect; redirects are not followed.",
            )
        if response.status_code >= 400:
            body = response.text.lower()
            if path == "/api/embed" and any(marker in body for marker in _CONTEXT_LENGTH_MARKERS):
                raise RetrievalError(
                    ErrorCode.EMBEDDING_TRUNCATED,
                    "Embedding input exceeds the model context; truncation is disabled.",
                )
            raise RetrievalError(
                ErrorCode.EMBEDDING_PROVIDER_ERROR,
                f"Embedding provider returned HTTP {response.status_code}.",
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Embedding provider returned invalid JSON.",
            ) from exc
        if not isinstance(data, dict):
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Embedding provider returned an unexpected JSON shape.",
            )
        return data

    def identity(self) -> EmbeddingIdentity:
        """Read the installed model tag, digest, capability and dimension."""
        self._require_client()
        if self._identity is not None:
            return self._identity
        tags = self._request_json("GET", "/api/tags")
        models = tags.get("models")
        if not isinstance(models, list):
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Embedding provider model list is malformed.",
            )
        digest: str | None = None
        for entry in models:
            if not isinstance(entry, dict):
                continue
            if entry.get("name") == self._model:
                candidate = entry.get("digest")
                if isinstance(candidate, str):
                    digest = candidate
                break
        if digest is None:
            raise RetrievalError(
                ErrorCode.EMBEDDING_MODEL_NOT_INSTALLED,
                "Configured embedding model is not installed locally.",
            )
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Embedding provider returned an invalid model digest.",
            )
        show = self._request_json("POST", "/api/show", {"model": self._model})
        capabilities = show.get("capabilities")
        if not isinstance(capabilities, list) or "embedding" not in capabilities:
            raise RetrievalError(
                ErrorCode.EMBEDDING_MODEL_NOT_SUPPORTED,
                "Configured local model does not declare embedding capability.",
            )
        dimensions = _extract_dimension(show)
        identity = EmbeddingIdentity(
            model=self._model,
            model_digest=digest,
            dimensions=dimensions,
        )
        self._identity = identity
        return identity

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed one bounded batch with ``truncate=false`` and strict validation."""
        if not isinstance(texts, Sequence) or isinstance(texts, (str, bytes)):
            raise RetrievalError(
                ErrorCode.EMBEDDING_PROVIDER_ERROR,
                "Embedding input must be a sequence of text values.",
            )
        batch = list(texts)
        if not batch:
            return []
        if len(batch) > self._max_batch_size:
            raise RetrievalError(
                ErrorCode.EMBEDDING_PROVIDER_ERROR,
                "Embedding batch exceeds the configured bound.",
            )
        if any(not isinstance(text, str) for text in batch):
            raise RetrievalError(
                ErrorCode.EMBEDDING_PROVIDER_ERROR,
                "Embedding input must be text.",
            )
        identity = self.identity()
        data = self._request_json(
            "POST",
            "/api/embed",
            {
                "model": self._model,
                "input": batch,
                "truncate": False,
            },
        )
        response_model = data.get("model")
        if response_model != self._model:
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Embedding provider returned a different model identity.",
            )
        return validate_embedding_vectors(
            data.get("embeddings"),
            expected_count=len(batch),
            expected_dimensions=identity.dimensions,
        )


def _extract_dimension(show: dict[str, Any]) -> int:
    """Extract a single embedding dimension from Ollama model metadata."""
    model_info = show.get("model_info")
    candidates: set[int] = set()
    if isinstance(model_info, dict):
        for key, value in model_info.items():
            if (
                isinstance(key, str)
                and key.endswith(".embedding_length")
                and isinstance(value, int)
                and not isinstance(value, bool)
                and value > 0
            ):
                candidates.add(value)
    details = show.get("details")
    if isinstance(details, dict):
        value = details.get("embedding_length")
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            candidates.add(value)
    if len(candidates) != 1:
        raise RetrievalError(
            ErrorCode.EMBEDDING_INVALID_RESPONSE,
            "Embedding provider did not report one unambiguous vector dimension.",
        )
    return next(iter(candidates))
