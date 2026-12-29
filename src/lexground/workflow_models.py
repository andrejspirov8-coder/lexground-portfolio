"""Contracts for the local R4 report and review workflow."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from lexground.analyze.models import AnalysisResult

RUN_ID_PATTERN = r"^run_[0-9a-f]{32}$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
DOC_ID_PATTERN = r"^doc_[0-9a-f]{64}$"
RunStatus = Literal[
    "queued",
    "analyzing",
    "needs_review",
    "abstained",
    "failed",
    "approved",
    "rejected",
    "finalized",
]
Method = Literal["lexical", "semantic"]


class WorkflowError(Exception):
    """Content-free error exposed through the CLI JSON contract."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def validate_run_id(run_id: str) -> str:
    if re.fullmatch(RUN_ID_PATTERN, run_id) is None:
        raise WorkflowError("invalid_run_id", "Expected run_ followed by 32 lowercase hex digits.")
    return run_id


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reviewer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    decision: Literal["approve", "reject"]
    draft_sha256: Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]

    @field_validator("reviewer")
    @classmethod
    def _no_controls(cls, reviewer: str) -> str:
        if not reviewer.isprintable():
            raise ValueError("reviewer contains control characters")
        return reviewer


class ReviewRecord(ReviewInput):
    run_id: Annotated[str, StringConstraints(pattern=RUN_ID_PATTERN)]
    decided_at: datetime


class RunView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["lexground.workflow.v1"] = "lexground.workflow.v1"
    run_id: Annotated[str, StringConstraints(pattern=RUN_ID_PATTERN)]
    doc_id: Annotated[str, StringConstraints(pattern=DOC_ID_PATTERN)]
    question_sha256: Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]
    method: Method
    status: RunStatus
    created_at: datetime
    analysis: AnalysisResult | None = None
    draft_sha256: Annotated[str, StringConstraints(pattern=SHA256_PATTERN)] | None = None
    review: ReviewRecord | None = None
    finalized_at: datetime | None = None
    error_code: str | None = None
