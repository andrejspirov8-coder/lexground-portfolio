# R6A — FastAPI service boundary design

**Date:** 2026-12-25
**Status:** Approved for implementation (user: "proceed" on 2026-12-25); not yet accepted.
**Scope:** R6A only. R6B (Next.js/TypeScript/Tailwind UI) is a separate follow-up accepted on this contract.

## 1. Goal

Expose the existing local-first LexGround capabilities over an HTTP API with
full CLI parity while keeping all deterministic logic in the existing service
boundary and preserving the R0–R5 security posture.

## 2. Decisions

| Topic | Decision |
|---|---|
| Delivery split | R6A API first, accepted independently; R6B UI second. |
| API surface | Full CLI parity: health/sandbox readiness, upload, list/get documents, index/status, retrieve, analyze, workflow run/status/review/finalize. |
| Trust boundary | Loopback bind only; Host allowlist; lock CORS allowlist; Origin/CSRF header enforcement on mutations; no login (local OS access is authority, single-user scope). |
| Workflow execution | `POST /workflows` returns `202` queued `RunView`; analysis runs as a managed background task; `GET` polling; review/finalize synchronous. |
| Process model | One shared `LexGroundService` and one `WorkflowService` on `app.state`; single-process embedded Qdrant ownership preserved. |
| Docs UI | Swagger/Redoc interactive pages disabled; OpenAPI schema available for tooling/tests. |
| Dependencies | Add `fastapi`, `uvicorn`, `python-multipart` to runtime deps (locked, license-checked). |

## 3. Architecture

New package `src/lexground/api/`:

- `app.py` — `create_app(settings: Settings | None = None, ...) -> FastAPI`.
  Lifespan constructs shared services (or accepts injected test doubles) and
  tracks background workflow tasks. ASGI factory `lexground.api:create_app`.
- `routes.py` — thin `/api/v1` handlers delegating to existing services.
- `models.py` — request models and `DocumentSummary`; responses reuse existing
  Pydantic domain models.
- `errors.py` — exception handlers mapping domain errors to a single
  content-free envelope: `{"error":{"code":"...","message":"..."}}`.
- `security.py` — Host, Origin/CSRF and CORS middleware.
- `tasks.py` — background workflow task registry and shutdown handling.

Small service extensions:

- `LexGroundService.ingest_bytes(data: bytes, original_filename: str)` plus a
  shared byte-validation helper in `pdf.py`; uploads never use a
  client-controlled filesystem path.
- `LexGroundService.list_documents()` and `SQLiteStore.list_documents()`
  returning content-free `DocumentSummary` records.
- `WorkflowService.create_or_resume(...)` (validates and inserts/returns a
  queued run) and `process(run_id)` (executes the graph under the existing
  workflow lock); CLI `start()` remains blocking and composes both.

## 4. HTTP contract (`/api/v1`)

| Method & path | Behaviour |
|---|---|
| `GET /health` | `status`, `version`; configuration validated at startup |
| `GET /sandbox` | Existing `check_sandbox()` result, no paths |
| `POST /documents` | Multipart PDF upload, bounded streaming read, `201 IngestedDocument` |
| `GET /documents` | List of `DocumentSummary` (no page text) |
| `GET /documents/{doc_id}` | `IngestedDocument` |
| `POST /documents/{doc_id}/index` | Optional `{rebuild: bool}` → `IndexStatus` |
| `GET /documents/{doc_id}/index-status` | `IndexStatus` |
| `POST /documents/{doc_id}/retrieve` | `{query, top_k?, method?}` → `RetrievalResponse` |
| `POST /documents/{doc_id}/analyze` | CLI-equivalent options → `AnalysisResult` (HTTP 200 even when result status is `generation_failed`/`verification_failed`; client inspects status) |
| `POST /workflows` | `{doc_id, question, method?, run_id?}` → `202` queued `RunView`; background analysis |
| `GET /workflows/{run_id}` | `RunView` — poll until `needs_review`/terminal |
| `POST /workflows/{run_id}/review` | `{reviewer, decision, draft_sha256}` → synchronous `RunView` |
| `POST /workflows/{run_id}/finalize` | Synchronous `RunView`; approval-gated |

## 5. Background workflow semantics

- Creation of the queued run is synchronous so `GET` immediately finds it.
- One active analysis task at a time; a concurrent new run returns
  `409 workflow_busy`. Idempotent retry with the same `run_id` returns/resumes
  the existing run instead of duplicating work.
- Review and finalize stay synchronous and hash-bound exactly as R4.
- On shutdown, tasks are cancelled; persisted run state remains; a retry with
  the same `run_id` resumes or reports the R4 `analysis_interrupted` failure
  semantics.
- No model call starts automatically on application startup.

## 6. Security controls

- Default bind `127.0.0.1`; `lexground serve` rejects non-loopback hosts.
- Host header allowlist (`127.0.0.1`, `localhost`, `[::1]` with optional port)
  on every request to block DNS rebinding.
- CORS allowlist via `LEXGROUND_API_ALLOWED_ORIGINS` (validated loopback http(s)
  origins; default `http://127.0.0.1:3000,http://localhost:3000`); no wildcard.
- State-changing requests require a custom header
  (`X-LexGround-CSRF: 1`); if `Origin` is present it must be allowlisted;
  cross-site `Sec-Fetch-Site` rejected.
- Upload cap enforced while streaming at `max_pdf_bytes`; non-upload JSON body
  size capped; filename sanitized and used as metadata only.
- No request/response body logging; no tracebacks, paths or document content in
  errors; no cookies or credentials.

## 7. Error mapping

| HTTP status | Domain cases |
|---|---|
| 400 | invalid document/run ID, query, question, analysis options, method, top_k, malformed review payload |
| 404 | document not found, run not found |
| 409 | index not ready/config mismatch/incomplete/locked, workflow busy/conflict, draft mismatch, not reviewable, approval required |
| 413 | oversized upload |
| 415 | unsupported/non-PDF upload |
| 422 | request schema validation (content-free generic message) |
| 503 | model/sandbox unavailable, timeout, provider errors |
| 500 | storage/integrity/provenance failure — generic message only |

## 8. Testing

- Offline API tests using FastAPI `TestClient`, temp data dirs and existing
  fake embedding/generation providers; no live model/network.
- Coverage: endpoint parity, upload limits/extension/magic failures, document
  not found, index/retrieve/analyze errors, workflow 202 → poll → review →
  finalize, rejection/abstained/failed, idempotent retry, busy conflict,
  Host/Origin/CSRF/CORS rejection, no tracebacks/paths, no body logging.
- Service tests for `ingest_bytes`, `list_documents`, workflow create/process.
- Full quality gate and clean-install verification; independent read-only
  reviewer review before acceptance.

## 9. Out of scope

- Next.js/TypeScript/Tailwind UI, CSP, browser approval screens (R6B).
- Login/multi-user auth, remote model providers, hosting, R7 release work.
