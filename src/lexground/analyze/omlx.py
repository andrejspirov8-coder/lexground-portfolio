"""Opt-in local oMLX adapter for strict, tool-free chat completions."""

from __future__ import annotations

import re
from typing import Any

import httpx

from lexground.analyze.models import (
    AnalysisError,
    GenerationModelIdentity,
    GenerationOptions,
    sha256_json,
)
from lexground.analyze.provider import GenerationCompletion, LocalGenerationClient, _parse_count
from lexground.models import ErrorCode

_CONTEXT_RESERVE = 256


class OmlxFindingModel(LocalGenerationClient):
    """Use one explicitly selected local oMLX model and record its provenance."""

    def __init__(
        self,
        *,
        host: str,
        model: str,
        model_sha256: str | None = None,
        timeout_seconds: float = 60,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if model_sha256 is not None and not re.fullmatch(r"[a-f0-9]{64}", model_sha256):
            raise ValueError("Expected a lowercase SHA-256 model fingerprint")
        super().__init__(
            host=host, model=model, timeout_seconds=timeout_seconds, transport=transport
        )
        self._model_sha256 = model_sha256

    def identity(self) -> GenerationModelIdentity:
        self._require_client()
        if self._identity is not None:
            return self._identity
        models = self._request_json("GET", "/v1/models/status").get("models")
        if not isinstance(models, list):
            raise _invalid("oMLX returned malformed model status.")
        status = next(
            (item for item in models if isinstance(item, dict) and item.get("id") == self.model),
            None,
        )
        if status is None:
            raise AnalysisError(
                ErrorCode.GENERATION_MODEL_NOT_INSTALLED, "The selected oMLX model is unavailable."
            )
        if (
            status.get("source_type") != "local"
            or status.get("distributed") is not False
            or status.get("external_engine") is not None
            or status.get("model_type") not in {"llm", "vlm"}
        ):
            raise AnalysisError(
                ErrorCode.GENERATION_MODEL_NOT_SUPPORTED,
                "oMLX model must declare local, single-server text generation.",
            )
        version_info = self._request_json("GET", "/openapi.json").get("info")
        version = version_info.get("version") if isinstance(version_info, dict) else None
        if not isinstance(version, str) or not version.strip():
            raise _invalid("oMLX returned no server version.")
        limits = [
            size
            for key in ("model_context_length", "max_context_window")
            if (size := _parse_count(status.get(key), key)) is not None and size > 0
        ]
        if not limits:
            raise _invalid("oMLX returned no positive context limit.")
        descriptor = {
            key: status.get(key)
            for key in (
                "id",
                "source_type",
                "model_type",
                "engine_type",
                "estimated_size",
                "model_context_length",
                "max_context_window",
                "max_tokens",
                "model_format",
            )
        }
        descriptor_sha = sha256_json({"runtime": version, "model": descriptor})
        self._identity = GenerationModelIdentity(
            model=self.model,
            model_digest=self._model_sha256 or descriptor_sha,
            model_digest_kind=(
                "local_artifact_manifest" if self._model_sha256 else "local_model_descriptor"
            ),
            descriptor_sha256=descriptor_sha,
            context_length=min(limits),
            capabilities=["completion"],
            server_version=version,
        )
        return self._identity

    def generate(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, object],
        options: GenerationOptions,
        timeout_seconds: float,
    ) -> GenerationCompletion:
        if timeout_seconds <= 0:
            raise AnalysisError(
                ErrorCode.INVALID_ANALYSIS_OPTIONS, "Generation timeout must be positive."
            )
        context = min(options.num_ctx, self.identity().context_length or options.num_ctx)
        budget = context - options.max_predict
        if len(system.encode()) + len(user.encode()) + _CONTEXT_RESERVE > budget:
            raise _context_error()
        payload: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "lexground_finding", "strict": True, "schema": schema},
            },
            "max_tokens": options.max_predict,
            "seed": options.seed,
            "temperature": options.temperature,
            "enable_thinking": False,
            "stream": False,
        }
        data = self._request_json(
            "POST", "/v1/chat/completions", payload=payload, timeout_seconds=timeout_seconds
        )
        return self._completion(data, budget, options.max_predict)

    def _completion(
        self,
        data: dict[str, Any],
        budget: int,
        max_predict: int,
    ) -> GenerationCompletion:
        choices = data.get("choices")
        if data.get("model") != self.model or not isinstance(choices, list) or len(choices) != 1:
            raise _invalid("oMLX returned a different model or an invalid completion count.")
        choice = choices[0]
        message = choice.get("message") if isinstance(choice, dict) else None
        if (
            not isinstance(message, dict)
            or message.get("role") != "assistant"
            or message.get("tool_calls")
            or message.get("function_call")
        ):
            raise _invalid("oMLX returned an invalid assistant message or a disallowed tool call.")
        if choice.get("finish_reason") != "stop":
            raise AnalysisError(ErrorCode.GENERATION_INCOMPLETE, "oMLX did not finish normally.")
        content, usage = message.get("content"), data.get("usage")
        if not isinstance(content, str) or not content.strip() or not isinstance(usage, dict):
            raise _invalid("oMLX returned no response text or usage counts.")
        prompt_count = _parse_count(usage.get("prompt_tokens"), "prompt tokens")
        output_count = _parse_count(usage.get("completion_tokens"), "completion tokens")
        if not prompt_count or not output_count:
            raise _invalid("oMLX returned incomplete usage metadata.")
        if prompt_count > budget or output_count > max_predict:
            raise _context_error()
        return GenerationCompletion(
            content=content,
            model=self.model,
            done=True,
            done_reason="stop",
            prompt_eval_count=prompt_count,
            eval_count=output_count,
        )


def _invalid(message: str) -> AnalysisError:
    return AnalysisError(ErrorCode.GENERATION_INVALID_RESPONSE, message)


def _context_error() -> AnalysisError:
    return AnalysisError(
        ErrorCode.GENERATION_CONTEXT_LIMIT, "oMLX input and output exceed the context budget."
    )
