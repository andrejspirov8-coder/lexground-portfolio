# ADR-0016 — Local workflow web UI (R6B)

**Status:** Implemented locally in the working tree on 2026-12-25; dependency
installation/lockfile, typecheck, 41 Node unit + 8 Vitest component tests,
production build, loopback HTTP/nonce/CSP smoke and local Chromium workflow
smoke observed. The final full independent read-only review on 2026-12-26
returned **ACCEPT WITH MINOR NOTES** (no blockers or material defects) after an
initial CHANGES REQUIRED finding (request CSP nonce was not consumed by
statically rendered App Router output) was remediated and re-reviewed with
ACCEPT for the delta; all final minor notes were addressed. The user accepted
R6B locally on 2026-12-26 and the separate local application commit was created
on top of `04f0a07` (not pushed). Docker PDF sandbox runtime success and CI were
not observed (Docker unavailable locally; browser smoke used explicit
trusted-synthetic `process-only` API mode; protected workflow unchanged).

**Date:** 2026-12-25.

## Context

R6A provides a local FastAPI `/api/v1` boundary over `LexGroundService` and
`WorkflowService`. R6B adds the browser UI for the full local workflow —
upload/list documents, inspect source provenance, build/query the index,
run one-off analysis, create and poll reviewed workflow runs, record an
explicit human approval/rejection and finalize — without changing the R6A API,
weakening the R4 approval gate, or sending data off the machine.

