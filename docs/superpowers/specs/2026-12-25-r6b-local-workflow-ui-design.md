# R6B — Local workflow UI design

**Date:** 2026-12-25
**Status:** Approved for implementation (user: "proceed" on 2026-12-25); implemented locally on 2026-12-25 with dependency/lockfile/typecheck/component-test/build/HTTP/browser-smoke evidence observed; final independent read-only review returned ACCEPT WITH MINOR NOTES on 2026-12-26 (all minor notes addressed); user accepted R6B locally on 2026-12-26 and the separate local application commit was created on top of `04f0a07` (not pushed).
**Scope:** R6B only. Consumes the accepted R6A `/api/v1` contract without API changes. R7 is out of scope.

## 1. Goal

Deliver a local-only Next.js/TypeScript/Tailwind UI for the full LexGround local
workflow: upload and list documents, inspect page provenance, build the index,
retrieve, run direct analysis, create and poll workflow runs, review
approve/reject, and finalize. Findings and document text are always rendered as
plain text under a restrictive CSP; the R4 human-approval semantics stay intact.

## 2. Environment constraint and resolution

At design time the agent environment had no DNS/network (`registry.npmjs.org`
fails to resolve) and the local pnpm store lacked React/Next metadata, so
`pnpm install` could not run. Initial implementation therefore delivered
complete source, configuration, docs, offline no-dependency TypeScript logic
tests (Node 26 built-in test runner) and source-level security checks in the
Python suite, with dependency install, lockfile generation, `tsc`, component
tests and `next build` deferred.

Later on 2026-12-25 the locked dependencies were installed from the local pnpm
store, `web/pnpm-lock.yaml` (v9) was generated with `web/pnpm-workspace.yaml`
(`allowBuilds: esbuild: true`, optional `sharp` ignored, `postcss: 8.5.35`
override), and `pnpm typecheck`, `pnpm test` (41 Node unit + 8 Vitest/Testing
Library component tests), production `pnpm build`, loopback HTTP/nonce/CSP
smoke and local Chromium workflow smoke were observed. `pnpm audit --prod` on
the final lockfile was user-observed as 0 vulnerabilities (agent shell has no
DNS); JS license inventory was recorded (no JS license policy/project license
yet). Docker PDF sandbox runtime success and GitHub Actions CI were not
observed (Docker unavailable locally; browser smoke used explicit
trusted-synthetic `process-only` API mode and the default remains `required`).
The final independent read-only review returned ACCEPT WITH MINOR NOTES on
2026-12-26 (all minor notes addressed; gates rerun); the user accepted R6B
locally on 2026-12-26 and the separate local application commit was created on
top of `04f0a07` (not pushed).

## 3. Decisions

| Topic | Decision |
|---|---|
| Stack | `web/` Next.js App Router app, TypeScript strict, Tailwind CSS (v4 PostCSS plugin), `pnpm` package manager. |
| Process/binding | Next serves only the UI on loopback: `next dev/start -H 127.0.0.1 -p 3000`. |
| API access | Browser calls the R6A API directly at default `http://127.0.0.1:8000`; override via loopback-validated `NEXT_PUBLIC_LEXGROUND_API_BASE_URL` (inlined by Next.js at build time, so changing it requires rebuilding; runtime middleware mismatch fails closed). Matches R6A CORS/Origin/CSRF allowlist. No Next server-to-API proxy. |
| API changes | None. No R6A endpoint or schema change. |
| Workflow discovery | R6A has no workflow-list endpoint; the UI stores a bounded recent-run hint list in `localStorage` and supports manual run-ID lookup. Authoritative state always comes from `GET /workflows/{run_id}`. |
| Rendering | React text nodes / `<pre>` only. No `dangerouslySetInnerHTML`, Markdown renderer, `innerHTML`, document-supplied links/images, or remote fonts/scripts. |
| CSP | Nonce-based CSP per request in Next middleware; production has no `unsafe-inline`/`unsafe-eval`; `connect-src` only `'self'` plus the validated loopback API origin. Dev-only allowances for HMR. |
| Credentials | `credentials: "omit"`, no cookies or auth headers; `X-LexGround-CSRF: 1` on every POST. |
| Approvals | Review form appears only for `needs_review`, requires reviewer plus explicit approve/reject, displays read-only `draft_sha256`; finalize only for `approved`. Never auto-approve or auto-finalize. |
| External resources | No Google Fonts, analytics, telemetry, remote images or third-party scripts. |

## 4. Architecture

