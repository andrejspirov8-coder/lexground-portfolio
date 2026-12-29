"""Generation-model protocol, hardened local Ollama adapter and offline fake.

The adapter is direct ``httpx`` with loopback-only origins, disabled environment
proxies, no redirects, no transport retries, explicit connect/request timeouts
and no tool binding. Structured output uses Ollama's native JSON-schema
``format`` field; responses are validated strictly by Pydantic. No prompt,
document text or response content is logged or included in error messages.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, Self

import httpx
from pydantic import ValidationError

from lexground.analyze.models import (
    AnalysisError,
    FindingDraft,
    GenerationModelIdentity,
    GenerationOptions,
)
from lexground.config import validate_generation_model_name, validate_loopback_host
from lexground.models import ErrorCode

_SHA256_CHARS = frozenset("0123456789abcdef")
_CHAT_PATHS = ("/api/chat", "/v1/chat/completions")


class DraftValidationError(ValueError):
    """Strict JSON/schema failure with no response content in the message."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class GenerationCompletion:
    """Raw model completion with provider timing/count metadata."""

    content: str
    model: str
    done: bool
    done_reason: str | None = None
    eval_count: int | None = None
    prompt_eval_count: int | None = None


class FindingModel(Protocol):
    """Minimal generation-model interface used by analysis and evaluation."""

    @property
    def model(self) -> str: ...

    def identity(self) -> GenerationModelIdentity: ...

    def generate(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, object],
        options: GenerationOptions,
        timeout_seconds: float,
    ) -> GenerationCompletion: ...

    def close(self) -> None: ...


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DraftValidationError("json_invalid", "Model response contained duplicate keys.")
        result[key] = value
    return result


def _reject_constant(_value: str) -> object:
    raise DraftValidationError("json_invalid", "Model response contained a non-finite constant.")