At initial implementation time the agent environment had no DNS/network and the
local pnpm store lacked React/Next metadata, so `pnpm install` could not run.
Per the user decision ("design now, build once deps available"), the source,
configuration, dependency-free TypeScript logic tests and source-level security
tests were implemented first, with dependency installation, lockfile
generation, typecheck, component tests, production build and loopback smoke
deferred. Later on 2026-12-25 the locked dependencies were installed from the
local pnpm store, `pnpm-lock.yaml` was generated from real resolution, and
typecheck, component tests, production build, HTTP/browser smoke and a JS
license inventory were observed. `web/pnpm-workspace.yaml` records the reviewed
pnpm 11 policy: `allowBuilds: esbuild: true`, optional `sharp` ignored, and a
`postcss: 8.5.35` override (removing `next`'s `postcss 8.4.31`). The final
full read-only review returned ACCEPT WITH MINOR NOTES on 2026-12-26 and the
minor notes were addressed; the user accepted R6B locally on 2026-12-26 and
the separate local application commit was created on top of `04f0a07` (not
pushed).

## Decision

### Stack and process boundary

- Add a Next.js App Router application in `web/` using TypeScript strict mode
  and Tailwind CSS v4 (PostCSS plugin), managed by pnpm. There is no change to
  the Python package, locked Python dependencies or R6A API.
- `pnpm dev` / `pnpm start` bind the UI server to loopback only:
  `next dev/start -H 127.0.0.1 -p 3000`; `NEXT_TELEMETRY_DISABLED=1` is set in
  every Next script and `poweredByHeader` is disabled.
- The browser calls the R6A API directly at `http://127.0.0.1:8000` by default.
  `NEXT_PUBLIC_LEXGROUND_API_BASE_URL` can override it, but only with a
  canonical loopback `http(s)` origin (no credentials, path other than `/`,
  query or fragment); invalid values fail closed: middleware returns a
  content-free `text/plain` HTTP 500 configuration error (with a
  `default-src 'none'` CSP) before any page renders, and the browser client also
  refuses invalid values. Next.js inlines `NEXT_PUBLIC_*` into the client
  bundle at build time, so changing the API base URL requires rebuilding;
  middleware reads the value at runtime and a mismatch fails closed (client
  refusal or CSP `connect-src`). No Next-to-API proxy is introduced, so the
  existing R6A Host, Origin, CSRF and CORS contract remains the single HTTP
  boundary.

### Workflow discovery

R6A has no workflow-list endpoint. The UI keeps a bounded `localStorage` hint
store (`lexground.recent-runs.v1`, max 20 entries, run ID, document ID, question,
timestamp and last-seen status only — never document text) and offers manual
run-ID lookup. Every opened run fetches authoritative state from
`GET /api/v1/workflows/{run_id}`; stored status is only a display hint and is
updated as polling observes changes.

### Screens

- **Home (`/`)**: health/sandbox readiness, PDF upload, stored document list,
  manual run lookup and recent-run hints with clear.
- **Document workspace (`/documents/[docId]`)**: metadata, SHA-256, page
  provenance rendered as plain text, index status and build/rebuild, retrieval
  panel, one-off direct analysis form (clearly not persisted/reviewable) and
  workflow-run creation that navigates to the run page.
- **Workflow run (`/workflows/[runId]`)**: authoritative fetch, polling while
  `queued`/`analyzing` with abort cleanup, status/timestamps/error code,
  shared analysis view (answer, abstention, verification failure, generation
  failure, claims, citations, rejected claims, verification summary), review
  form only on `needs_review` with a valid read-only `draft_sha256`, and
  finalize only on `approved`. Nothing is auto-approved or auto-finalized.

### Security controls

- `web/middleware.ts` generates a per-request cryptographic nonce, validates
  the API base URL (returning a content-free plain-text configuration error on
  invalid values), forwards `x-nonce` and the request CSP header for Next's
  script nonces, and sets `Content-Security-Policy` plus static headers
  (`X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `X-Frame-Options: DENY`, restrictive `Permissions-Policy`,
  `Cross-Origin-Opener-Policy: same-origin`).
- The root layout reads `headers()` from `next/headers` and all App Router pages
  declare `dynamic = "force-dynamic"`, so responses are rendered per request and
  Next.js can attach the request nonce to its script tags instead of serving
  static prerendered HTML that would fail `script-src`. Production build/HTTP
  smoke confirmed unique per-request nonces, all rendered script tags nonced
  (0 nonceless), strict CSP without `unsafe-inline`/`unsafe-eval`, and
  `connect-src 'self' http://127.0.0.1:8000`; local Chromium browser smoke
  recorded 0 scripts without nonce, no CSP violations and loopback-only
  requests. Invalid base URL returned a content-free plain-text HTTP 500 with
  `default-src 'none'`.
- Production CSP: `default-src 'self'; script-src 'self' 'nonce-…'
  'strict-dynamic'; style-src 'self'; img-src 'self' data:; font-src 'self';
  connect-src 'self' <loopback-api-origin>; object-src 'none'; base-uri 'self';
  form-action 'self'; frame-ancestors 'none'`. Development additionally allows
  `'unsafe-eval'` and loopback HMR websockets only; `unsafe-inline` is never
  emitted and no inline style props are used.
- `web/lib/api-client.ts` validates stable ID shapes before URL construction,
  sends `X-LexGround-CSRF: 1` on every POST, uses `credentials: "omit"`,
  `cache: "no-store"` and `redirect: "error"`, parses the content-free error
  envelope, and never logs or renders raw response bodies. All state-changing
  forms call only explicit user-triggered actions.
- Document text, questions, answers, claims, quotes, filenames, tool output and
  error text are rendered only as React text nodes / `<pre>`; there is no
  `dangerouslySetInnerHTML`, `innerHTML`, Markdown renderer, document-supplied
  link/image, iframe, external font, remote script or telemetry. Workspace
  links render only for strict document/run IDs; malformed IDs fall back to
  plain text.

### Verification approach and observed evidence

- Node unit tests (41) cover pure TypeScript modules in `web/lib/` (loopback
  URL/CSP/nonce, API client, polling state machine, recent-run store, workflow
  review/finalize gating, error formatting, ID/display helpers) with
  `web/tests/unit/*.test.ts`.
- Vitest/Testing Library component tests (8 across 3 files) cover hostile
  plain-text rendering, upload/list, polling, review/finalize gating, malformed
  document-ID link fallback and error display; jsdom setup uses an explicit
  in-memory `Storage` and loopback URL.
- Python `tests/test_web_security.py` (10 tests) scans source, CSP/headers,
  configuration-error behavior, nonce wiring, CSRF/credentials/redirect
  controls, `localStorage` confinement, dependency exclusions,
  lockfile/workspace policy and required screens.
- `pnpm install --frozen-lockfile --offline` passed with `web/pnpm-lock.yaml`
  (v9, `next 15.5.31`, `react`/`react-dom 19.3.1`, overridden `postcss
  8.5.35`, ignored optional `sharp`; pnpm 11 reported supply-chain policy
  pass); `pnpm typecheck` passed; `NEXT_TELEMETRY_DISABLED=1 pnpm build` passed
  with dynamic routes and no multiple-lockfile warning via
  `outputFileTracingRoot`.
- Loopback HTTP smoke observed HTTP 200 for `/`, document and workflow pages,
  per-request nonces on every script tag, strict production CSP, static security
  headers, no `x-powered-by` and `Cache-Control: no-store`; invalid config
  returned plain-text HTTP 500. Local Chromium smoke covered upload/list,
  provenance, lexical/semantic retrieval, index build, direct analysis,
  workflow create/poll to `needs_review`, explicit approval and finalization,
  bounded `localStorage` hint only, 0 scripts without nonce, loopback-only
  requests and no CSP violations. Browser smoke used a temporary loopback API on
  port 8001 (port 8000 was occupied by an unrelated local process) with explicit
  `LEXGROUND_PDF_SANDBOX_MODE=process-only` and trusted synthetic data only
  because Docker was unavailable; default Docker sandbox remains `required` and
  is not claimed passing.
- `pnpm licenses list` inventoried 140 unique name@version packages; production
  has 15 after ignoring `sharp` with only `caniuse-lite` CC-BY-4.0 outside the
  Python allowlist; dev includes MIT-0, BlueOak-1.0.0 and MPL-2.0
  (`lightningcss`). No JS license policy/NOTICE or project license is declared
  yet. `pnpm audit --prod` on the final lockfile was user-observed in an online
  terminal as 0 vulnerabilities (the agent shell had no DNS; the pre-override
  audit reported 4 advisories via `next -> postcss 8.4.31`, addressed by the
  override).
- Final Python/repository gate results are recorded in `docs/ACCEPTANCE.md`
  (R6B): offline pytest 457 passed/2 deselected, test_web_security 10 passed,
  ruff/format/mypy/secret/license/package verifier (243 files, 21 PDFs)/
  clean-install `--skip-docker` passed.
- Final review: the full independent read-only review on 2026-12-26 returned
  **ACCEPT WITH MINOR NOTES** (no blockers/material defects; a first attempt
  hit a provider free-usage-limit error and was retried); minor notes were
  addressed and gates rerun. The reviewer was read-only and did not execute
  tests/builds.
- Not observed / open: Docker sandbox runtime success, GitHub Actions CI
  (protected workflow changes require separate explicit approval),
  tag/push/publication.

## Alternatives considered

- **Next.js API route proxy** — rejected; direct loopback browser calls avoid a
  second HTTP surface and reuse the accepted R6A CORS/Origin/CSRF controls.
- **Server components / server actions for mutations** — rejected for R6B
  simplicity and security: all mutations happen in explicit client actions with
  the CSRF header, no server-side secret/state access is needed, and the UI
  remains a static-ish shell over the local API.
- **Markdown/HTML rendering of model answers or quotes** — rejected; document
  and model output are untrusted data, so plain-text React nodes are used.
- **Workflow list endpoint in R6A** — rejected; no API change is in scope, and
  bounded browser hints plus manual run-ID lookup are sufficient for the
  single-user local workflow.
- **Commit a hand-written or absent lockfile** — rejected; a lockfile must come
  from real dependency resolution and license reporting. It was generated by
  the real pnpm install once the local store was populated and is committed as
  `web/pnpm-lock.yaml` with the reviewed workspace override/ignore policy.

## Consequences and limits

- The web stack is a second toolchain (Node.js 26/pnpm 11/Next.js 15) with its
  own lockfile (`web/pnpm-lock.yaml`) and dependency audit/license review. The
  final lockfile was tested with install/typecheck/component tests/build/HTTP
  smoke/browser smoke and user-observed `pnpm audit --prod` 0 vulnerabilities;
  final independent review returned ACCEPT WITH MINOR NOTES (notes addressed)
  and the user accepted R6B locally on 2026-12-26 (separate local application
  commit created on top of `04f0a07`, not pushed); Docker sandbox runtime/CI
  are unobserved.
- There is still no login or multi-user authorization; local OS access remains
  the authority. CSP and plain-text rendering are defence-in-depth, not a
  boundary against other processes or users on the same machine.
- `localStorage` hints can be read or modified by anything running in the same
  browser origin; they never determine authoritative run state, and the API
  continues to enforce all review/finalization rules server-side.
- No JS license policy, NOTICE or project license is declared yet. The license
  inventory (production: MIT/ISC/BSD-3-Clause/0BSD/Apache-2.0 plus CC-BY-4.0
  `caniuse-lite`; dev-only MPL-2.0 `lightningcss`, MIT-0 and BlueOak-1.0.0) must
  be dispositioned before R7/public release. Optional `sharp`/libvips
  (LGPL-3.0-or-later) was excluded via `ignoredOptionalDependencies` since the
  UI does not use Next image optimization.
- A new `web/` app is excluded from Python packaging but included in the
  repository package-content verifier for intended source, lockfile and
  workspace files; build artifacts/local env files are rejected.