```
web/
  package.json, pnpm-lock.yaml, pnpm-workspace.yaml, tsconfig.json,
  next.config.ts, postcss.config.mjs, vitest.config.ts, middleware.ts
  app/
    layout.tsx, globals.css
    page.tsx
    documents/[docId]/page.tsx
    workflows/[runId]/page.tsx
  components/
    app-shell.tsx, home-workspace.tsx
    document-workspace.tsx, retrieval-panel.tsx
    direct-analysis-panel.tsx, workflow-create-panel.tsx
    workflow-workspace.tsx, analysis-result.tsx
    error-banner.tsx, status-badge.tsx
  lib/
    security.ts (API URL validation, nonce, CSP + security headers)
    types.ts (typed R6A response/request contracts)
    api-client.ts (typed fetch client, CSRF, error envelope)
    workflow-poll.ts (queued/analyzing polling controller)
    recent-runs.ts (bounded localStorage hint store)
    format.ts (deterministic display helpers)
  tests/
    unit/*.test.ts (Node built-in runner, no dependencies)
    components/*.test.tsx (Vitest/Testing Library)
```

- `lib/security.ts` has no Next/React imports and is testable under Node.
- `lib/api-client.ts` accepts an injected `fetch` implementation for offline
  tests, validates IDs before URL construction, rejects redirects
  (`redirect: "error"`), omits credentials, adds the CSRF header to POSTs, and
  maps non-2xx responses to a typed error using the API envelope
  `{"error":{"code","message"}}` without echoing response bodies.
- `lib/workflow-poll.ts` polls only while status is `queued` or `analyzing`,
  stops on `needs_review` or terminal states, supports `AbortSignal`, and uses
  injectable sleep for deterministic tests.
- `lib/recent-runs.ts` validates stored entries, deduplicates by run ID, caps at
  20 and tolerates malformed/absent storage; it stores only run ID, document ID,
  user question, timestamp and last status (never document text).
- Middleware reads `NEXT_PUBLIC_LEXGROUND_API_BASE_URL` (default
  `http://127.0.0.1:8000`), validates it as a loopback origin, generates a
  per-request nonce, forwards it on the request (`x-nonce` and request CSP) and
  sets CSP plus static security headers on the response.
- `next.config.ts` disables the `X-Powered-By` header and keeps builds local
  (`NEXT_TELEMETRY_DISABLED=1` in scripts).

## 5. Screens

1. **Home (`/`)**
   - Header: product name, local/synthetic-only notice.
   - Health and sandbox readiness cards loaded from `GET /health` and
     `GET /sandbox`; sandbox unavailable is shown as readiness text, not a crash.
   - PDF upload (single file, `.pdf`, bounded by API error) → `POST /documents`
     → refresh list. Client does not trust filename/extension as validation.
   - Document list from `GET /documents` with filename, page count, size,
     ingestion time and link to the workspace.
   - Open workflow by run ID; recent-run list from `localStorage` with clear.
2. **Document workspace (`/documents/[docId]`)**
   - Validates `doc_id` shape; loads `GET /documents/{doc_id}`.
   - Metadata and page provenance (page number, offsets, plain-text page text).
   - Index status (`GET index-status`), Build/Rebuild (`POST index`).
   - Retrieval form (query, top-k 1–50, method lexical/semantic) and ranked hit
     cards with score, page, chunk ID, spans and plain-text chunk text.
   - Direct analysis form (question, method, top-k, collapsible advanced
     generation options); clearly labelled one-off and not persisted/reviewable.
     Renders the shared analysis view; HTTP 200 structured failures are shown as
     their status.
   - Workflow creation form (question, method optional); `202` queued run is
     remembered in recent runs and navigates to `/workflows/[runId]`.
3. **Workflow run (`/workflows/[runId]`)**
   - Validates `run_id` shape; loads run; polls while queued/analyzing with
     cleanup on unmount; manual refresh; polling/API errors displayed.
   - Shows status, method, timestamps, document link, error code if any.
   - Shared analysis view for answer/abstention/verification failure/generation
     failure, claims, citations with quote/page/status/match provenance,
     rejected claims and verification summary.
   - Review panel only when `needs_review` and `draft_sha256` present: reviewer
     (1–100 chars), approve/reject, read-only draft fingerprint; POST
     `/workflows/{run_id}/review`; replace state with authoritative response.
   - Finalize panel only when `approved`: explicit button → POST
     `/workflows/{run_id}/finalize`; then display finalized state/timestamp.
   - Terminal states (`abstained`, `failed`, `rejected`, `finalized`) stop
     polling and show clear status.

## 6. Security controls

- **CSP (production):** `default-src 'self'; script-src 'self'
  'nonce-<random>' 'strict-dynamic'; style-src 'self'; img-src 'self' data:;
  font-src 'self'; connect-src 'self' <loopback-api-origin>; object-src 'none';
  base-uri 'self'; form-action 'self'; frame-ancestors 'none'`.
  Development additionally permits `'unsafe-eval'` and loopback HMR websockets
  only; `unsafe-inline` is never emitted.
- **Headers:** `X-Content-Type-Options: nosniff`, `Referrer-Policy:
  no-referrer`, `X-Frame-Options: DENY`, restrictive `Permissions-Policy`.
