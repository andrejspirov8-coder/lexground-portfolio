"""Offline checks for the opt-in oMLX generation provider."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from lexground.analyze.models import AnalysisError, GenerationOptions
from lexground.analyze.omlx import OmlxFindingModel
from lexground.analyze.prompt import finding_draft_schema
from lexground.config import Settings
from lexground.models import ErrorCode
from lexground.service import LexGroundService

TAG = "Qwen4-test"
DIGEST = "e" * 64
OPTIONS = GenerationOptions(max_predict=256, num_ctx=8192, seed=0, temperature=0)


def test_selecting_omlx_is_explicit() -> None:
    assert Settings().generation_provider == "ollama"
    settings = Settings(
        generation_provider="omlx",
        generation_model=TAG,
        omlx_model_sha256=DIGEST,
    )
    service = LexGroundService(settings)
    provider = service._default_generation_provider(settings)
    assert isinstance(provider, OmlxFindingModel)
    provider.close()


@pytest.mark.parametrize("external", [False, True])
def test_local_transport_identity_and_chat(external: bool) -> None:
    requests: list[httpx.Request] = []

    def response(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/openapi.json":
            return httpx.Response(200, json={"info": {"version": "0.8.7"}})
        if request.url.path == "/v1/models/status":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "id": TAG,
                            "source_type": "local",
                            "distributed": False,
                            "model_type": "vlm",
                            "engine_type": "vlm",
                            "model_context_length": 32768,
                            "max_context_window": None,
                            "max_tokens": None,
                            "estimated_size": 300,
                            "external_engine": "external" if external else None,
                        }
                    ]
                },
            )
        if request.url.path == "/v1/chat/completions":
            return httpx.Response(
                200,
                json={
                    "model": TAG,
                    "choices": [
                        {"message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}
                    ],
                    "usage": {"prompt_tokens": 22, "completion_tokens": 2},
                },
            )
        raise AssertionError(request.url.path)

    with OmlxFindingModel(
        host="http://127.0.0.1:8000",
        model=TAG,
        model_sha256=DIGEST,
        transport=httpx.MockTransport(response),
    ) as provider:
        if external:
            with pytest.raises(AnalysisError) as caught:
                provider.generate(
                    system="rules",
                    user="evidence",
                    schema=finding_draft_schema(),
                    options=OPTIONS,
                    timeout_seconds=1,
                )
            assert caught.value.code is ErrorCode.GENERATION_MODEL_NOT_SUPPORTED
            assert all(r.url.path != "/v1/chat/completions" for r in requests)
        else:
            assert provider.identity().model_digest == DIGEST
            assert provider.identity().model_digest_kind == "local_artifact_manifest"
            assert provider.identity().descriptor_sha256
            result = provider.generate(
                system="rules",
                user="evidence",
                schema=finding_draft_schema(),
                options=OPTIONS,
                timeout_seconds=1,
            )
            assert result.model == TAG and result.prompt_eval_count == 22
            body = json.loads(requests[-1].content)
            assert body["response_format"]["json_schema"]["strict"] is True
            assert body["enable_thinking"] is False
            assert body["max_tokens"] == OPTIONS.max_predict
            assert "tools" not in body
            assert all(request.url.host == "127.0.0.1" for request in requests)


def test_omlx_refuses_remote_origins_and_redirects() -> None:
    with pytest.raises(ValueError):
        OmlxFindingModel(host="http://example.invalid:8000", model=TAG)
    requests: list[httpx.Request] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(302, headers={"Location": "http://example.invalid/elsewhere"})

    with (
        OmlxFindingModel(
            host="http://127.0.0.1:8000", model=TAG, transport=httpx.MockTransport(redirect)
        ) as model,
        pytest.raises(AnalysisError) as caught,
    ):
        model.generate(
            system="rules",
            user="evidence",
            schema=finding_draft_schema(),
            options=OPTIONS,
            timeout_seconds=1,
        )
    assert caught.value.code is ErrorCode.GENERATION_REDIRECT_BLOCKED
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("response_updates", "error"),
    [
        ({"finish_reason": "length"}, ErrorCode.GENERATION_INCOMPLETE),
        (
            {"message": {"role": "assistant", "tool_calls": [{}]}},
            ErrorCode.GENERATION_INVALID_RESPONSE,
        ),
        (
            {"message": {"role": "assistant", "function_call": {"name": "a"}}},
            ErrorCode.GENERATION_INVALID_RESPONSE,
        ),
    ],
)
def test_incomplete_or_tool_responses_are_rejected(
    response_updates: dict[str, object],
    error: ErrorCode,
) -> None:
    with (
        OmlxFindingModel(host="http://127.0.0.1:8000", model=TAG) as model,
        pytest.raises(AnalysisError) as caught,
    ):
        model._completion(
            {
                "model": TAG,
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "{}"},
                        "finish_reason": "stop",
                        **response_updates,
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 2},
            },
            budget=512,
            max_predict=50,
        )
    assert caught.value.code is error


def test_model_file_manifest_is_deterministic_and_sensitive_to_weights(tmp_path: Path) -> None:
    from tools.fingerprint_omlx_model import fingerprint

    (tmp_path / "config.json").write_text("{}")
    weights = tmp_path / "model.safetensors"
    weights.write_bytes(b"synthetic model weights")
    first = fingerprint(tmp_path, TAG)
    (tmp_path / "README.md").write_text("Notes are outside the model fingerprint.")
    assert fingerprint(tmp_path, TAG) == first
    weights.write_bytes(b"changed")
    assert fingerprint(tmp_path, TAG)["model_sha256"] != first["model_sha256"]
