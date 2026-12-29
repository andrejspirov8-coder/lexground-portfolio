"""Request and response models for the local R6A HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Content-free health payload."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["ok"] = "ok"
    version: str = Field(min_length=1)


class IndexRequest(BaseModel):
    """Optional index rebuild control."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    rebuild: bool = False


class RetrieveRequest(BaseModel):
    """Retrieval parameters; values are validated by the retrieval domain."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    query: str
    top_k: int = 5
    method: str = "semantic"


class AnalyzeRequest(BaseModel):
    """CLI-equivalent analyze options; values are validated by the analysis domain."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    question: str
    top_k: int | None = None
    method: str | None = None
    max_context_chars: int | None = None
    max_prompt_chars: int | None = None
    temperature: float | None = None
    seed: int | None = None
    max_predict: int | None = None
    num_ctx: int | None = None
    max_retries: int | None = None
    timeout_seconds: float | None = None


class WorkflowCreateRequest(BaseModel):
    """Workflow creation request; IDs and question are validated by the domain."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    doc_id: str
    question: str
    method: str | None = None
    run_id: str | None = None


class ReviewRequest(BaseModel):
    """Review payload shape; values are validated into ``ReviewInput``."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    reviewer: str
    decision: str
    draft_sha256: str
