"""Managed background workflow task registry for R6A."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable

from lexground.workflow_models import RunView

WorkflowTaskFactory = Callable[[], Awaitable[RunView]]
logger = logging.getLogger(__name__)


class WorkflowTaskManager:
    """Keep at most one active workflow analysis task per app process."""

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._run_id: str | None = None

    @property
    def active_run_id(self) -> str | None:
        task = self._task
        if task is None or task.done():
            return None
        return self._run_id

    def start(self, run_id: str, factory: WorkflowTaskFactory) -> None:
        if self.active_run_id is not None:
            raise RuntimeError("A workflow task is already active.")
        task = asyncio.create_task(self._run(run_id, factory))
        self._task = task
        self._run_id = run_id
        task.add_done_callback(self._on_done)

    async def wait_for(self, run_id: str, *, timeout: float = 5.0) -> None:
        """Wait briefly for the active task for one run to release resources.

        A run can become visible as ``needs_review`` a few milliseconds before
        its background graph task closes the checkpoint and releases the
        workflow lock. Review and finalize call this to avoid a spurious
        ``workflow_busy`` on that narrow boundary.
        """
        task = self._task
        if task is None or self._run_id != run_id or task.done():
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
        except TimeoutError:
            return
        except Exception:
            return

    async def _run(self, run_id: str, factory: WorkflowTaskFactory) -> None:
        try:
            await factory()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Domain failures are already persisted in the run record. Log only
            # the run ID and exception type (never message/body) so an escaped
            # unexpected failure remains diagnosable without leaking content.
            logger.warning(
                "workflow background task failed: run_id=%s error_type=%s",
                run_id,
                type(exc).__name__,
            )
            return

    def _on_done(self, task: asyncio.Task[None]) -> None:
        if self._task is task:
            self._task = None
            self._run_id = None

    async def shutdown(self) -> None:
        task = self._task
        self._task = None
        self._run_id = None
        if task is None:
            return
        if not task.done():
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


__all__ = ["WorkflowTaskFactory", "WorkflowTaskManager"]
