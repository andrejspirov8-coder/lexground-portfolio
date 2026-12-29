"""Offline tests for embedding validation and the hardened Ollama adapter."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from lexground.embeddings import OllamaEmbeddingProvider, validate_embedding_vectors
from lexground.models import ErrorCode
from lexground.retrieval_models import RetrievalError

MODEL = "nomic-embed-text:latest"
DIGEST = "ab" * 32


def _error_code(exc_info: pytest.ExceptionInfo[RetrievalError]) -> ErrorCode:
    return exc_info.value.code


def _json_response(payload: Any, status_code: int = 200) -> httpx.Response:
    return httpx.Response(status_code, content=json.dumps(payload).encode("utf-8"))


def _provider(handler: Any, **overrides: Any) -> OllamaEmbeddingProvider:
    transport = httpx.MockTransport(handler)
    values: dict[str, Any] = {
        "host": "http://127.0.0.1:11434",
        "model": MODEL,
        "timeout_seconds": 2.5,
        "max_batch_size": 4,
        "transport": transport,
    }
    values.update(overrides)
    return OllamaEmbeddingProvider(**values)


def _identity_handler(
    *,
    capabilities: list[str] | None = None,
    model_info: dict[str, Any] | None = None,
    embed_handler: Any = None,
) -> Any:
    requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode("utf-8") if request.content else ""
        requests.append(
            {
                "method": request.method,
                "url": str(request.url),
                "body": json.loads(body) if body else None,
            }
        )
        if request.url.path == "/api/tags":
            return _json_response({"models": [{"name": MODEL, "digest": DIGEST}]})
        if request.url.path == "/api/show":
            return _json_response(
                {
                    "capabilities": capabilities if capabilities is not None else ["embedding"],
                    "model_info": model_info
                    if model_info is not None
                    else {"nomic-bert.embedding_length": 4},
                }
            )
        if request.url.path == "/api/embed" and embed_handler is not None:
            embedded = embed_handler(request)
            if not isinstance(embedded, httpx.Response):
                raise AssertionError("embed handler must return an httpx.Response")
            return embedded
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    handler.requests = requests  # type: ignore[attr-defined]
    return handler


@pytest.mark.parametrize(
    ("vectors", "count", "dims", "code"),
    [
        ([], 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
        ([[1.0, 2.0], [3.0, 4.0]], 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
        ("not-a-list", 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
        ([[]], 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
        ([[1.0]], 1, 2, ErrorCode.EMBEDDING_DIMENSION_MISMATCH),
        ([[1.0, 2.0, 3.0]], 1, 2, ErrorCode.EMBEDDING_DIMENSION_MISMATCH),
        ([["1", 2.0]], 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
        ([[True, 2.0]], 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
        ([[float("nan"), 2.0]], 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
        ([[float("inf"), 2.0]], 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
        (["bad"], 1, 2, ErrorCode.EMBEDDING_INVALID_RESPONSE),
    ],
)
def test_validate_embedding_vectors_fails_closed(
    vectors: object,
    count: int,
    dims: int,
    code: ErrorCode,
) -> None:
    with pytest.raises(RetrievalError) as exc_info:
        validate_embedding_vectors(
            vectors,
            expected_count=count,
            expected_dimensions=dims,
        )
    assert _error_code(exc_info) is code


def test_validate_embedding_vectors_accepts_numeric_values() -> None:
    assert validate_embedding_vectors(
        [[1, 2.5, -3]],
        expected_count=1,
        expected_dimensions=3,
    ) == [[1.0, 2.5, -3.0]]


def test_ollama_identity_and_embed_request_contract() -> None:
    def embed_handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload == {
            "model": MODEL,
            "input": ["first text", "second text"],
            "truncate": False,
        }
        return _json_response(
            {
                "model": MODEL,
                "embeddings": [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]],
            }
        )

    handler = _identity_handler(embed_handler=embed_handler)
    with _provider(handler) as provider:
        identity = provider.identity()
        assert identity.model == MODEL
        assert identity.model_digest == DIGEST
        assert identity.dimensions == 4
        assert provider.identity() is identity
        assert provider.model == MODEL
        vectors = provider.embed(["first text", "second text"])
        assert vectors == [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
        # Identity calls are cached; /api/embed is the only additional request.
        assert [entry["method"] for entry in handler.requests] == [
            "GET",
            "POST",
            "POST",
        ]
        assert [entry["url"] for entry in handler.requests] == [
            "http://127.0.0.1:11434/api/tags",
            "http://127.0.0.1:11434/api/show",
            "http://127.0.0.1:11434/api/embed",
        ]
        show_body = handler.requests[1]["body"]
        assert show_body == {"model": MODEL}
    with pytest.raises(RetrievalError) as exc_info:
        provider.identity()
    assert _error_code(exc_info) is ErrorCode.EMBEDDING_UNAVAILABLE


def test_ollama_empty_batch_makes_no_requests_and_batch_bound_enforced() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request should be made")

    with _provider(handler, max_batch_size=2) as provider:
        assert provider.embed([]) == []
        with pytest.raises(RetrievalError) as exc_info:
            provider.embed(["a", "b", "c"])
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_PROVIDER_ERROR
        with pytest.raises(RetrievalError) as exc_info:
            provider.embed([123])  # type: ignore[list-item]
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_PROVIDER_ERROR


def test_ollama_model_missing_or_unsupported() -> None:
    def no_models(request: httpx.Request) -> httpx.Response:
        return _json_response({"models": [{"name": "other:latest", "digest": DIGEST}]})

    with _provider(no_models) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.identity()
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_MODEL_NOT_INSTALLED

    handler = _identity_handler(capabilities=["completion"])
    with _provider(handler) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.identity()
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_MODEL_NOT_SUPPORTED

    def bad_tags(request: httpx.Request) -> httpx.Response:
        return _json_response({"models": [{"name": MODEL, "digest": "short"}]})

    with _provider(bad_tags) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.identity()
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_INVALID_RESPONSE


def test_ollama_dimension_must_be_unambiguous() -> None:
    handler = _identity_handler(
        model_info={
            "a.embedding_length": 4,
            "b.embedding_length": 8,
        }
    )
    with _provider(handler) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.identity()
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_INVALID_RESPONSE

    handler = _identity_handler(model_info={"a.context_length": 2048})
    with _provider(handler) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.identity()
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_INVALID_RESPONSE


def test_ollama_embed_response_validation_cases() -> None:
    cases: list[tuple[Any, ErrorCode]] = [
        (
            {"model": "other:latest", "embeddings": [[1.0] * 4]},
            ErrorCode.EMBEDDING_INVALID_RESPONSE,
        ),
        (
            {"model": MODEL, "embeddings": [[1.0] * 4, [1.0] * 4]},
            ErrorCode.EMBEDDING_INVALID_RESPONSE,
        ),
        ({"model": MODEL, "embeddings": [[1.0] * 3]}, ErrorCode.EMBEDDING_DIMENSION_MISMATCH),
        ({"model": MODEL, "embeddings": []}, ErrorCode.EMBEDDING_INVALID_RESPONSE),
    ]
    for response_payload, expected in cases:
        handler = _identity_handler(
            embed_handler=lambda request, payload=response_payload: _json_response(payload)
        )
        with _provider(handler) as provider:
            with pytest.raises(RetrievalError) as exc_info:
                provider.embed(["one text"])
            assert _error_code(exc_info) is expected

    # Raw JSON with NaN is rejected by the finite-number validator.
    def nan_handler(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"model": MODEL, "embeddings": [[float("nan")] * 4]})
        return httpx.Response(200, content=body.encode("utf-8"))

    handler = _identity_handler(embed_handler=nan_handler)
    with _provider(handler) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.embed(["one text"])
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_INVALID_RESPONSE

    # Malformed JSON is a structured invalid-response error.
    handler = _identity_handler(
        embed_handler=lambda request: httpx.Response(200, content=b"not json")
    )
    with _provider(handler) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.embed(["one text"])
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_INVALID_RESPONSE


def test_ollama_http_errors_redirects_and_timeouts_are_structured() -> None:
    def embed_error(status_code: int, message: str) -> Any:
        def embed_handler(request: httpx.Request) -> httpx.Response:
            return _json_response({"error": message}, status_code=status_code)

        return _identity_handler(embed_handler=embed_handler)

    cases: list[tuple[Any, ErrorCode]] = [
        (
            embed_error(400, "input length exceeds the context length"),
            ErrorCode.EMBEDDING_TRUNCATED,
        ),
        (
            embed_error(400, "cannot truncate input"),
            ErrorCode.EMBEDDING_TRUNCATED,
        ),
        (
            embed_error(500, "internal error with secret document text"),
            ErrorCode.EMBEDDING_PROVIDER_ERROR,
        ),
        (
            _identity_handler(
                embed_handler=lambda request: httpx.Response(
                    302,
                    headers={"location": "https://example.com/steal"},
                )
            ),
            ErrorCode.EMBEDDING_REDIRECT_BLOCKED,
        ),
    ]
    for handler, expected in cases:
        with _provider(handler) as provider:
            with pytest.raises(RetrievalError) as exc_info:
                provider.embed(["private clause text"])
            assert _error_code(exc_info) is expected
            assert "secret document text" not in exc_info.value.message
            assert "private clause text" not in exc_info.value.message

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with _provider(timeout_handler) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.identity()
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_TIMEOUT

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with _provider(connect_handler) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.identity()
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_UNAVAILABLE

    def malformed_tags(request: httpx.Request) -> httpx.Response:
        return _json_response({"models": "wrong"})

    with _provider(malformed_tags) as provider:
        with pytest.raises(RetrievalError) as exc_info:
            provider.identity()
        assert _error_code(exc_info) is ErrorCode.EMBEDDING_INVALID_RESPONSE


@pytest.mark.parametrize(
    "host",
    [
        "http://192.168.1.10:11434",
        "https://api.example.com",
        "http://127.0.0.1:11434/prefix",
        "http://user:pass@127.0.0.1:11434",
        "http://127.0.0.1:not-a-port",
    ],
)
def test_ollama_adapter_rejects_non_loopback_or_malformed_hosts(host: str) -> None:
    with pytest.raises(ValueError):
        _provider(lambda request: httpx.Response(200), host=host)


@pytest.mark.parametrize(
    "model",
    ["nomic-embed-text:cloud", "nomic-embed-text-cloud", "", "bad tag"],
)
def test_ollama_adapter_rejects_cloud_or_malformed_model_tags(model: str) -> None:
    with pytest.raises(ValueError):
        _provider(lambda request: httpx.Response(200), model=model)
