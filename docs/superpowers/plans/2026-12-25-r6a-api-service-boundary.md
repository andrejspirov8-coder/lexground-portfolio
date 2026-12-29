# R6A FastAPI Service Boundary Implementation Plan

> **For agentic workers:** Use subagent-driven-development when independent task dispatch is available; otherwise execute the checklist sequentially in the current session. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add a local-only FastAPI service boundary with full CLI parity and managed background workflow execution over the existing LexGround services, verified offline.

**Architecture:** `src/lexground/api/` wraps the shared `LexGroundService` and `WorkflowService` (one per app lifespan) with middleware for Host/Origin/CSRF/CORS protection and content-free error envelopes. Small service extensions add byte ingestion, document listing and a workflow create/process split. Tests use `TestClient`, temporary data directories and existing fake providers.

**Tech Stack:** Python 3.13, FastAPI, Uvicorn, python-multipart, Pydantic v2, pytest, existing LexGround services.

## Global Constraints

- Python 3.13; `from __future__ import annotations`; strict mypy for `src`, `tests`, `tools`.
- No network or live model calls in offline tests; synthetic documents only.
- No remote model providers; loopback-only model endpoints; local OS access remains authority.
- API defaults to `127.0.0.1`; no wildcard CORS; mutations require `X-LexGround-CSRF: 1`.
- Errors are content-free JSON (`{"error":{"code","message"}}`); no tracebacks, paths or document text.
- Keep existing 367 offline tests passing and keep CLI behavior unchanged.
- Do not modify `opencode.jsonc`, `.opencode/**` or `.github/workflows/**`.

---

### Task 1: Service byte ingress and document listing

**Files:**
- Modify: `src/lexground/pdf.py`, `src/lexground/service.py`, `src/lexground/storage.py`, `src/lexground/retrieval_models.py` or `models.py`
- Test: `tests/test_api_service_extensions.py` (or extend `tests/test_service*.py`)

**Interfaces:**
- `validate_pdf_bytes(data: bytes, *, max_bytes: int) -> bytes` validates non-empty, size cap, `%PDF-` magic.
- `LexGroundService.ingest_bytes(data: bytes, *, original_filename: str) -> IngestedDocument` validates `.pdf` extension, runs the same sandbox/worker pipeline as `ingest_file`, sanitizes filename, persists via `SQLiteStore.save_document`.
- `LexGroundService.list_documents() -> list[DocumentSummary]` and `SQLiteStore.list_documents() -> list[DocumentSummary]`; summary has `doc_id`, `sha256`, `page_count`, `parser`, `metadata` (including original filename and file size), `ingested_at` (no page text).

- [x] Write failing tests for byte ingestion parity, invalid extension/magic/size/zero-byte, path traversal filename sanitization, and ordered summary listing with no `text`/`pages`.
- [x] Implement shared validation and service/store methods.
- [x] Run `uv run --offline pytest -q tests/test_api_service_extensions.py` and full offline suite.

### Task 2: Workflow create/process split

**Files:**
- Modify: `src/lexground/workflow.py`
- Test: `tests/test_workflow_service_split.py`

**Interfaces:**
- `WorkflowService.create_or_resume(doc_id, question, *, method=None, run_id=None) -> RunView` validates IDs/question/method, assigns run ID if absent, inserts idempotently under the workflow lock, returns persisted view without model call.
- `WorkflowService.process(run_id) -> RunView` acquires the existing workflow lock and executes/reaches review or terminal state.
- `WorkflowService.start(...)` remains blocking CLI behavior composed of create + process.

- [x] Write failing tests proving create makes no model call, is idempotent for identical requests, rejects conflicting `run_id`, process reaches `needs_review`, and `start` preserves existing behavior.
- [x] Implement split with existing lock/checkpoint semantics unchanged.
- [x] Run workflow tests.

### Task 3: Dependencies, API skeleton, security and error envelope

**Files:**
- Modify: `pyproject.toml`, `uv.lock`, `src/lexground/config.py`
- Create: `src/lexground/api/__init__.py`, `app.py`, `errors.py`, `models.py`, `security.py`, `routes.py`
- Test: `tests/test_api_security.py`, `tests/test_api_health.py`

- [x] Add runtime deps `fastapi`, `uvicorn`, `python-multipart`; verify lock and licenses.
- [x] Add `LEXGROUND_API_ALLOWED_ORIGINS` setting (comma-separated loopback origins, default localhost/127.0.0.1:3000).
- [x] Write failing tests: Host allowlist, Origin allowlist, CSRF header on mutations, CORS preflight behavior, disabled docs pages, `/api/v1/health`, `/api/v1/sandbox`, content-free 404/405/422/500 errors.
- [x] Implement middleware, handlers, `create_app` lifecycle and services on `app.state`.
- [x] Run API security/health tests.

### Task 4: Document, index, retrieve and analyze endpoints

**Files:**
- Modify: `src/lexground/api/routes.py`, `models.py`
- Test: `tests/test_api_documents.py`

**Interfaces:** Endpoints from design §4; `POST /documents` streams upload in chunks with size cap, accepts only `file` field, returns `201`.

- [x] Write failing tests for upload success/oversize/non-PDF/traversal filename, list/get, index and index-status (fake embedding provider), retrieve lexical/semantic, analyze with fake generation provider and structured failure results, not-found and validation errors.
- [x] Implement endpoints delegating to `LexGroundService`; map domain errors.
- [x] Run document API tests.

### Task 5: Workflow endpoints and background task manager

**Files:**
- Modify: `src/lexground/api/routes.py`, `app.py`, `tasks.py`
- Test: `tests/test_api_workflows.py`

- [x] Write failing tests for `POST /workflows` 202 queued response, background completion to `needs_review`, polling, review approve/reject, finalize approval gate, draft mismatch, idempotent retry, concurrent `409 workflow_busy`, terminal failed/abstained runs, task cleanup/shutdown persistence.
- [x] Implement `tasks.py` registry with single active analysis guard, cancellation on shutdown and resumable persisted state.
- [x] Run workflow API tests.

### Task 6: CLI `serve` command and launch/config wiring

**Files:**
- Modify: `src/lexground/cli.py`, `README.md` later docs
- Test: `tests/test_api_serve.py`

- [x] Write failing tests for `serve` parser defaults, non-loopback host rejection, port validation, and uvicorn runner invocation via monkeypatch (no real server).
- [x] Implement `lexground serve [--host 127.0.0.1] [--port 8000]`, loopback validation, call `uvicorn.run(create_app(), host=..., port=...)`.

### Task 7: Documentation and verification

**Files:**
- Create: `docs/adr/0015-fastapi-local-service-boundary.md`
- Modify: `docs/ACCEPTANCE.md`, `docs/PROJECT_STATE.md`, `docs/THREAT_MODEL.md`, `docs/ARCHITECTURE.md`, `docs/PRD.md`, `docs/RELEASE_NOTES.md`, `README.md`, `AGENTS.md`, `docs/IMPLEMENTATION_PLAN.md`

- [x] Record R6A status/evidence truthfully; mark unchecked items only as observed.
- [x] Run full quality gate: lock check, ruff check/format, mypy, offline pytest, secret scan, license check, package contents, clean install with Docker, actionlint, `git diff --check`.
- [x] Run independent read-only `reviewer` subagent on R6A delta (excluding unrelated config).
- [x] Address review findings; leave commit/push for user authorization.