def parse_finding_draft(content: str) -> FindingDraft:
    """Parse and strictly schema-validate a model response; never echo content."""
    if not isinstance(content, str) or not content.strip():
        raise DraftValidationError("json_invalid", "Model response was empty or not text.")
    if len(content) > 262_144:
        raise DraftValidationError("json_invalid", "Model response exceeded the size bound.")
    try:
        payload = json.loads(
            content,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
        # Reject unpaired Unicode surrogates before they can reach serialization.
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except DraftValidationError:
        raise
    except (ValueError, RecursionError) as exc:
        raise DraftValidationError("json_invalid", "Model response was not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise DraftValidationError("schema_invalid", "Model response must be a JSON object.")
    try:
        return FindingDraft.model_validate(payload)
    except ValidationError as exc:
        raise DraftValidationError(
            "schema_invalid",
            "Model response did not match the required structured-output schema.",
        ) from exc


def _parse_count(value: object, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise AnalysisError(
            ErrorCode.GENERATION_INVALID_RESPONSE,
            f"Generation provider returned an invalid {field_name} count.",
        )
    return value


def _extract_context_length(show: dict[str, Any]) -> int | None:
    candidates: set[int] = set()
    model_info = show.get("model_info")
    if isinstance(model_info, dict):
        for key, value in model_info.items():
            if (
                isinstance(key, str)
                and key.endswith(".context_length")
                and isinstance(value, int)
                and not isinstance(value, bool)
                and value > 0
            ):
                candidates.add(value)
    details = show.get("details")
    if isinstance(details, dict):
        value = details.get("context_length")
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            candidates.add(value)
    if not candidates:
        return None
    # Ollama may expose per-component context lengths; record the largest
    # observed model context bound conservatively.
    return max(candidates)


def _require_local_model(data: dict[str, Any]) -> None:
    capabilities = data.get("capabilities")
    remote_capability = isinstance(capabilities, list) and "cloud" in capabilities
    if data.get("remote_host") or data.get("remote_model") or remote_capability:
        raise AnalysisError(
            ErrorCode.GENERATION_MODEL_NOT_SUPPORTED,
            "Remote generation models are not permitted.",
        )


class LocalGenerationClient:
    """Shared bounded JSON transport for local generation providers."""

    def __init__(
        self,
        *,
        host: str,
        model: str,
        timeout_seconds: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._host = validate_loopback_host(host)
        self._model = validate_generation_model_name(model)
        if timeout_seconds <= 0:
            raise ValueError("generation timeout must be positive")
        self._default_timeout = timeout_seconds
        self._identity: GenerationModelIdentity | None = None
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

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._client.close()

    def _require_client(self) -> httpx.Client:
        if self._closed:
            raise AnalysisError(
                ErrorCode.GENERATION_UNAVAILABLE,
                "Generation provider is closed.",
            )
        return self._client

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, object] | None = None,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        client = self._require_client()
        seconds = self._default_timeout if timeout_seconds is None else timeout_seconds
        timeout = httpx.Timeout(seconds, connect=min(seconds, 5.0))
        try:
            with client.stream(method, path, json=payload, timeout=timeout) as response:
                status = response.status_code
                body = bytearray()
                if not 300 <= status < 400:
                    byte_limit = 512 * 1024 if path in _CHAT_PATHS else 4 * 1024 * 1024
                    for part in response.iter_bytes(chunk_size=65536):
                        body.extend(part)
                        if len(body) > byte_limit:
                            raise AnalysisError(
                                ErrorCode.GENERATION_INVALID_RESPONSE,
                                "Generation provider response exceeded the size bound.",
                            )
        except httpx.TimeoutException as exc:
            raise AnalysisError(
                ErrorCode.GENERATION_TIMEOUT,
                "Generation provider request timed out.",
            ) from exc
        except httpx.ConnectError as exc:
            raise AnalysisError(
                ErrorCode.GENERATION_UNAVAILABLE,
                "Generation provider is unavailable on the loopback endpoint.",
            ) from exc
        except httpx.HTTPError as exc:
            raise AnalysisError(
                ErrorCode.GENERATION_PROVIDER_ERROR,
                "Generation provider request failed.",
            ) from exc
        if 300 <= status < 400:
            raise AnalysisError(
                ErrorCode.GENERATION_REDIRECT_BLOCKED,
                "Generation provider returned a redirect; redirects are not followed.",
            )
        if status >= 400:
            if status in {404, 400, 422}:
                error_body = body.decode("utf-8", errors="replace").lower()
                if path in _CHAT_PATHS and any(
                    marker in error_body
                    for marker in (
                        "context length",
                        "context window",
                        "maximum context",
                        "too long",
                        "truncate",
                    )
                ):
                    raise AnalysisError(
                        ErrorCode.GENERATION_CONTEXT_LIMIT,
                        "Generation input exceeds the model context limit.",
                    )
            raise AnalysisError(
                ErrorCode.GENERATION_PROVIDER_ERROR,
                f"Generation provider returned HTTP {status}.",
            )
        try:
            data = json.loads(body)
        except (ValueError, RecursionError) as exc:
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned invalid JSON.",
            ) from exc
        if not isinstance(data, dict):
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned an unexpected JSON shape.",
            )
        return data


class OllamaFindingModel(LocalGenerationClient):
    """Loopback-only Ollama structured-output adapter."""

    def identity(self) -> GenerationModelIdentity:
        """Read installed model tag/digest, capability, context length and server version."""
        self._require_client()
        if self._identity is not None:
            return self._identity
        version_data = self._request_json("GET", "/api/version")
        version = version_data.get("version")
        if not isinstance(version, str) or not version.strip():
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned no server version.",
            )
        tags = self._request_json("GET", "/api/tags")
        models = tags.get("models")
        if not isinstance(models, list):
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider model list is malformed.",
            )
        digest: str | None = None
        for entry in models:
            if not isinstance(entry, dict):
                continue
            if entry.get("name") == self._model:
                _require_local_model(entry)
                candidate = entry.get("digest")
                if isinstance(candidate, str):
                    digest = candidate
                break
        if digest is None:
            raise AnalysisError(
                ErrorCode.GENERATION_MODEL_NOT_INSTALLED,
                "Configured generation model is not installed locally.",
            )
        if len(digest) != 64 or any(ch not in _SHA256_CHARS for ch in digest):
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned an invalid model digest.",
            )
        show = self._request_json("POST", "/api/show", payload={"model": self._model})
        _require_local_model(show)
        capabilities_raw = show.get("capabilities")
        if not isinstance(capabilities_raw, list) or not all(
            isinstance(item, str) for item in capabilities_raw
        ):
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned malformed model capabilities.",
            )
        capabilities = list(capabilities_raw)
        if "completion" not in capabilities:
            raise AnalysisError(
                ErrorCode.GENERATION_MODEL_NOT_SUPPORTED,
                "Configured local model does not declare completion capability.",
            )
        identity = GenerationModelIdentity(
            model=self._model,
            model_digest=digest,
            context_length=_extract_context_length(show),
            capabilities=capabilities,
            server_version=version,
        )
        self._identity = identity
        return identity

    def generate(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, object],
        options: GenerationOptions,
        timeout_seconds: float,
    ) -> GenerationCompletion:
        """Request one strict structured completion with no tools bound."""
        if timeout_seconds <= 0:
            raise AnalysisError(
                ErrorCode.INVALID_ANALYSIS_OPTIONS,
                "Generation timeout must be positive.",
            )
        payload: dict[str, object] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "think": False,
            "truncate": False,
            "shift": False,
            "format": schema,
            "options": {
                "temperature": options.temperature,
                "seed": options.seed,
                "num_predict": options.max_predict,
                "num_ctx": options.num_ctx,
            },
        }
        data = self._request_json(
            "POST",
            "/api/chat",
            payload=payload,
            timeout_seconds=timeout_seconds,
        )
        response_model = data.get("model")
        if response_model != self._model:
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned a different model identity.",
            )
        message = data.get("message")
        if not isinstance(message, dict):
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned a malformed message.",
            )
        if message.get("tool_calls"):
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned disallowed tool calls.",
            )
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned empty or malformed content.",
            )
        done = data.get("done")
        if not isinstance(done, bool):
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned a malformed completion flag.",
            )
        done_reason = data.get("done_reason")
        if done_reason is not None and not isinstance(done_reason, str):
            raise AnalysisError(
                ErrorCode.GENERATION_INVALID_RESPONSE,
                "Generation provider returned a malformed done reason.",
            )
        eval_count = _parse_count(data.get("eval_count"), "eval")
        prompt_eval_count = _parse_count(data.get("prompt_eval_count"), "prompt eval")
        if not done:
            raise AnalysisError(
                ErrorCode.GENERATION_INCOMPLETE,
                "Generation provider returned an incomplete response.",
            )
        return GenerationCompletion(
            content=content,
            model=response_model,
            done=done,
            done_reason=done_reason,
            eval_count=eval_count,
            prompt_eval_count=prompt_eval_count,
        )


