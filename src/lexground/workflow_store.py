"""SQLite authority for sealed analysis snapshots, review decisions and finalization."""

from __future__ import annotations

import contextlib
import fcntl
import os
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from pydantic import ValidationError

from lexground.analyze.models import AnalysisResult, AnalysisStatus, sha256_json
from lexground.retrieval_models import sha256_text
from lexground.workflow_models import (
    Method,
    ReviewInput,
    ReviewRecord,
    RunStatus,
    RunView,
    WorkflowError,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    question_sha256 TEXT NOT NULL,
    question TEXT,
    method TEXT NOT NULL CHECK (method IN ('semantic', 'lexical')),
    created_at TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN ('queued','analyzing','needs_review','abstained','failed')),
    analysis_json TEXT,
    draft_sha256 TEXT,
    error_code TEXT,
    finalized_at TEXT
);
CREATE TABLE IF NOT EXISTS review_decisions (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    reviewer TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approve', 'reject')),
    draft_sha256 TEXT NOT NULL,
    decided_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS review_no_replace BEFORE INSERT ON review_decisions
WHEN EXISTS (SELECT 1 FROM review_decisions WHERE run_id=NEW.run_id)
BEGIN SELECT RAISE(ABORT, 'Review decisions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS review_no_update BEFORE UPDATE ON review_decisions
BEGIN SELECT RAISE(ABORT, 'Review decisions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS review_no_delete BEFORE DELETE ON review_decisions
BEGIN SELECT RAISE(ABORT, 'Review decisions are append-only'); END;
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _report_digest(run_id: str, analysis: AnalysisResult) -> str:
    return sha256_json(
        {
            "schema_version": "lexground.report.v1",
            "run_id": run_id,
            "analysis": analysis.model_dump(mode="json"),
        }
    )


class WorkflowStore:
    """Keep local workflow files separate from the document database."""

    def __init__(self, data_dir: Path) -> None:
        self.root = data_dir / "workflow"
        self.path = self.root / "runs.sqlite3"
        self.checkpoint_path = self.root / "checkpoints.sqlite3"

    def prepare(self) -> None:
        try:
            if self.root.is_symlink():
                raise OSError("workflow directory is a link")
            self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
            self.root.chmod(0o700)
            for db in (self.path, self.checkpoint_path):
                for filename in (db.name, db.name + "-wal", db.name + "-shm", db.name + "-journal"):
                    path = self.root / filename
                    if path.is_symlink():
                        raise OSError("workflow file is a link")
                fd = os.open(db, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
                try:
                    os.fchmod(fd, 0o600)
                finally:
                    os.close(fd)
        except OSError as exc:
            raise WorkflowError(
                "workflow_storage", "Workflow storage could not be opened safely."
            ) from exc

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        self.prepare()
        try:
            with os.fdopen(
                os.open(
                    self.root / "run.lock",
                    os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
                    0o600,
                ),
                "a",
            ) as lockfile:
                try:
                    fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as exc:
                    raise WorkflowError(
                        "workflow_busy", "Another workflow command is running."
                    ) from exc
                yield
        except OSError as exc:
            raise WorkflowError("workflow_storage", "Workflow lock could not be opened.") from exc

    @contextlib.contextmanager
    def connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        self.prepare()
        try:
            with contextlib.closing(sqlite3.connect(self.path, isolation_level=None)) as connection:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("PRAGMA synchronous=FULL")
                connection.executescript(_SCHEMA)
                if write:
                    connection.execute("BEGIN IMMEDIATE")
                yield connection
                if write:
                    connection.commit()
        except sqlite3.Error as exc:
            raise WorkflowError("workflow_storage", "Workflow database operation failed.") from exc

    def _row(self, connection: sqlite3.Connection, run_id: str) -> sqlite3.Row:
        row = connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise WorkflowError("run_not_found", "Workflow run was not found.")
        return cast(sqlite3.Row, row)

    def _view(self, connection: sqlite3.Connection, run_id: str) -> RunView:
        row = self._row(connection, run_id)
        review_row = connection.execute(
            "SELECT * FROM review_decisions WHERE run_id=?", (run_id,)
        ).fetchone()
        try:
            analysis = (
                AnalysisResult.model_validate_json(row["analysis_json"])
                if row["analysis_json"] is not None
                else None
            )
            review = ReviewRecord.model_validate(dict(review_row)) if review_row else None
        except ValidationError as exc:
            raise self._corrupt() from exc

        digest = row["draft_sha256"]
        if analysis is not None and (
            analysis.doc_id != row["doc_id"] or analysis.question_sha256 != row["question_sha256"]
        ):
            raise self._corrupt()
        if row["status"] == "needs_review" and (
            analysis is None
            or analysis.status is not AnalysisStatus.ANSWERED
            or digest != _report_digest(run_id, analysis)
        ):
            raise self._corrupt()
        if (row["status"] != "needs_review" and digest is not None) or (
            review is not None and (digest is None or review.draft_sha256 != digest)
        ):
            raise self._corrupt()

        status = cast(RunStatus, row["status"])
        if review is not None:
            status = "approved" if review.decision == "approve" else "rejected"
        if row["finalized_at"] is not None:
            if status != "approved":
                raise self._corrupt()
            status = "finalized"
        try:
            return RunView(
                run_id=run_id,
                doc_id=row["doc_id"],
                question_sha256=row["question_sha256"],
                method=row["method"],
                status=status,
                created_at=row["created_at"],
                analysis=analysis,
                draft_sha256=digest,
                review=review,
                finalized_at=row["finalized_at"],
                error_code=row["error_code"],
            )
        except ValidationError as exc:
            raise self._corrupt() from exc

    @staticmethod
    def _corrupt() -> WorkflowError:
        return WorkflowError(
            "draft_integrity", "Run data or draft fingerprint failed verification."
        )

    def view(self, run_id: str) -> RunView:
        if not self.path.exists() and not self.path.is_symlink():
            raise WorkflowError("run_not_found", "Workflow run was not found.")
        with self.connect() as connection:
            # One snapshot covers both the run and its decision.
            connection.execute("BEGIN")
            return self._view(connection, run_id)

    def start(self, run_id: str, doc_id: str, question: str, method: Method) -> RunView:
        with self.connect(write=True) as connection:
            connection.execute(
                """INSERT INTO runs
                   (run_id, doc_id, question_sha256, question, method, created_at, status)
                   VALUES (?, ?, ?, ?, ?, ?, 'queued') ON CONFLICT(run_id) DO NOTHING""",
                (run_id, doc_id, sha256_text(question), question, method, _now()),
            )
            run = self._view(connection, run_id)
            if (run.doc_id, run.question_sha256, run.method) != (
                doc_id,
                sha256_text(question),
                method,
            ):
                raise WorkflowError("run_conflict", "This run ID already has a different request.")
            return run

    def begin_analysis(self, run_id: str) -> tuple[str, str, Method] | None:
        with self.connect(write=True) as connection:
            row = self._row(connection, run_id)
            if row["status"] == "analyzing":
                # A prior process may have called the model before it stopped.
                connection.execute(
                    "UPDATE runs SET status='failed', question=NULL, error_code=? WHERE run_id=?",
                    ("analysis_interrupted", run_id),
                )
                return None
            if row["status"] != "queued":
                return None
            connection.execute("UPDATE runs SET status='analyzing' WHERE run_id=?", (run_id,))
            return row["doc_id"], row["question"], row["method"]

    def seal(
        self,
        run_id: str,
        analysis: AnalysisResult | None,
        error_code: str | None,
    ) -> RunView:
        with self.connect(write=True) as connection:
            run = self._view(connection, run_id)
            if run.status != "analyzing":
                return run
            status, digest = "failed", None
            if analysis is not None:
                if analysis.doc_id != run.doc_id or analysis.question_sha256 != run.question_sha256:
                    raise self._corrupt()
                if analysis.status is AnalysisStatus.ANSWERED:
                    status, digest = "needs_review", _report_digest(run_id, analysis)
                elif analysis.status is AnalysisStatus.ABSTAINED:
                    status = "abstained"
                else:
                    error_code = analysis.error_code or analysis.status.value
            connection.execute(
                """UPDATE runs SET status=?, question=NULL, analysis_json=?, draft_sha256=?,
                   error_code=? WHERE run_id=?""",
                (
                    status,
                    analysis.model_dump_json() if analysis else None,
                    digest,
                    error_code,
                    run_id,
                ),
            )
            return self._view(connection, run_id)

    def review(self, run_id: str, decision: ReviewInput) -> RunView:
        with self.connect(write=True) as connection:
            run = self._view(connection, run_id)
            self.validate_review(run, decision)
            if run.review is None:
                connection.execute(
                    """INSERT INTO review_decisions
                       (run_id, reviewer, decision, draft_sha256, decided_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (run_id, decision.reviewer, decision.decision, decision.draft_sha256, _now()),
                )
            return self._view(connection, run_id)

    @staticmethod
    def validate_review(run: RunView, decision: ReviewInput) -> None:
        if run.draft_sha256 is None:
            raise WorkflowError("not_reviewable", "This run has no reviewable draft.")
        if decision.draft_sha256 != run.draft_sha256:
            raise WorkflowError(
                "draft_mismatch", "The reviewer must supply the current draft fingerprint."
            )
        if run.review is not None:
            if decision.model_dump() != run.review.model_dump(exclude={"run_id", "decided_at"}):
                raise WorkflowError(
                    "review_conflict", "A different review decision was already recorded."
                )
        elif run.status != "needs_review":
            raise WorkflowError("not_reviewable", "This run is not waiting for review.")

    def finalize(self, run_id: str) -> RunView:
        with self.connect(write=True) as connection:
            run = self._view(connection, run_id)
            if run.status == "finalized":
                return run
            if run.status != "approved":
                raise WorkflowError("approval_required", "Only an approved draft can be finalized.")
            connection.execute("UPDATE runs SET finalized_at=? WHERE run_id=?", (_now(), run_id))
            return self._view(connection, run_id)
