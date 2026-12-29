# ADR-0015 — Local FastAPI service boundary (R6A)

**Status:** Accepted locally (R6A) on 2026-12-25 after independent read-only
review returned ACCEPT WITH MINOR NOTES (no blockers or material findings;
minor notes addressed); separate local application commit created on top of
`a3d2e12`, not pushed. R6B (Next.js UI) is separate and not started.

**Date:** 2026-12-25.

## Context

R1–R5 exposed LexGround through the CLI, `LexGroundService` and
`WorkflowService`. R6A adds a local HTTP boundary for a future browser UI while
keeping all ingestion, retrieval, analysis, citation verification, workflow
state transitions and approval logic in the existing deterministic services.
The local machine remains the trust authority: there is no login, no hosted
deployment and no remote model provider.

## Decision

Add `src/lexground/api/` with `create_app(settings=None, *, service=None,
workflow_service=None) -> FastAPI` and expose it through `lexground serve
[--host 127.0.0.1] [--port 8000]`.

### Process and shared state

- One process owns the app and one lifespan creates or adopts one shared
  `LexGroundService` and one `WorkflowService` on `app.state`. This preserves
  embedded Qdrant's single-process ownership and the R4 workflow file lock.
- Injected services are supported for offline tests; otherwise the services are
  constructed from validated `Settings` at lifespan startup. No model call
  starts on startup.
- `WorkflowTaskManager` tracks at most one active background analysis task.
  Shutdown cancels the task and closes its workflow lock; persisted `queued` /
  `analyzing` state is left recoverable. Retrying the same `run_id` after a
  restart invokes the existing R4 `analysis_interrupted` semantics rather than
  silently repeating a model call.

### HTTP contract (`/api/v1`)

| Method and path | Result |
|---|---|
| `GET /health` | `{"status":"ok","version":"..."}` — no paths or configuration |
| `GET /sandbox` | Existing `check_sandbox(settings)` result |
| `POST /documents` | Bounded multipart `file` upload → `201 IngestedDocument` |
| `GET /documents` | Ordered `DocumentSummary[]` without page text |
| `GET /documents/{doc_id}` | `IngestedDocument` with page provenance |
| `POST /documents/{doc_id}/index` | Optional `{"rebuild":bool}` → `IndexStatus` |
| `GET /documents/{doc_id}/index-status` | `IndexStatus` |
| `POST /documents/{doc_id}/retrieve` | `{query, top_k?, method?}` → `RetrievalResponse` |
| `POST /documents/{doc_id}/analyze` | CLI-equivalent options → `AnalysisResult` (HTTP 200 for structured analysis failures) |
| `POST /workflows` | `{doc_id, question, method?, run_id?}` → `202` queued `RunView`; background analysis |
| `GET /workflows/{run_id}` | `RunView` for polling |
| `POST /workflows/{run_id}/review` | `{reviewer, decision, draft_sha256}` → synchronous `RunView` |
| `POST /workflows/{run_id}/finalize` | Synchronous `RunView`; rejected unless approved |

OpenAPI schema is available at `GET /api/v1/openapi.json`; interactive Swagger
and ReDoc pages are disabled (`/docs`, `/redoc`, `/openapi.json` return the
content-free 404 envelope).

Uploads are parsed by the multipart parser with `max_files=1`, `max_fields=0`
and a small non-file field cap. A middleware bounds the cumulative request
stream before the parser completes: `max_pdf_bytes + 64 KiB` multipart
overhead for `POST /api/v1/documents`, 1 MiB for other routes. File bytes are
read in chunks with an explicit `max_pdf_bytes` check, passed to
`LexGroundService.ingest_bytes`, and persisted under the existing hash-named
storage path. Client filenames are metadata only and are sanitized.

### Security controls

Middleware order from outermost to innermost:

1. `HostAllowlistMiddleware` — requires exactly one `Host` header naming
   `127.0.0.1`, `localhost` or `::1` with an optional valid port; rejects DNS
   rebinding with a content-free 400 envelope.
2. `CorsMiddleware` — handles allowlisted loopback preflights only for `GET`,
   `POST`, `OPTIONS` and the documented request headers; never emits
   `Access-Control-Allow-Credentials` or a wildcard. Any response to an
   allowlisted `Origin` carries `Access-Control-Allow-Origin` and `Vary:
   Origin`.
3. `OriginCsrfMiddleware` — rejects duplicate or non-allowlisted `Origin`
   values (403), rejects `Sec-Fetch-Site: cross-site` (403), and requires
   exactly `X-LexGround-CSRF: 1` on `POST`, `PUT`, `PATCH` and `DELETE` (403).
   Simple/same-origin non-browser clients without an `Origin` header still need
   the CSRF header for mutations.
4. `BodyLimitMiddleware` — enforces the route body caps described above and
   emits the content-free 413 envelope.

The allowlist comes from `LEXGROUND_API_ALLOWED_ORIGINS`, a comma-separated
list of loopback `http(s)` origins validated by `validate_loopback_origin`
(default `http://127.0.0.1:3000,http://localhost:3000`; wildcards, paths,
credentials, queries and fragments are rejected).

