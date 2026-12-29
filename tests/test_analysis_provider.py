"""Offline tests for the hardened loopback Ollama generation adapter."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from lexground.analyze.models import AnalysisError, FindingDraft, GenerationOptions
from lexground.analyze.provider import OllamaFindingModel
from lexground.models import ErrorCode

pytestmark = pytest.mark.unit

SCHEMA = FindingDraft.model_json_schema()
OPTIONS = GenerationOptions(
    temperature=0.0,
    seed=7,
    max_predict=256,
    num_ctx=4096,
)
VALID_CONTENT = json.dumps(
    {
        "answer": "The notice period is thirty days.",
        "abstained": False,
        "abstention_reason": None,
        "claims": [],
    }
)


def _handler(
    *,
    chat_payload: dict[str, object] | None = None,
    status: int = 200,
    raw_chat: bytes | None = None,
    model_name: str = "gpt-oss:20b",
    tags_models: list[dict[str, object]] | None = None,
    capabilities: list[str] | None = None,
    context_length: int = 131072,
) -> tuple[Callable[[httpx.Request], httpx.Response], list[dict[str, object]]]:
    calls: list[dict[str, object]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        calls.append({"method": request.method, "path": path, "body": body})
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.22"})
        if path == "/api/tags":
            entries = tags_models
            if entries is None:
                entries = [
                    {"name": "other:latest", "digest": "a" * 64},
                    {"name": model_name, "digest": "f" * 64},
                ]
            return httpx.Response(200, json={"models": entries})
        if path == "/api/show":
            return httpx.Response(
                200,
                json={
                    "capabilities": capabilities if capabilities is not None else ["completion"],
                    "model_info": {
                        "general.architecture": "test",
                        "test.context_length": context_length,
                    },
                },
            )
        if path == "/api/chat":
            if status != 200:
                return httpx.Response(status, json={"error": "synthetic provider error"})
            if raw_chat is not None:
                return httpx.Response(
                    200,
                    content=raw_chat,
                    headers={"content-type": "application/json"},
                )
            payload: dict[str, object] = {
                "model": model_name,
                "message": {"role": "assistant", "content": VALID_CONTENT},
                "done": True,
                "done_reason": "stop",
                "eval_count": 42,
                "prompt_eval_count": 123,
            }
            if chat_payload:
                payload.update(chat_payload)
            return httpx.Response(200, json=payload)
        return httpx.Response(404, json={"error": "not found"})

    return handle, calls


def _model(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    model: str = "gpt-oss:20b",
) -> OllamaFindingModel:
    return OllamaFindingModel(
        host="http://127.0.0.1:11434",
        model=model,
        transport=httpx.MockTransport(handler),
    )


def test_identity_and_generate_request_shape_and_metadata_offline() -> None:
    handler, calls = _handler()
    with _model(handler) as model:
        identity = model.identity()
        assert identity.model == "gpt-oss:20b"
        assert identity.model_digest == "f" * 64
        assert identity.context_length == 131072
        assert identity.capabilities == ["completion"]
        assert identity.server_version == "0.40.22"
        # Identity is cached after the first resolution.
        assert model.identity() == identity
        assert [call["path"] for call in calls] == [
            "/api/version",
            "/api/tags",
            "/api/show",
        ]
        completion = model.generate(
            system="fixed system instructions",
            user="untrusted JSON evidence",
            schema=SCHEMA,
            options=OPTIONS,
            timeout_seconds=12.5,
        )
    assert completion.content == VALID_CONTENT
    assert completion.model == "gpt-oss:20b"
    assert completion.done is True
    assert completion.done_reason == "stop"
    assert completion.eval_count == 42
    assert completion.prompt_eval_count == 123
    chat_call = next(call for call in calls if call["path"] == "/api/chat")
    body = chat_call["body"]
    assert isinstance(body, dict)
    assert body["model"] == "gpt-oss:20b"
    assert body["stream"] is False
    assert body["think"] is False
    assert body["truncate"] is False
    assert body["shift"] is False
    assert body["format"] == SCHEMA
    assert body["options"] == {
        "temperature": 0.0,
        "seed": 7,
        "num_predict": 256,
        "num_ctx": 4096,
    }
    assert "tools" not in body
    assert "functions" not in body
    messages = body["messages"]
    assert isinstance(messages, list)
    assert [message["role"] for message in messages] == ["system", "user"]
    assert messages[0]["content"] == "fixed system instructions"
    assert messages[1]["content"] == "untrusted JSON evidence"
    with pytest.raises(AnalysisError) as exc_info:
        model.identity()
    assert exc_info.value.code is ErrorCode.GENERATION_UNAVAILABLE


def test_identity_failures_are_structured_and_content_free() -> None:
    missing_handler, _ = _handler(tags_models=[{"name": "other:latest", "digest": "a" * 64}])
    missing = _model(missing_handler)
    with pytest.raises(AnalysisError) as exc_info:
        missing.identity()
    assert exc_info.value.code is ErrorCode.GENERATION_MODEL_NOT_INSTALLED
    missing.close()

    unsupported_handler, _ = _handler(capabilities=["embedding"])
    unsupported = _model(unsupported_handler)
    with pytest.raises(AnalysisError) as exc_info:
        unsupported.identity()
    assert exc_info.value.code is ErrorCode.GENERATION_MODEL_NOT_SUPPORTED
    unsupported.close()

    bad_digest_handler, _ = _handler(
        tags_models=[{"name": "gpt-oss:20b", "digest": "not-a-digest"}]
    )
    bad_digest = _model(bad_digest_handler)
    with pytest.raises(AnalysisError) as exc_info:
        bad_digest.identity()
    assert exc_info.value.code is ErrorCode.GENERATION_INVALID_RESPONSE
    bad_digest.close()


def test_transport_timeout_unavailable_redirect_and_error_status_offline() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("synthetic timeout", request=request)

    timeout_model = _model(timeout_handler)
    with pytest.raises(AnalysisError) as exc_info:
        timeout_model.generate(
            system="s",
            user="u",
            schema=SCHEMA,
            options=OPTIONS,
            timeout_seconds=1.0,
        )
    assert exc_info.value.code is ErrorCode.GENERATION_TIMEOUT
    timeout_model.close()

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("synthetic unavailable", request=request)

    unavailable_model = _model(connect_handler)
    with pytest.raises(AnalysisError) as exc_info:
        unavailable_model.generate(
            system="s",
            user="u",
            schema=SCHEMA,
            options=OPTIONS,
            timeout_seconds=1.0,
        )
    assert exc_info.value.code is ErrorCode.GENERATION_UNAVAILABLE
    unavailable_model.close()

    def redirect_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://example.invalid/elsewhere"})

    redirect_model = _model(redirect_handler)
    with pytest.raises(AnalysisError) as exc_info:
        redirect_model.generate(
            system="s",
            user="u",
            schema=SCHEMA,
            options=OPTIONS,
            timeout_seconds=1.0,
        )
    assert exc_info.value.code is ErrorCode.GENERATION_REDIRECT_BLOCKED
    redirect_model.close()

    error_handler, _ = _handler(status=500)
    error_model = _model(error_handler)
    with pytest.raises(AnalysisError) as exc_info:
        error_model.generate(
            system="s",
            user="u",
            schema=SCHEMA,
            options=OPTIONS,
            timeout_seconds=1.0,
        )
    assert exc_info.value.code is ErrorCode.GENERATION_PROVIDER_ERROR
    assert "synthetic provider error" not in exc_info.value.message
    error_model.close()


def test_malformed_incomplete_wrong_model_and_tool_call_responses_fail_closed() -> None:
    cases: list[tuple[dict[str, object] | None, bytes | None, ErrorCode]] = [
        (None, b"not json", ErrorCode.GENERATION_INVALID_RESPONSE),
        (None, b"[]", ErrorCode.GENERATION_INVALID_RESPONSE),
        ({"model": "other-model"}, None, ErrorCode.GENERATION_INVALID_RESPONSE),
        (
            {"message": {"role": "assistant", "content": ""}},
            None,
            ErrorCode.GENERATION_INVALID_RESPONSE,
        ),
        (
            {
                "message": {
                    "role": "assistant",
                    "content": VALID_CONTENT,
                    "tool_calls": [{"function": {"name": "read_file", "arguments": "{}"}}],
                }
            },
            None,
            ErrorCode.GENERATION_INVALID_RESPONSE,
        ),
        ({"done": False, "done_reason": "length"}, None, ErrorCode.GENERATION_INCOMPLETE),
    ]
    for chat_payload, raw_chat, expected_code in cases:
        handler, _ = _handler(chat_payload=chat_payload, raw_chat=raw_chat)
        model = _model(handler)
        with pytest.raises(AnalysisError) as exc_info:
            model.generate(
                system="s",
                user="u",
                schema=SCHEMA,
                options=OPTIONS,
                timeout_seconds=1.0,
            )
        assert exc_info.value.code is expected_code
        assert "not json" not in exc_info.value.message.lower()
        model.close()


def test_context_limit_error_status_is_classified() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/chat":
            return httpx.Response(
                400,
                json={"error": "input exceeds maximum context length and cannot be truncated"},
            )
        return httpx.Response(404)

    model = _model(handler)
    with pytest.raises(AnalysisError) as exc_info:
        model.generate(
            system="s",
            user="u",
            schema=SCHEMA,
            options=OPTIONS,
            timeout_seconds=1.0,
        )
    assert exc_info.value.code is ErrorCode.GENERATION_CONTEXT_LIMIT
    model.close()


def test_adapter_rejects_remote_hosts_cloud_models_and_bad_timeouts() -> None:
    with pytest.raises(ValueError):
        OllamaFindingModel(host="http://192.168.1.10:11434", model="gpt-oss:20b")
    with pytest.raises(ValueError):
        OllamaFindingModel(host="https://api.example.com", model="gpt-oss:20b")
    with pytest.raises(ValueError):
        OllamaFindingModel(host="http://127.0.0.1:11434", model="gpt-oss:20b:cloud")
    with pytest.raises(ValueError):
        OllamaFindingModel(host="http://127.0.0.1:11434", model="gpt-oss:20b", timeout_seconds=0)


def test_installed_remote_model_alias_is_refused_before_chat() -> None:
    handler, calls = _handler(
        tags_models=[
            {
                "name": "gpt-oss:20b",
                "digest": "f" * 64,
                "remote_host": "https://example.invalid",
                "remote_model": "remote",
            }
        ]
    )
    with _model(handler) as model, pytest.raises(AnalysisError) as caught:
        model.identity()
    assert caught.value.code is ErrorCode.GENERATION_MODEL_NOT_SUPPORTED
    assert [call["path"] for call in calls] == ["/api/version", "/api/tags"]