- **API base URL:** reject non-loopback hosts, credentials, paths other than
  `/`, queries and fragments; fail closed with a visible configuration error.
- **Untrusted content:** document pages, questions, answers, claims, quotes and
  error text are rendered as plain text; no HTML/Markdown interpretation.
- **Network:** UI server itself binds loopback; no remote fonts/images/scripts;
  API requests go only to the validated loopback base URL; no cookies.
- **Threat model:** update `docs/THREAT_MODEL.md` with the R6B browser boundary,
  CSP/plain-text rendering, localStorage hints and remaining limits (no login,
  CSP is defence-in-depth not a boundary against same-user processes; Next
  dependency lockfile/audit and JS license policy/NOTICE disposition remain
  required; Docker sandbox runtime and CI unobserved).

## 7. Error handling

- API errors show the content-free envelope message and code; network/parse
  failures show generic content-free UI errors.
- Form validation uses bounded client checks as convenience only; server
  remains authoritative.
- 409 `workflow_busy`, `draft_mismatch`, `approval_required`, 503 model/sandbox
  errors and 409 `index_locked` are displayed without retry loops or fabricated
  success.

## 8. Testing and verification

Observed on 2026-12-25 (macOS arm64, Node v26.13.1, pnpm 11.28.9):
- `node --test web/tests/unit/*.test.ts` — 41 passed (loopback URL
  validation/fail-closed, CSP header/nonce, API client CSRF/credentials/redirect/
  error envelope/ID validation via injected fetch, polling state machine
  including abort and stop conditions, recent-run parsing/limits/dedupe/storage
  failure tolerance, formatting/ID validators, review/finalize gating).
- `pnpm test:components` / `pnpm test` — 8 Vitest/Testing Library component
  tests across 3 files (plain-text hostile input, upload/list, malformed
  document-ID link fallback, polling transitions, review/finalize gating,
  error display), total 49 tests passing.
- Python source security tests (`tests/test_web_security.py`, 10 passed)
  scanning `web/` app/components/lib for forbidden HTML-injection/
  external-resource patterns and asserting CSP/security header config, dynamic
  nonce wiring, lockfile/workspace policy, config-error behavior and loopback
  binding.
- `pnpm install --frozen-lockfile --offline` passed with lockfile v9 and
  `pnpm-workspace.yaml` policy (`postcss 8.5.35` override, ignored optional
  `sharp`, allowed `esbuild` script); `pnpm typecheck` passed; `pnpm build`
  passed with dynamic routes, 35 kB middleware and no multiple-lockfile warning.
- Loopback HTTP smoke observed 200 responses, unique per-request nonce, all
  script tags nonced with 0 nonceless, strict production CSP including
  `connect-src 'self' http://127.0.0.1:8000`, security headers, no
  `x-powered-by`, `Cache-Control: no-store`; invalid base URL returned
  content-free plain-text HTTP 500 with `default-src 'none'`.
- Local Chromium workflow smoke (temporary API on `127.0.0.1:8001` because port
  8000 was occupied; explicit `LEXGROUND_PDF_SANDBOX_MODE=process-only`,
  trusted synthetic data only, local models) observed upload/list, provenance,
  lexical/semantic retrieval, index build, direct analysis, workflow
  create/poll to `needs_review`, explicit approval, explicit finalization,
  bounded `localStorage` hint only, loopback-only requests, 0 scripts without
  nonce and no CSP violations. Default Docker sandbox returned 503
  `pdf_sandbox_unavailable` and is not claimed passing.
- `pnpm licenses list` inventory: 140 unique packages total; production 15
  after ignoring `sharp` (only `caniuse-lite` CC-BY-4.0 outside Python
  allowlist); dev includes MIT-0, BlueOak-1.0.0, MPL-2.0 (`lightningcss`).
  `pnpm audit --prod` on the final lockfile was user-observed as 0
  vulnerabilities.
- Existing Python offline suite remains green (457 passed, 2 deselected); ruff
  check/format (150 files), mypy (118 files), secret scan, Python license check
  (70 dependencies), package verifier (243 files, 21 PDFs) and clean-install
  `--skip-docker` passed. Details in `docs/ACCEPTANCE.md` (R6B).

Final independent read-only review returned ACCEPT WITH MINOR NOTES on
2026-12-26 (all minor notes addressed; gates rerun); the user accepted R6B
locally on 2026-12-26 and the separate local application commit was created on
top of `04f0a07` (not pushed).

Not observed / open:
- Docker PDF sandbox runtime success and GitHub Actions CI (protected workflow
  change requires separate explicit approval).
- JS license policy/NOTICE and project license decision (R7/public release).
- Tag, push, publication or deployment.

## 9. Out of scope

R7 release work, R6A API changes, CI workflow edits, login/multi-user auth,
document download/delete, remote model providers, hosting/publication, live
model tests, browser binary downloads. (Local browser smoke used the existing
local Chromium automation; no browser binary was downloaded.)