@dataclass
class FakeFindingModel:
    """Scripted offline generation provider for deterministic tests/evaluation.

    Responses are consumed in order; each entry may be raw content, a
    ``GenerationCompletion``, or an exception instance to raise. Every call is
    recorded so tests can assert options, timeouts and prompt payloads. This is
    not evidence of live model performance.
    """

    model: str = "fake-gen"
    digest: str = "b" * 64
    server_version: str = "fake-0.0"
    context_length: int | None = 8192
    capabilities: list[str] = field(default_factory=lambda: ["completion"])
    responses: list[str | GenerationCompletion | Exception] = field(default_factory=list)
    calls: list[dict[str, object]] = field(default_factory=list)
    identity_calls: int = 0
    closed: bool = False
    identity_error: Exception | None = None

    @property
    def model_name(self) -> str:
        return self.model

    def identity(self) -> GenerationModelIdentity:
        self.identity_calls += 1
        if self.closed:
            raise AnalysisError(
                ErrorCode.GENERATION_UNAVAILABLE,
                "Fake generation provider is closed.",
            )
        if self.identity_error is not None:
            raise self.identity_error
        return GenerationModelIdentity(
            model=self.model,
            model_digest=self.digest,
            context_length=self.context_length,
            capabilities=list(self.capabilities),
            server_version=self.server_version,
        )

    def generate(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, object],
        options: GenerationOptions,
        timeout_seconds: float,
    ) -> GenerationCompletion:
        if self.closed:
            raise AnalysisError(
                ErrorCode.GENERATION_UNAVAILABLE,
                "Fake generation provider is closed.",
            )
        self.calls.append(
            {
                "system": system,
                "user": user,
                "schema": schema,
                "options": options.model_dump(mode="json"),
                "timeout_seconds": timeout_seconds,
            }
        )
        if not self.responses:
            raise AnalysisError(
                ErrorCode.GENERATION_PROVIDER_ERROR,
                "Fake generation provider ran out of scripted responses.",
            )
        entry = self.responses.pop(0)
        if isinstance(entry, Exception):
            raise entry
        if isinstance(entry, GenerationCompletion):
            return entry
        return GenerationCompletion(
            content=entry,
            model=self.model,
            done=True,
            done_reason="stop",
            eval_count=32,
            prompt_eval_count=100,
        )

    def close(self) -> None:
        self.closed = True


def response_sequence_validate(entries: Sequence[object]) -> None:
    """Small helper used by tests: validate scripted response types."""
    for entry in entries:
        if not isinstance(entry, (str, GenerationCompletion, Exception)):
            raise TypeError("fake generation responses must be text, completions or exceptions")


__all__ = [
    "DraftValidationError",
    "FakeFindingModel",
    "FindingModel",
    "GenerationCompletion",
    "OllamaFindingModel",
    "parse_finding_draft",
]
