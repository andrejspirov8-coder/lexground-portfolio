"""Resumable single-document R4 workflow over the existing R3 analysis service."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Literal, TypedDict
from uuid import uuid4

import aiosqlite
from langgraph.checkpoint.serde.jsonplus import InvalidModuleError, JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from pydantic import ValidationError

from lexground.analyze.models import AnalysisError, validate_question
from lexground.config import Settings
from lexground.models import IngestError
from lexground.retrieval_models import (
    RetrievalError,
    validate_document_id,
    validate_retrieval_method,
)
from lexground.service import LexGroundService
from lexground.workflow_models import (
    Method,
    ReviewInput,
    RunView,
    WorkflowError,
    validate_run_id,
)
from lexground.workflow_store import WorkflowStore

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig
    from langgraph.graph.state import CompiledStateGraph

__all__ = ["ReviewInput", "WorkflowError", "WorkflowService"]

ANALYSIS_DEADLINE_SECONDS = 300.0


class _State(TypedDict, total=False):
    run_id: str
    ready_to_review: bool


def _config(run_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": run_id}, "callbacks": []}


class WorkflowService:
    """Start, inspect, review and finalize a locally stored analysis run."""

    def __init__(
        self,
        settings: Settings,
        *,
        analysis_service: LexGroundService | None = None,
    ) -> None:
        self.settings = settings
        self.analysis_service = analysis_service or LexGroundService(settings)
        self.store = WorkflowStore(settings.data_dir)

    async def create_or_resume(
        self,
        doc_id: str,
        question: str,
        *,
        method: str | None = None,
        run_id: str | None = None,
    ) -> RunView:
        """Validate and persist a queued run without calling any model.

        The workflow lock is acquired only for the durable insert. Repeating
        the same request with the same ``run_id`` returns the persisted run;
        a conflicting request or a busy external workflow fails closed.
        """
        try:
            doc_id = validate_document_id(doc_id)
            question = validate_question(question)
            validated_method: Method = (
                validate_retrieval_method(method)
                if method is not None
                else self.settings.analysis_retrieval_method
            )
        except (RetrievalError, AnalysisError) as exc:
            raise WorkflowError(exc.code.value, exc.message) from exc
        validated_run_id = validate_run_id(run_id) if run_id is not None else f"run_{uuid4().hex}"
        with self.store.lock():
            return self.store.start(validated_run_id, doc_id, question, validated_method)

    async def process(self, run_id: str) -> RunView:
        """Advance a persisted run to review or terminal state under the lock."""
        validated_run_id = validate_run_id(run_id)
        with self.store.lock():
            run = self.store.view(validated_run_id)
            if run.status in {"queued", "analyzing", "needs_review"}:
                async with self._graph() as graph:
                    await self._reach_review(graph, validated_run_id)
            return self.store.view(validated_run_id)

    async def start(
        self,
        doc_id: str,
        question: str,
        *,
        method: str | None = None,
        run_id: str | None = None,
    ) -> RunView:
        run = await self.create_or_resume(doc_id, question, method=method, run_id=run_id)
        if run.status not in {"queued", "analyzing", "needs_review"}:
            return run
        return await self.process(run.run_id)

    def status(self, run_id: str) -> RunView:
        return self.store.view(validate_run_id(run_id))

    async def review(self, run_id: str, decision: ReviewInput) -> RunView:
        run_id = validate_run_id(run_id)
        with self.store.lock():
            self.store.validate_review(self.store.view(run_id), decision)
            async with self._graph() as graph:
                snapshot = await self._reach_review(graph, run_id)
                if snapshot:
                    await graph.ainvoke(
                        Command(resume=decision.model_dump(mode="json")),
                        config=_config(run_id),
                        durability="sync",
                    )
                run = self.store.view(run_id)
                if run.review is None:
                    raise WorkflowError(
                        "review_unavailable", "The review pause could not be resumed."
                    )
                return run

    def finalize(self, run_id: str) -> RunView:
        with self.store.lock():
            return self.store.finalize(validate_run_id(run_id))

    async def _reach_review(
        self,
        graph: CompiledStateGraph[_State, None, _State, _State],
        run_id: str,
    ) -> bool:
        config = _config(run_id)
        snapshot = await graph.aget_state(config)
        if not snapshot.values:
            await graph.ainvoke({"run_id": run_id}, config=config, durability="sync")
        elif snapshot.next and not snapshot.interrupts:
            await graph.ainvoke(None, config=config, durability="sync")
        else:
            return bool(snapshot.interrupts)
        return bool((await graph.aget_state(config)).interrupts)

    @asynccontextmanager
    async def _graph(self) -> AsyncIterator[CompiledStateGraph[_State, None, _State, _State]]:
        # Disable hosted tracing even when the caller's environment enables it.
        with tracing_context(enabled=False, parent=False):
            try:
                async with aiosqlite.connect(self.store.checkpoint_path) as connection:
                    await connection.execute("PRAGMA synchronous=FULL")
                    await connection.execute("PRAGMA busy_timeout=5000")
                    serializer = JsonPlusSerializer(
                        pickle_fallback=False,
                        allowed_json_modules=None,
                        allowed_msgpack_modules=None,
                    )
                    saver = AsyncSqliteSaver(connection, serde=serializer)
                    builder = StateGraph(_State)
                    builder.add_node("analyze", self._analyze)
                    builder.add_node("review", self._review)
                    builder.add_edge(START, "analyze")
                    builder.add_conditional_edges(
                        "analyze",
                        _route,
                        {"review": "review", "terminal": END},
                    )
                    builder.add_edge("review", END)
                    yield builder.compile(checkpointer=saver)
            except (
                OSError,
                sqlite3.Error,
                ValueError,
                TypeError,
                NotImplementedError,
                InvalidModuleError,
            ) as exc:
                raise WorkflowError(
                    "workflow_checkpoint",
                    "Workflow checkpoint operation failed.",
                ) from exc

    async def _analyze(self, state: _State) -> _State:
        run_id = state["run_id"]
        args = self.store.begin_analysis(run_id)
        if args is None:
            return {"ready_to_review": self.store.view(run_id).draft_sha256 is not None}
        doc_id, question, method = args
        try:
            async with asyncio.timeout(ANALYSIS_DEADLINE_SECONDS):
                analysis = await asyncio.to_thread(
                    self.analysis_service.analyze,
                    doc_id,
                    question,
                    method=method,
                )
        except TimeoutError:
            run = self.store.seal(run_id, None, "analysis_deadline")
        except (AnalysisError, IngestError) as exc:
            run = self.store.seal(run_id, None, exc.code.value)
        else:
            run = self.store.seal(run_id, analysis, None)
        return {"ready_to_review": run.status == "needs_review"}

    def _review(self, state: _State) -> _State:
        run = self.store.view(state["run_id"])
        value = interrupt({"run_id": run.run_id, "draft_sha256": run.draft_sha256})
        try:
            decision = ReviewInput.model_validate(value)
        except ValidationError as exc:
            raise WorkflowError(
                "invalid_review", "The supplied review decision is invalid."
            ) from exc
        self.store.review(run.run_id, decision)
        return {}


def _route(state: _State) -> Literal["review", "terminal"]:
    return "review" if state["ready_to_review"] else "terminal"