Additional controls: `lexground serve` rejects any bind host outside
`127.0.0.1`/`localhost`/`::1` and ports outside 1–65535; FastAPI telemetry
(tracing, metrics, logs, operation spans, auto-configure) is disabled and the
app performs no request/response body logging; no cookies or credentials are
issued. All error bodies use `{"error":{"code":"...","message":"..."}}` with
no Pydantic `detail`, traceback, filesystem path or document content.

### Error mapping

- 400: invalid document/run ID, query, question, analysis options, retrieval
  method/top-k, malformed review payload, malformed multipart or request shape.
- 404: missing document or workflow run (and disabled docs routes).
- 409: index not ready/config mismatch/incomplete/locked, workflow busy or
  conflicting run, draft mismatch, not reviewable, review conflict, approval
  required.
- 413: request/upload size limit; 415: unsupported upload type.
- 422: FastAPI request validation, rendered with a generic message only.
- 503: model/sandbox unavailable, timeout or provider failure.
- 500: storage, integrity or provenance failure and unexpected exceptions,
  rendered with a generic message only.
- `AnalysisResult` structured failures (`generation_failed`,
  `verification_failed`, `abstained`) remain HTTP 200; clients inspect
  `status` as with the CLI.

### Workflow execution

`POST /workflows` validates the request, persists the queued run synchronously
via `WorkflowService.create_or_resume` (no model call in the request), then
starts `WorkflowService.process(run_id)` as a managed `asyncio` task and
returns 202 with the persisted `RunView`. `WorkflowService.start` remains the
blocking CLI composition of create + process.

- A concurrent request with no matching active `run_id` returns
  `409 workflow_busy`; a retry with the active `run_id` and identical
  document/question/method returns the persisted current view without starting
  a second task; a differing request returns `409 run_conflict`.
- Review and finalization are synchronous and hash-bound exactly as R4. A run
  can become visible as `needs_review` slightly before its background graph
  task closes the checkpoint and releases the workflow lock, so those routes
  briefly wait for the matching active task before entering the lock. This
  avoids a spurious `workflow_busy` without changing persisted state or
  approval rules.
- Background failures are persisted by the workflow service; the task manager
  catches escaped exceptions to avoid unhandled-task noise and never fabricates
  success. It logs only the run ID and exception type (never message/body) so a
  failure outside the normal persistence path remains diagnosable and
  content-free.

## Alternatives considered

- **Duplicate route logic for the API** — rejected; full parity and one
  authority require delegating to `LexGroundService` and `WorkflowService`.
- **Middleware advices/ad-hoc auth tokens** — rejected for R6A; local OS
  access is the authority and a token would add storage complexity without
  changing the single-user trust model. Host, Origin/CSRF and loopback CORS
  address browser/DNS-rebinding attacks.
- **Global 20 MiB body limit only** — rejected; non-upload JSON requests stay
  capped at 1 MiB and uploads get the configured `max_pdf_bytes` plus bounded
  multipart overhead.
- **Synchronous workflow execution in `POST /workflows`** — rejected because a
  model call can take seconds to minutes; queued creation plus polling matches
  the accepted R4 persisted state machine and enables a responsive eventual UI.
- **Starlette default error handler / docs UI** — rejected because default
  errors include `detail` and docs pages load third-party assets. The app uses
  its own content-free handlers and disables interactive docs.

## Consequences and limits

- Single-process app and single active background workflow task per process;
  horizontally scaling or multi-worker uvicorn is out of scope and would
  violate embedded Qdrant/workflow lock ownership. Synchronous Qdrant-using
  operations still run concurrently in worker threads (`run_in_threadpool`), so
  overlapping semantic index/retrieve/status requests within the same process
  can fail closed with `409 index_locked` while another operation holds the
  embedded Qdrant path lock; callers may retry after the active operation.
  This does not corrupt state and is distinct from multi-process access.
- Loopback binding plus Host/Origin/CSRF is not a security boundary against
  other processes or users on the same machine; local OS access remains the
  authority, matching R4.
- No authentication, multi-user accounts, TLS termination, CSP browser UI or
  file-download endpoint in R6A; the R6B UI must render findings as plain text
  with CSP.
- Upload bytes are handled by Starlette's multipart parser (spooling large
  parts to a temporary file) under the streaming byte cap; they are never used
  as a client-controlled filesystem path and the temporary upload is closed
  with the form context.
- Shutdown cancels the background task and persists/recoverably leaves
  interrupted state, but a model call already executing in a worker thread
  cannot be forcibly stopped; it may finish after lock release until its own
  timeout. The persisted recovery path does not silently repeat that attempt.
- Unexpected exceptions produce content-free HTTP 500 responses, while
  uvicorn/Starlette may still write a server-side traceback to local stderr;
  request/response bodies are not logged. The CLI tests exercise `serve`
  validation with a monkeypatched uvicorn runner rather than binding a real
  socket in the offline suite.
- CI has not yet been executed for the R6A working tree; local offline
  verification is recorded in `docs/PROJECT_STATE.md` and `docs/ACCEPTANCE.md`.
