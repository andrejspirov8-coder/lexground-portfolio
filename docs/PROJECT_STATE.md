# LexGround — Project State

**Last updated** · 2026-12-27, Europe/Vilnius.

**v0.1.1 local handoff** · The patch over the accepted `v0.1.0` tag
passed clean installation, the local Docker demo and the approval workflow.
The reduced PDF worker excludes OpenSSL and SQLite. The connected dependency
audits passed with 26 existing Debian matches and zero new findings on arm64.
The next baseline review is due by 21 January 2027 or sooner if fixes arrive.
The web suite ran locally. Native Linux verification on this version awaits
a separately approved push.
See [candidate evidence](ACCEPTANCE.md#v011-local-candidate) and
[completion checklist](superpowers/plans/2026-12-27-project-completion.md).

**R7 portfolio release** · Implemented and accepted locally on 2026-12-26 on top
of accepted R6B commit `9690144`: MIT project `LICENSE` and PEP 639 metadata,
fail-closed JS dependency licence policy/NOTICE (`tools/check_js_licenses.py`,
ADR-0017, `docs/THIRD_PARTY_NOTICES.md`), reproducible checked-in demo report
(`evals/reports/demo/r7_demo.json`), JS inventory report
(`evals/reports/security/r7_js_licenses.json`), package-verifier allowances,
offline tests, documentation polish and refreshed `v0.1.0` release notes.
Final independent read-only review returned **ACCEPT WITH MINOR NOTES** (no
blockers or material defects) on 2026-12-26; all minor notes were addressed
(source-fingerprint currentness assertion, sandbox-validation symmetry
hardening with regenerated demo report, and third-party notice precision).
The separate local R7 application commit and annotated local `v0.1.0` tag were
created locally; nothing is pushed, published or deployed.

**R7 verification (observed locally 2026-12-26, including post-remediation
rerun)** · `uv lock --check`, ruff check/format (158 files), mypy (122 source
files), offline pytest (**477 passed, 2 deselected in 44.01s**), secret scan (0
findings), Python licence check (70 dependencies), package verification (254
files, 21 synthetic PDFs, 3 datasets byte-identical), JS report
`--verify-report` and live check (140 packages: 15 production, 125
development-only, all allowed), web offline frozen install/typecheck (41 Node
unit + 8 component tests)/production build, gitleaks candidate-snapshot scan
(no leaks after adding the exact R7 demo report source-manifest line to
`.gitleaks.toml`). Demo report generated live with local `gpt-oss:20b` under
explicit `process-only`: pre-approval finalize blocked (`exit 1`,
`approval_required`), explicit review by `Local demo reviewer`, finalized run
with 1 answered claim and 1 verified citation (page 5, `normalized_match`,
`review_required`), 0 rejected claims; report records `git_dirty: true` over
`9690144`, `docker_sandbox_runtime_observed: false` and a source fingerprint
matching the current tree (asserted by the offline suite). Clean-install
`--offline-sync --skip-docker --model gpt-oss:20b --verbose` passed: 254
files/21 PDFs copied, config/ingest passed, demo
`run_e43735204dce44b88f0d136797bec4d9` finalized, offline tests 477 passed/2
deselected in 47.56s, sandbox phase skipped; explicit launcher/demo smoke
(`LEXGROUND_PDF_SANDBOX_MODE=process-only ./lexground demo --model gpt-oss:20b`)
finalized run `run_fe6d7224c36f4dd9b0bdba115b08135b` with pre-approval finalize
blocked. Docker runtime, R6A–R7 CI, `pnpm audit` by the agent and
tag/publication remain unobserved/unauthorized.

**Accepted release** · The user accepted R3 grounded analysis locally and
authorized its local commit on 2026-12-21.

**Accepted release** · R4 local review and finalization is accepted and
committed locally at `76a042d`.

**Accepted slice** · The user accepted the first R5 hardening pass and
authorized its local commit on 2026-12-21.

**Accepted release** · The user accepted R5 security, reliability and evaluation
locally on 2026-12-22 and separately authorized the final local
evidence/documentation commit; the `opencode.jsonc` change was excluded from
that commit and handled as a separate configuration decision (ADR-0007 addendum
2026-12-22).

**R5 release candidate** · Changes over `43c2afe` add the default local Docker
PDF sandbox and locked audits. The latest candidate uses pypdfium2 5.16.0 with
PDFium `161.0.8216.0`. The five previously tracked upstream fixes are in the
source history of both bundled worker binaries. ARM64 and emulated AMD64
passed on Apple Silicon, both offline selections passed, and R1/R2 reproduced
the accepted results. Debian still reports 98 open findings and one
undetermined finding; the residual risk was conditionally accepted on
2026-12-22 for trusted synthetic PDFs only with the local Docker sandbox
required, a 30-day review interval (next due by 2027-01-21) and earlier review
on upstream fixes. The approved `.github/workflows/ci.yml` edits include the
`uv 0.14.0` pin, separate `security-audit` job with the reviewed 99-entry
Debian baseline, and `native-linux-verify` job. Temporary pre-acceptance
commit `a7474050a9aa4fb85dc0b7013c25e07fcad5cf75` was pushed to the private
GitHub repository; GitHub Actions run `51142826446` completed success for all
three jobs: `Quality gate (offline)`, `Security audit (OSV, network)`, and
`Native Linux x86-64 PDF sandbox verification`. Baseline expiry is a manual
governance obligation, not mechanically enforced by the gate. R5 was accepted
locally by the user on 2026-12-22 and the separate final local
evidence/documentation commit `7132c9b` was created and pushed to private
`origin/main`. GitHub Actions run `51150746026` on `7132c9b` completed with
conclusion `failure`: `Quality gate (offline)` and `Native Linux x86-64 PDF
sandbox verification` succeeded, but `Security audit (OSV, network)` failed at
`Audit locked Python dependencies` on newly published OSV advisory
`GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312` in dev-only `pypdf 6.21.4` (fixed in
`7.2.0`). The post-acceptance patch updated dev-only `pypdf` to `>=7.2,<8`
(locked `7.3.1`), was committed as `49650a8` and pushed to private
`origin/main`; GitHub Actions run `51154102184` on `49650a8` completed with
conclusion `success` for all three jobs (`Quality gate (offline)`, `Security
audit (OSV, network)`, and `Native Linux x86-64 PDF sandbox verification`). The
native verifier reported `status: passed`, `sandbox_test.passed: 1`, `skipped:
0` on Linux `x86_64`, Docker `29.4.2`, ready sandbox preflight, image
architecture `amd64`, and image lock SHA-256 `fe2b0e7c...29ad` matching
`uv.lock`. See the
[current candidate](../evals/reports/security/r5_acceptance_candidate.json)
and the [prior advisory evidence](../evals/reports/security/r5_advisory_review.json).

**R5 native verification** · `tools/verify_r5_native_linux.py` builds the
worker, checks its image and lock, and requires one passing sandbox test with
zero skips. On Apple Silicon the command returned `unsupported_host` with
exit code 2. Native Linux x86-64 verification passed in GitHub Actions run
`51142826446` on `a747405` (`native-linux-verify` job): JSON `status:
passed`, host Linux `x86_64`, kernel `7.0.0-1024-azure`, Docker `29.4.2`,
preflight `sandbox_ready: true`, image architecture `amd64`, image ID
`sha256:6540caa9...6dd06`, lock SHA-256 `6f1aaa83...90f80` matching `uv.lock`
at that run (current `uv.lock` changed to `fe2b0e7c...29ad` after the
post-acceptance `pypdf` patch), sandbox test `passed: 1`, `skipped: 0`, JUnit SHA-256
`0ea11c55...d7501`. The offline selection passed with 367 tests and 2
deselected in the local final check. Independent read-only review found no
material defects in the verifier. The attempted local Python and Debian
audit refresh had returned `scanner_failed` because this terminal could not
resolve the advisory service; the earlier measured audit plus the passing
remote CI audit job are the recorded evidence.

**Accepted release** · The user accepted R6A (FastAPI service boundary) locally
on 2026-12-25 after independent read-only review returned ACCEPT WITH MINOR
NOTES (no blockers or material findings; minor notes addressed). The separate
local application commit `04f0a07` was created on top of configuration commit
`a3d2e12` and is not pushed; GitHub Actions CI has not been executed for this
working tree.

**R6A implementation** · On 2026-12-25 the R6A FastAPI service
boundary was implemented in the working tree per the user-approved split and
design ([spec](superpowers/specs/2026-12-25-r6a-api-service-boundary-design.md),
[plan](superpowers/plans/2026-12-25-r6a-api-service-boundary.md),
[ADR-0015](adr/0015-fastapi-local-service-boundary.md)). It adds
`src/lexground/api/` (`create_app`, `/api/v1` routes, pure ASGI Host/Origin/CSRF/
CORS/body-limit middleware, content-free error envelope, managed single-active
workflow task registry) and `lexground serve [--host 127.0.0.1] [--port 8000]`
with loopback-only host/port validation; `LexGroundService.ingest_bytes` and
`list_documents`; a `WorkflowService.create_or_resume`/`process` split that
preserves R4 lock/checkpoint semantics; loopback Origin allowlist settings
(`LEXGROUND_API_ALLOWED_ORIGINS`); and locked runtime dependencies `fastapi
0.168.4`, `starlette 1.11.2`, `uvicorn 0.58.0`, `python-multipart 0.0.37`.
Security posture: one process/lifespan owns one shared service pair; Host
allowlist; duplicate/foreign Origin rejection; `Sec-Fetch-Site: cross-site`
rejection; required `X-LexGround-CSRF: 1` on mutations; loopback-only CORS
without credentials or wildcards; bounded multipart upload and 1 MiB JSON body
limit; disabled interactive docs with `GET /api/v1/openapi.json`; FastAPI
telemetry/body logging disabled; no cookies. `POST /workflows` returns `202`
with a queued `RunView` and processes in a managed background task; polling,
busy/idempotent/conflict checks and shutdown cancellation persistence are
covered. Review/finalize remain synchronous and hash-bound.

Observed locally on macOS arm64 (2026-12-25) before independent review and
without any R6A commit or push:

| Command | Observed result |
|---|---|
| `uv lock --check` | Passed (`Resolved 73 packages in 5ms`) |
| `uv run --offline ruff check .` / `ruff format --check .` | Passed; 145 files formatted |
| `uv run --offline mypy` | Passed; no issues in 117 source files |
| `uv run --offline pytest -q -m "not llm and not e2e and not slow"` | 446 passed, 2 deselected in 50.48s |
| `uv run --offline python tools/scan_secrets.py` | Passed: 0 findings |
| `uv run --offline python tools/check_licenses.py` | Passed: 70 dependencies, all allowlisted |
| `uv run --offline python -m tools.verify_package_contents` | Passed: 194 files, 21 synthetic PDFs, 3 datasets byte-identical |
| `uv run --offline python -m tools.verify_clean_install --offline-sync --verbose` | `status: passed`; clean sync/config/ingest/Docker sandbox (`arm64`)/offline tests (`446 passed, 2 deselected in 55.26s`); demo `not_run` (`no_model`) |
| `actionlint .github/workflows/ci.yml` / `git diff --check` | Passed (exit 0) |

Independent read-only `reviewer` review on 2026-12-25 returned **ACCEPT WITH
MINOR NOTES** (no blockers or material findings). Minor notes were addressed:
the same-process concurrent Qdrant `409 index_locked` operational limit and
shutdown worker-thread tail are documented in ADR-0015/THREAT_MODEL §11;
escaped background-task exceptions now log only run ID and exception type with
a content-free test; `create_app(workflow_service=...)` now shares the injected
workflow's analysis service with a test. Remaining notes are documented limits
(short sync workflow lock/SQLite work on the event loop, real uvicorn socket
startup not exercised offline, possible server-side traceback on unexpected
500s while response bodies stay content-free) or separate configuration work
(the stale protected `.opencode/agents/reviewer.md` prompt). The user accepted
R6A locally on 2026-12-25 and the separate local application commit was
created; GitHub Actions CI has not been executed for this working tree and
nothing was pushed. The previously noted local `tools/verify_opencode.py`
6-rule failure after configuration commit `a3d2e12` remains and requires a
separate approved configuration or verifier decision. The commit `a3d2e12`
itself remains unpushed.

**R6B implementation (accepted locally 2026-12-26; dependency/build/smoke
evidence observed; final review ACCEPT WITH MINOR NOTES, notes addressed;
separate local application commit `9690144` created on top of `04f0a07`; not
pushed)** · On
2026-12-25 the local-only Next.js/TypeScript/Tailwind workflow UI was
implemented in the working tree per the user-approved design, spec and plan
([spec](superpowers/specs/2026-12-25-r6b-local-workflow-ui-design.md),
[plan](superpowers/plans/2026-12-25-r6b-local-workflow-ui.md),
[ADR-0016](adr/0016-local-web-ui.md)). It adds `web/` with Next.js App Router
screens for health/sandbox, upload/list, page provenance, index build/status,
retrieval, direct one-off analysis, workflow create/poll, analysis display,
review approve/reject and finalize; pure TypeScript `lib/` modules for loopback
API URL validation, per-request nonce CSP/security headers, typed R6A client
(CSRF header, `credentials: "omit"`, `redirect: "error"`, content-free errors),
queued/analyzing polling, bounded `localStorage` recent-run hints (IDs/question/
status only) and review/finalize gating; Node 26 no-dependency unit tests;
Vitest/Testing Library component tests; `web/pnpm-lock.yaml` (lockfile v9,
`next 15.5.31`, `react`/`react-dom 19.3.1`, `postcss 8.5.35` override,
optional `sharp` ignored); `web/pnpm-workspace.yaml` (`allowBuilds: esbuild:
true`); and Python source security tests (`tests/test_web_security.py`).
Package-content verification admits intended `web/` source, lockfile and
workspace files and rejects web build artifacts/local env files. No R6A API
change, no Next-to-API proxy, no push.

Observed on 2026-12-25 (macOS arm64, Node v26.13.1, pnpm 11.28.9): `pnpm
install --frozen-lockfile --offline` passed (`Already up to date`; lockfile
passes pnpm 11 supply-chain policies); `pnpm typecheck` passed; `pnpm test`
passed **41 Node unit + 8 Vitest/Testing Library component tests** (3 component
files); `NEXT_TELEMETRY_DISABLED=1 pnpm build` passed with the default API base
URL and dynamic routes (`/`, `/documents/[docId]`, `/workflows/[runId]`,
`/_not-found`; middleware 35 kB; no multiple-lockfile warning). HTTP loopback
smoke on `127.0.0.1:3000` observed 200 responses for `/`, document and workflow
pages with unique per-request CSP nonces, all 14–15 script tags matching and 0
nonceless, strict production CSP (`connect-src 'self'
http://127.0.0.1:8000`, no `unsafe-inline`/`unsafe-eval`), security headers, no
`x-powered-by` and `Cache-Control: no-store`. Invalid-config HTTP smoke
(`NEXT_PUBLIC_LEXGROUND_API_BASE_URL=http://example.com`, port 3001) returned
HTTP 500 `text/plain`, `Cache-Control: no-store`, CSP
`default-src 'none'; frame-ancestors 'none'` and a content-free configuration
error. Browser smoke in local Chromium used a temporary production build with
`NEXT_PUBLIC_LEXGROUND_API_BASE_URL=http://127.0.0.1:8001` and a temporary
FastAPI instance on `127.0.0.1:8001` (port 8000 was occupied by an unrelated
`omlx-server` process) with trusted synthetic `nda_01.pdf`, explicit
`LEXGROUND_ENVIRONMENT=development`, `LEXGROUND_PDF_SANDBOX_MODE=process-only`,
`nomic-embed-text:latest` and `gpt-oss:20b`; it observed health online, upload
(6 pages), provenance, lexical retrieval (2 hits), index build (`ready`, 11
chunks/points, 768 dims), semantic retrieval (5 hits), direct analysis with 1
verified citation, workflow create (202) and polling to `needs_review`,
explicit approval as `Synthetic Reviewer`, explicit finalization at
`2026-12-25 19:55:36 UTC`, bounded `localStorage` hint only, 0 scripts without
nonce, loopback-only network requests, no CSP violations/remote requests, and
console errors only favicon 404 and an earlier sandbox 503. Default Docker
sandbox returned 503 `pdf_sandbox_unavailable` because Docker is unavailable
locally; **Docker sandbox success is not claimed**. The final build was rebuilt
afterwards with the default `http://127.0.0.1:8000` base URL and re-smoke
checked over HTTP.

JS dependency licenses (`pnpm licenses list --json`/`--prod`/`--dev`): **140
unique name@version packages** total (counts corrected from the fresh R7
inventory: MIT 120, Apache-2.0 6, ISC 4, BSD-2-Clause 2, BSD-3-Clause 2,
MPL-2.0 2 dev-only `lightningcss`/`lightningcss-darwin-arm64`, 0BSD 1,
BlueOak-1.0.0 1 dev-only `graceful-fs`, CC-BY-4.0 1 `caniuse-lite`, MIT-0 1
dev-only `@csstools/color-helpers`); production after ignoring optional
`sharp`: 15 packages (MIT 10, 0BSD 1, Apache-2.0 1, BSD-3-Clause 1, ISC 1,
CC-BY-4.0 1), no LGPL/MPL/GPL. At R6B acceptance no JS license policy/NOTICE
or project license was declared; R7 resolves that decision with MIT
`LICENSE`, ADR-0017, `docs/THIRD_PARTY_NOTICES.md` and
`evals/reports/security/r7_js_licenses.json`. `pnpm audit --prod` on the final
unchanged lockfile was **user-observed in an online terminal as 0
vulnerabilities** (the agent shell has no DNS; the pre-override run had
reported 4 advisories via `next -> postcss 8.4.31`, fixed by the `postcss
8.5.35` override).

Observed final Python/repository checks: `uv run --offline pytest -q
tests/test_web_security.py` **10 passed** (17 passed with
`tests/test_package_contents.py`); `uv lock --check` passed; ruff check passed;
ruff format check **150 files already formatted**; mypy **no issues in 118
source files**; full offline pytest **457 passed, 2 deselected in 47.81s**;
secret scan **0 findings**; Python license check **70 dependencies all
allowlisted**; package-content verification **243 files, 21 synthetic PDFs**;
`git diff --check` passed; clean-install verification with `--skip-docker`
passed (243 files, synthetic ingestion and **457 passed, 2 deselected in 51.82s**;
Docker sandbox phase skipped; a full run stopped at local Docker unavailability
`pdf_sandbox_unavailable` and is not claimed passing). The initial independent
read-only review (2026-12-25) returned **CHANGES REQUIRED** (no blocker):
middleware's per-request CSP nonce was not consumed by statically rendered App
Router output; minor notes covered configuration-error behavior/wording, plan
dependency wording, explicit `@testing-library/dom`, and `/api/v1` reference
consistency. Remediation made the root layout async, reads `headers()`, marks
root layout/pages `dynamic = "force-dynamic"`, returns a plain-text config error
from middleware on invalid base URL, aligns docs, adds `@testing-library/dom`,
and asserts nonce wiring in `tests/test_web_security.py`. Targeted read-only
re-review returned **ACCEPT** for the remediation delta only. A first final
full-delta attempt on 2026-12-26 hit a provider free-usage-limit error and
produced no verdict; the retry completed with **ACCEPT WITH MINOR NOTES** (no
blockers or material defects). The minor notes were addressed: stale R6A
README heading corrected to accepted locally; home-workspace document links now
require `isDocumentId` with plain-text fallbacks and a new component test
(8 component tests total); `NEXT_PUBLIC_LEXGROUND_API_BASE_URL` build-time
inlining/rebuild requirement and fail-closed runtime mismatch behavior
documented in `web/README.md`, `README.md`, `.env.example` and
`web/.env.example`. Final gates were rerun after these changes. The reviewer
was read-only and could not execute tests/builds itself. **The user accepted
R6B locally on 2026-12-26 and the separate local application commit `9690144`
was created on top of `04f0a07`; not pushed.** Not observed at R6B acceptance:
GitHub Actions CI for R6B (protected workflow unchanged; separate approval
required), Docker PDF sandbox runtime success, tag/push/publication/deployment,
R7 (later implemented and accepted locally — see the R7 section above), and
separate configuration decisions for the stale protected
`.opencode/agents/reviewer.md` prompt and `tools/verify_opencode.py` 6-rule
failure.

**R7 portfolio release (implemented and accepted locally on 2026-12-26; final
independent review returned ACCEPT WITH MINOR NOTES and notes addressed; local
R7 application commit and annotated local `v0.1.0` tag created; not pushed,
published or deployed)** · On
2026-12-26 R7 was implemented on top of accepted R6B commit `9690144` per the
user-approved 2026-12-26 design ([spec](superpowers/specs/2026-12-26-r7-portfolio-release-design.md),
[plan](superpowers/plans/2026-12-26-r7-portfolio-release.md),
[ADR-0017](adr/0017-r7-portfolio-release.md)). R7 adds:

- MIT project `LICENSE` (`Copyright (c) 2026 LexGround contributors`) and
  PEP 639 metadata in `pyproject.toml` (`license = "MIT"`,
  `license-files = ["LICENSE"]`); `hatchling` remains intentionally unpinned as
  a documented public-release gate.
- `tools/check_js_licenses.py`, a fail-closed SPDX-style policy/checker over
  live `pnpm licenses list --json`/`--prod`: production allows MIT, ISC,
  BSD-2-Clause, BSD-3-Clause, Apache-2.0 and 0BSD, plus CC-BY-4.0 only for
  `caniuse-lite`; development-only additionally allows MIT-0, BlueOak-1.0.0
  and MPL-2.0 only for `lightningcss`/`lightningcss-*`. GPL/AGPL/LGPL/SSPL/
  EUPL/BUSL, unknown identifiers, `WITH` qualifiers, malformed/empty and
  compound expressions containing disallowed/unknown terms fail closed; optional
  `sharp` remains excluded. The checked-in inventory
  `evals/reports/security/r7_js_licenses.json` (SHA-256
  `34f59d43b5687a63410141f9af5e98e1f5dc8e060bec7d6d83e355d88a885c0c`) records
  140 unique packages (15 production, 125 development-only; MIT 120,
  Apache-2.0 6, ISC 4, BSD-2-Clause 2, BSD-3-Clause 2, MPL-2.0 2, 0BSD 1,
  BlueOak-1.0.0 1, CC-BY-4.0 1, MIT-0 1) plus lock/workspace hashes and policy.
- `docs/THIRD_PARTY_NOTICES.md` covering the MIT scope, the 15 production
  packages, `caniuse-lite` CC-BY-4.0 attribution, the dev-only exception
  packages and Python dependency notes.
- `tools/report_demo.py` and the checked-in reproducible live report
  `evals/reports/demo/r7_demo.json` (SHA-256
  `b088414540a981545eb40cebdefb9b48385b6caac9d5b2e3ae4fe4480fcfc6d8`). The
  report reuses `tools/demo.py` on synthetic `nda_01.pdf` with local
  `gpt-oss:20b`, `lexical` retrieval, question `What is the confidentiality
  period?` and reviewer `Local demo reviewer`. It records the dirty R7 tree
  over `9690144`, run
  `run_048e41cd43de4255a76a2600928f4174`/draft
  `2ccbad9759b3bcef3e6527f931424a504265809e6cff710b8af8bbe46eb8628f`,
  statuses `needs_review` → `approved` → `finalized`, pre-approval finalize
  `exit_code: 1` / `approval_required`, model digest
  `f38aa0c53da5f8c49d08c43a99df24ff53167fe68e24664a7777288e7656fdfe`,
  Ollama `0.40.25`, prompt `r3-analysis-v1`, 1 answered claim, 0 rejected
  claims and 1 deterministically verified citation (page 5,
  `normalized_match`, `review_required`), with explicit
  `process-only`/`docker_sandbox_runtime_observed: false` limitations. The
  report was regenerated after hardening sandbox mode/runtime/limitation
  validation symmetry in `tools/report_demo.py` (final-review minor note 2).
- Package-verifier allowances for top-level `LICENSE` and report kind `demo`;
  offline tests pinning report hashes, policies, tamper rejection, notice
  coverage, current input hashes, the current source fingerprint and a
  hermetic fake-runner report build.

Observed locally on 2026-12-26 (macOS arm64; final rerun results are recorded
in `docs/ACCEPTANCE.md` R7):

| Command | Observed result |
|---|---|
| `uv lock --check` | Passed (`Resolved 73 packages in 2ms`) |
| `uv run --offline ruff check .` / `ruff format --check .` | Passed; 158 files formatted |
| `uv run --offline mypy` | Passed; no issues in 122 source files |
| `uv run --offline pytest -q -m "not llm and not e2e and not slow"` | **477 passed, 2 deselected in 44.01s** (post-remediation rerun) |
| `uv run --offline python tools/scan_secrets.py` | Passed: 0 findings |
| `uv run --offline python tools/check_licenses.py` | Passed: 70 dependencies, all allowlisted |
| `uv run --offline python -m tools.verify_package_contents` | Passed: 254 files, 21 synthetic PDFs, all 3 datasets byte-identical |
| `uv run --offline python tools/check_js_licenses.py --verify-report` / live check | Passed: 140 packages (15 production, 125 development-only), all allowed |
| `pnpm install --frozen-lockfile --offline` / `pnpm typecheck` / `pnpm test` / `NEXT_TELEMETRY_DISABLED=1 pnpm build` | Passed: Already up to date (pnpm 11.28.9, 45ms); 41 Node unit + 8 Vitest component tests; Next.js 15.5.31 dynamic routes (`/`, `/documents/[docId]`, `/workflows/[runId]`, `/_not-found`), middleware 35 kB |
| `gitleaks dir <candidate snapshot> --config .gitleaks.toml --no-banner --redact=100` | `no leaks found`; `.gitleaks.toml` adds the exact source-manifest entry allowlist for `evals/reports/demo/r7_demo.json` |
| `uv run --offline python -m tools.verify_clean_install --offline-sync --skip-docker --model gpt-oss:20b --verbose` | Passed: 254 files/21 PDFs; offline sync installed 71 packages; config-check and ingest (`doc_1aa4349a...041b06`, 6 pages) passed; demo `run_e43735204dce44b88f0d136797bec4d9` (draft `3968122d...1642`) finalized with pre-approval block; offline tests **477 passed, 2 deselected in 47.56s**; sandbox phase skipped |
| `LEXGROUND_PDF_SANDBOX_MODE=process-only ./lexground demo --model gpt-oss:20b` | Passed 5/5 steps: finalized `run_fe6d7224c36f4dd9b0bdba115b08135b`, draft `d0fd4135...a241df`, `pre_approval_finalize_blocked: true` (explicit trusted-synthetic process-only mode) |

An earlier clean-install rerun exposed a test-only assumption in
`tests/test_report_demo.py`: the hermetic build test invoked git metadata in
the fresh copy without `.git`. The test injects deterministic git state and
adds a `_git_state` fail-closed test (`test_git_state_fails_closed_without_git_metadata`).
After the final-review minor notes, `tools/report_demo.py` sandbox validation
was hardened and the live report was regenerated; the full suite now asserts
the checked-in report's stored `source_fingerprint` equals
`tools.eval_analysis.source_fingerprint()` for the current tree (passed). Full
details and unobserved items are recorded in `docs/ACCEPTANCE.md` R7.

Not observed / open at R7 acceptance checkpoint: push, publication or
deployment; default Docker PDF sandbox runtime success (Docker socket
unavailable locally; explicit
trusted-synthetic `process-only` mode used); GitHub Actions CI for R6A/R6B/R7
(protected workflow unchanged); `pnpm audit --prod` by the agent (user-observed
0 vulnerabilities on the final unchanged lockfile, agent shell has no DNS);
`hatchling` pin; stale protected `.opencode/agents/reviewer.md` prompt and
`tools/verify_opencode.py` 6-rule failure. (Final independent read-only review
returned ACCEPT WITH MINOR NOTES and notes were addressed; the reviewer could
not execute shell/tests/builds.)

**Accepted base** · R0 `3cb8102`, R1 `4cb0f65`, approved OpenCode configuration
`d26a82f`, conditionally accepted R2 `0dd738b`, accepted R3 `87fcbee`, accepted
R4 `76a042d`, and the accepted first R5 hardening pass `43c2afe`. Remote GitHub
Actions CI passed on the temporary R5 pre-acceptance commit `a747405` (run
`51142826446`). R5 was accepted locally on 2026-12-22; final
evidence/documentation commit `7132c9b` was created and pushed to private
`origin/main`. Run `51150746026` on `7132c9b` failed only the security-audit job
on a newly published dev-only `pypdf` advisory; the post-acceptance patch
commit `49650a8` was created and pushed, and CI run `51154102184` on `49650a8`
completed success for all three jobs.

## Repository

- Path: repository root (developer-specific local path omitted in the portfolio snapshot).
- Post-acceptance patch: commit `49650a86a2b0df30be502bee5839209d45e05e13` (dev-only `pypdf` security fix; GitHub Actions run `51154102184` passed all three jobs).
- Git state: follow-up evidence/documentation commit `e214b67` records observed CI run `51154102184` and was pushed to private `origin/main`; GitHub Actions run `51158782108` on `e214b67` completed success for all three jobs. The `opencode.jsonc` push guardrail was narrowed at the user's direction on 2026-12-22 (only exactly `git push origin main` is allowed; other push forms, `git remote add *` and `git remote set-url *` are denied) and is recorded as a separate local configuration commit `a3d2e12` with ADR-0007 addendum 2026-12-22 (not pushed). Verified with the `tools/verify_opencode.py` checks against a private `--standalone` server (113 effective build permission rules, 105 project permissions, 73 project policies); the background OpenCode service still served the pre-change configuration and must be restarted for the new rules to apply. After `a3d2e12`, a local `uv run --offline python tools/verify_opencode.py` reported 6 ineffective rules; this remains a separate approved configuration/verifier decision. Local application commit `04f0a07` records R6A acceptance. The R6B UI source, lockfile/workspace, tests and documentation changes were committed as a separate local application commit `9690144` on top of `04f0a07` after the user accepted R6B locally on 2026-12-26; dependency install, typecheck, component tests, production build, loopback HTTP/browser smoke and security gates were observed on 2026-12-25 and the final independent read-only review returned ACCEPT WITH MINOR NOTES (notes addressed) on 2026-12-26. The R6B commit is not pushed. R7 was accepted locally on 2026-12-26 after final independent read-only review returned ACCEPT WITH MINOR NOTES (notes addressed); the separate local R7 application commit and annotated local `v0.1.0` tag were created on top of `9690144` and are not pushed. No publication or deployment is authorized.

## Verified environment

| Component | Verified value |
|---|---|
| OS / hardware | macOS 27.2.1, arm64, Apple M3 Max, 16 cores, 128 GB RAM |
| OpenCode | v2.5.1 |
| uv | 0.14.0 (Homebrew 2026-12-17 aarch64-apple-darwin) |
| Python (repo venv) | CPython 3.13.14 (uv-managed), `.venv` |
| System Python (not modified) | 3.13.18 (mise) |
| Ollama | 0.40.22, loopback `127.0.0.1:11434`; used in R2 for embeddings and opt-in local analysis/demo |
| Node.js / pnpm (R6B web tooling) | Node v26.13.1; pnpm 11.28.9 |
| Web dependency candidate (R6B working tree) | `web/pnpm-lock.yaml` v9 resolves `next 15.5.31`, `react`/`react-dom 19.3.1`, `postcss 8.5.35` (override), ignores optional `sharp`; 15 production unique packages, 140 total license entries; R7 policy declared in ADR-0017 (`tools/check_js_licenses.py`, `docs/THIRD_PARTY_NOTICES.md`) |
| Local embedding candidate (measured in R2, not a declared default) | `nomic-embed-text:latest`, digest `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`, 768 dimensions |
| Other local model candidates (not defaults, no downloads) | `gpt-oss:20b` (f38aa0c53da5), `glm-4.7-flash:q4_K_M` (4475827791a2) |

## Resolved dependencies

`pyproject.toml` and `uv.lock` currently resolve **73 packages**; `tools/check_licenses.py` covers **70 dependencies**, all allowlisted (the difference includes the project package and platform-specific lock entries). R1 added runtime `pypdfium2` and dev-only `pypdf` (historical R1 version `6.21.4`; the post-acceptance security patch updated the dev constraint to `pypdf>=7.2,<8` and the lock to `7.3.1`); R2 added runtime `httpx 0.29.0` and `qdrant-client 1.20.1`; R4 added runtime `aiosqlite 0.22.1`, `langgraph 1.3.5`, `langgraph-checkpoint-sqlite 3.2.0` and `langsmith 0.18.0` plus their transitive packages; R6A added runtime `fastapi 0.168.4`, `starlette 1.11.2`, `uvicorn 0.58.0` and `python-multipart 0.0.37` plus their transitive packages. `sqlite-vec` arrives transitively via `langgraph-checkpoint-sqlite` and is not used as the application vector store; embedded Qdrant remains primary. The R5 candidate qualifies `pypdfium2 5.16.0` (bundled PDFium `161.0.8216.0@sourcebuild-toolchained`) and pins the PDF worker's six dependencies via the same lock. The earlier R1/R2 dependency inventory and command baseline are preserved in the historical sections below.

Licenses: all **70 dependencies** pass the strict expression/allowlist checker (`tools/check_licenses.py`). Exact reviewed overrides remain for legacy metadata (`pypdfium2`, `distro`, `sqlite-vec`, `hyperframe 6.1.0`) and the user-approved version-and-expression-specific exception for `meteorjson 3.13.0` (ADR-0012). `certifi 2026.11.20` (MPL-2.0) is a **user-approved narrow exception** as a mandatory transitive runtime dependency; `pathspec 1.1.1` (dev-only, mypy) is the only other accepted MPL-2.0 package. GPL/AGPL/LGPL/SSPL/EUPL/BUSL fail closed. The build backend (`hatchling`) is fetched by uv's isolated build environment from `pyproject.toml` and is **not** in `uv.lock` or covered by the license tool; it is unpinned and must be pinned before a public release. Project licence is declared as MIT in top-level `LICENSE` (`Copyright (c) 2026 LexGround contributors`) with PEP 639 metadata in `pyproject.toml` (`license = "MIT"`, `license-files = ["LICENSE"]`); declaring it is not publication authorization.

R6B/R7 add a separate JS dependency graph in `web/pnpm-lock.yaml` (not covered by the Python license checker): production resolves 15 unique packages after ignoring optional `sharp`, with only `caniuse-lite` (CC-BY-4.0 data, attributed in `docs/THIRD_PARTY_NOTICES.md`) outside the permissive production allowlist; dev-only exceptions are MIT-0 (`@csstools/color-helpers`), BlueOak-1.0.0 (`graceful-fs`) and MPL-2.0 (`lightningcss`/`lightningcss-darwin-arm64`). No GPL/AGPL/LGPL appears; R7's fail-closed policy and live/checked-in inventory are in ADR-0017, `tools/check_js_licenses.py` and `evals/reports/security/r7_js_licenses.json`.

## Historical R1/R2 command baseline (macOS arm64, 2026-12-18 to 2026-12-20)

This table records the R1/R2-era inspection snapshot (37 resolved packages, 243 tests). It is preserved for provenance; the current candidate state, evidence and 2026-12-22 results are in the sections below.

| Command | Observed result |
|---|---|
| `uv lock --check` | `Resolved 37 packages in 4ms` (lockfile current) |
| `uv sync --locked` | `Resolved 37 packages in 4ms`; `Checked 36 packages in 1ms` (36 installed distributions) |
| `uv run lexground --help` | Usage printed including `config-check`, `ingest`, `index`, `index-status` and `retrieve`; exit 0 |
| `uv run lexground --version` | `lexground 0.1.0` |
| `uv run lexground config-check` | `configuration ok: environment=development data_dir=data ollama_host=http://127.0.0.1:11434 max_pdf_bytes=20971520 max_pdf_pages=300` |
| `LEXGROUND_ENVIRONMENT=invalid uv run lexground config-check` | Exit 2; stdout empty; plain-text `invalid configuration: 1 validation error for Settings ...` on stderr (R0 behavior preserved) |
| `LEXGROUND_DATA_DIR=<tmp> uv run lexground ingest evals/datasets/corpus_v1/pdfs/nda_01.pdf` | Exit 0; JSON with `doc_id=doc_1aa4349a...b06`, `sha256=1aa4349a...b06` (matches `shasum -a 256`), `page_count=6`, `parser={name:pypdfium2, version:5.15.2, pdfium_version:159.0.8149.0@sourcebuild-toolchained}`, metadata and 6 pages with `char_start`/`char_end` satisfying `text[start:end] == page.text`; stored `documents/<sha>.pdf` bytes equal input |
| Duplicate CLI ingest of same PDF (subprocess comparison) | `duplicate_identical: True`; SQLite rows 1 document / 6 pages; stored file SHA-256 matches; modes: data `0700`, documents `0700`, SQLite `0600`, stored PDF `0600` |
| CLI ingestion errors (subprocess/tests) | Exit 1; stdout empty for a single failing input; stderr single-line structured JSON `{"error":{"code":"...","message":"..."}}`; missing → `file_not_found`; zero-byte → `zero_byte`; non-PDF with `.pdf` → `unsupported_type`; `.txt` → `unsupported_type`; malformed → `malformed_pdf`; wrapper-free; no traceback/path/document text |
| CLI mixed multiple inputs (test) | Exit 1; successful input still emits JSON to stdout and failed input emits structured JSON error to stderr |
| CLI invalid configuration on `ingest` (subprocess/test) | Exit 2; stdout empty; stderr single-line `{"error":{"code":"invalid_configuration","message":"Invalid LexGround configuration."}}` with no Pydantic details; data directory not created |
| CLI usage errors (`ingest` without path, unknown command; subprocess test) | Exit 2; stdout empty; argparse usage error on stderr; no traceback |
| `uv run python tools/gen_corpus.py --seed 42 --version corpus_v1 --output <tmp>` | Generated 12 synthetic contracts; explicit regeneration byte-identical to checked-in dataset (13 files: 12 PDFs + manifest); manifest SHA-256 `180cf5e97a88c0eea72607bacaf5942d397e77f191590f4ed6e5942dba80df03` |
| `uv run python tools/gen_golden.py --output <tmp>` | Wrote 5 golden PDFs + `labels.json`; explicit regeneration byte-identical to checked-in dataset (6 files); labels SHA-256 `7ad52095958a3c93a22fba0857cbd93b0a92a0cf09e6cf333a65b24657332a21` |
| `uv run python tools/eval_ingest.py` | R1 frozen report (not regenerated in R2): `17 documents, 123 pages; discrepancies=0 issues=0 all_checks_passed=True`; report SHA-256 `dc19f175ac2fbf825ea2a0ee0fd5d2084e1eaf14a3dcffe2b344d562de7245cd`; base commit `3cb8102d...`, `git_dirty=true`; source fingerprint `278f807e3d832c4d0dbb048eeb085f2fc268b26bbe0d1c00e8dec86f37b4f0fb` over 33 files. `tests/test_eval_ingest.py` pins the historical report/datasets rather than regenerating it with R2 code. |
| `LEXGROUND_DATA_DIR=<tmp> LEXGROUND_EMBEDDING_MODEL=nomic-embed-text:latest LEXGROUND_EMBEDDING_DOCUMENT_PREFIX='search_document: ' LEXGROUND_EMBEDDING_QUERY_PREFIX='search_query: ' uv run lexground index doc_1aa4349a...b06` | Exit 0; JSON `state=ready`, `ready=true`, `chunk_count=11`, `point_count=11`, `embedding_model=nomic-embed-text:latest`, `model_digest=0a109f422b47e3a30...e59f`, `dimensions=768`, `chunker_version=page-window-v1`, chunk/embedding config fingerprints `1021d76e...17cb` / `45d09e97...fc23`, `last_error_code=null` |
| `... uv run lexground index-status doc_1aa4349a...b06` | Exit 0; same structured `IndexStatus` JSON (`ready`, 11 chunks/points, model/digest/dimensions/config fingerprints) |
| `... uv run lexground retrieve doc_1aa4349a...b06 --query "How long do confidentiality obligations last?" --top-k 3` | Exit 0; `method=semantic`, `top_k=3`, `score_kind=cosine_similarity`, query SHA-256, model/digest; 3 hits with rank/score/chunk_id/doc_id/page_no/page+document offsets/sha256/text; top hit page 5 (term/survival clause) score 0.8100 |
| `LEXGROUND_DATA_DIR=<tmp> uv run lexground retrieve doc_1aa4349a...b06 --query "How long do confidentiality obligations last?" --top-k 3 --method lexical` | Exit 0 without model/Qdrant; `method=lexical`, `score_kind=bm25_negated`, `embedding_model=null`, `model_digest=null`; 2 matching hits with rank/score/provenance fields; top hit page 3 score 2.7426 |
| `uv run python tools/eval_retrieval.py --corpus evals/datasets/corpus_v1 --golden evals/datasets/golden --queries-dir evals/queries --splits dev,held_out --methods lexical,semantic --top-k 10 --chunk-max-chars 500 --chunk-overlap-chars 80 --ollama-host http://127.0.0.1:11434 --embedding-batch-size 16 --embedding-timeout-seconds 30.0 --embedding-model nomic-embed-text:latest --document-prefix 'search_document: ' --query-prefix 'search_query: ' --output evals/reports/retrieval/r2_retrieval.json` | `all_requested_checks_passed=True`; 73 answerable queries (37 dev / 36 held-out) + 7 unanswerable; lexical combined R@5 0.9932 / MRR@10 0.9726 / nDCG@10 0.9699; semantic combined R@5 1.0000 / MRR@10 0.9863 / nDCG@10 0.9840; 0 cross-doc leaks, 0 provenance failures, 0 duplicate points; report SHA-256 `037b5f9874e90266956f123f6485b94ce8bf8bea811002ad7efdbe5939c51728`; source fingerprint `fe9bc220a244b11317199670b576a91779b8d96e62350b1b5bef84e594019a03` over 43 files; base commit `d26a82f...`, `git_dirty=true` |
| `uv run pytest -q` | **243 passed in 11.29s** (final run after review-note remediation) |
| `uv run pytest -q -m "not llm and not e2e and not slow"` | **243 passed in 11.24s** (CI marker filter) |
| `uv run pytest -q tests/test_eval_ingest.py tests/test_pdf_ingestion.py tests/test_storage.py tests/test_cli_ingest.py tests/test_corpus_golden.py` | **57 passed in 7.56s** (R1 ingestion regression subset incl. frozen report/dataset checks) |
| `uv run ruff check .` | `All checks passed!` |
| `uv run ruff format --check .` | `73 files already formatted` (Ruff visits repository files including Markdown) |
| `uv run mypy` | `Success: no issues found in 53 source files` (strict; src/tests/tools) |
| `uv run python tools/scan_secrets.py` | `secret scan passed: 0 findings` |
| `gitleaks dir . --no-banner --redact` | `no leaks found` (gitleaks 8.30.1; scanned ~1.97 MB) |
| `uv run python tools/check_licenses.py` | `license check passed: 35 dependencies, all allowlisted` |
| `uv run python tools/verify_opencode.py` | Passed: `build effective permission rules: 110`; `global allow-all index: 0`; `sampled project denies after allow-all: 3/3`; project config loaded; `project permission rules loaded: 102`; `project policies loaded: 70`; `reviewer subagent loaded: yes` |

## R1 implementation summary

- **Models (`src/lexground/models.py`):** `ErrorCode` (11 codes), `IngestError`, `ErrorDetail`, `ErrorResponse`, `ParserInfo`, `DocumentMetadata`, `Page`, `IngestedDocument`; model validators enforce sequential 1-based pages, page count, `text == "\n".join(page.text...)` and bounded document-relative offsets (`0 <= char_start <= char_end <= len(text)`) with `text[char_start:char_end] == page.text`.
- **PDF validation/extraction (`src/lexground/pdf.py`):** validation order and structured codes; `%PDF-` byte-0 check; normalization rules (only LF line breaks preserved; other whitespace including U+2028/U+2029 collapsed); metadata/filename sanitization; `pypdfium2` page text extraction without rendering; encryption rejection via security handler revision; all-empty document rejection; partially empty pages retained; document-relative end-exclusive offsets.
- **Storage (`src/lexground/storage.py`):** SQLite `documents`/`pages` with WAL, foreign keys per connection, `user_version=1`, uniqueness/CHECK constraints; transactional insert; generated `<sha256>.pdf` storage with `0700` dirs/`0600` files, no-overwrite hard-link writes, symlink/path-escape containment, rollback cleanup, idempotent re-ingestion by SHA-256 and hash verification of existing stored files; DB load round-trips persisted `parser_name`/versions and re-validates typed model invariants (corrupted rows fail closed as `storage_error`).
- **Service/CLI (`src/lexground/service.py`, `cli.py`, `config.py`):** `LexGroundService.ingest_file`/`get_document`; `lexground ingest <pdf>...` emits one JSON object per successful file on stdout (exit 0), structured JSON errors on stderr for ingestion failures (exit 1), structured JSON `invalid_configuration` on stderr for invalid config (exit 2); argparse usage errors exit 2; `config-check` retains plain-text invalid-configuration diagnostic with exit 2; `LEXGROUND_MAX_PDF_BYTES` default `20 * 1024 * 1024`, `LEXGROUND_MAX_PDF_PAGES` default `300` (both `gt=0`).
- **Fixtures/tools:** `tools/pdf_writer.py` deterministic ASCII PDF writer; `tools/gen_corpus.py` (12 contracts, 93 pages, JSON manifest with doc_id/SHA-256/pages/clause spans/metadata/conventions; MSA-02/03 twin non-party options); `tools/gen_golden.py` (5 hand-authored 6-page PDFs, 30 pages, labels from authored strings); checked-in datasets under `evals/datasets/corpus_v1/` and `evals/datasets/golden/`; `tools/eval_ingest.py` and `evals/reports/ingestion/r1_ingest.json` (actual command arguments and deterministic source fingerprint/manifest).
- **Tests (113 offline):** `tests/test_pdf_ingestion.py` (validation/normalization including U+2028/U+2029/offsets including out-of-bounds model rejection/metadata/encryption/malformed/page cap/all-empty/active content), `tests/test_storage.py` (schema/FK/constraints/perms/provenance/idempotency/rollback/no-overwrite/corruption/tampered parser_name/symlink+traversal containment/filename sanitization), `tests/test_cli_ingest.py` (JSON/error envelopes/exit 0/1/2/multiple files/subprocess entry point/path escape/invalid config/usage errors), `tests/test_corpus_golden.py` (manifest/labels structure, byte-identical regeneration, seed/version handling, both-parser agreement), `tests/test_eval_ingest.py` (report contents, actual command arguments, checked-in consistency including current source fingerprint, source fingerprint exclusions/tamper detection), plus updated config/service/license tests.
- **Documentation:** ADR-0009 (CLI exit/stream/error contract, ingestion conventions, source fingerprint algorithm/exclusions, offsets, storage transaction, fixtures, limitations); updated ARCHITECTURE, ACCEPTANCE, EVALUATION, THREAT_MODEL, IMPLEMENTATION_PLAN, PRD, README, AGENTS, PROJECT_STATE. OpenCode configuration documentation is handled separately from this R1 application commit.

## R1 final acceptance remediation (R1-01–R1-03)

- **R1-01 CLI contract:** documented exit codes, stdout/stderr separation, JSON vs plain-text diagnostics and argparse behavior consistently in `cli.py` docstring, ADR-0009 §1, README, ACCEPTANCE and tests. Correct existing behavior was preserved (no behavior change for behavior that already met the contract); tests now cover success exit 0, ingestion failures exit 1 with valid JSON errors, invalid `ingest` configuration exit 2 with JSON error, `config-check` invalid configuration exit 2 with plain-text diagnostic, missing/unknown command usage exit 2, and mixed multi-file output streams.
- **R1-02 evaluation provenance:** `tools/eval_ingest.py` computes a deterministic SHA-256 `source_fingerprint` over 33 included files (all `src/lexground/**/*.py`, `pyproject.toml`, `uv.lock`, the four evaluation/fixture scripts, and all corpus/golden dataset files) ordered by ascending relative POSIX path, recording the algorithm, ordering, include rules, exclude rules and complete sorted manifest (`path`, `sha256`, `size_bytes`). The generated report, Git metadata, local env/secrets, runtime databases/caches, OpenCode config and docs/tests/CI are excluded. The report retains truthful pre-commit provenance (`git_commit=3cb8102d...`, `git_dirty=true`); tests verify the checked-in report matches current source inputs and detect changed/tampered inputs.
- **R1-03 OpenCode configuration:** The approved project-scoped shell policy was retained and verified read-only. Private workstation configuration is omitted from this public snapshot.

## R1 security verification results

- PDF validation rejects wrong extension, non-PDF content, zero-byte, oversized, encrypted, malformed, page-cap-exceeded and all-empty PDFs with structured codes; error messages contain no absolute path, raw bytes or document text; CLI errors are single-line JSON without traceback.
- Active content test builds a PDF with an open-action JavaScript entry and embedded attachment via test-only `pypdf`; extraction returns only page text and never JS/attachment content.
- Storage escapes tested: symlinked `documents/` directory outside data dir (`path_escape` before DB/file writes), symlinked generated file escaping storage dir (`path_escape`), traversal-like generated names (`path_escape`); original filename with backslash sanitized to metadata only, stored filename always `<sha256>.pdf`.
- Transactional failure test injects a DB insert error after file creation: rows rolled back, newly created PDF removed, no temp files remain; existing tampered stored file preserved and ingestion fails `storage_error`; corrupted DB record (page_count mismatch or tampered `parser_name`) fails closed on read; existing DB integrity/tamper tests unchanged.
- Permissions verified: data dir `0700`, `documents/` `0700`, `lexground.sqlite3` `0600`, stored PDFs `0600`; `PRAGMA integrity_check=ok`, `journal_mode=wal`; FK enforcement enabled per store connection.
- Secret scan: 0 findings; gitleaks: no leaks; no `.env` or credentials; only synthetic documents.
- **OpenCode configuration note (approved R1-03):** Direct tool denies and shell pattern rules are best-effort development guardrails, not a sandbox. The approved project configuration is preserved; developer-specific observations are omitted.

## R2 implementation summary

- **Chunking (`src/lexground/chunking.py`, `retrieval_models.py`):** deterministic `page-window-v1` chunker with configurable maximum size/overlap (defaults 500/80; validated `1 <= max <= 4000`, `0 <= overlap < max`); chunks never cross page boundaries and empty pages produce none; preserves normalized text, `doc_id`, 1-based page number, document-relative and page-relative offsets, SHA-256 and deterministic stable IDs incorporating document, position and algorithm version; `validate_chunks_for_document` recomputes expected chunks and compares every field; chunk config fingerprint `1021d76e90b3813c46607651375c67c0916ad8699579083159b0a992f63617cb`.
- **Embeddings (`src/lexground/embeddings.py`):** typed provider interface with a direct loopback-only Ollama `/api/embed` HTTP adapter via `httpx`; cloud-tagged models rejected; proxy/redirect/cloud routing disabled; explicit connect/read/write/pool timeouts; bounded batches (default 16, 1–256); `truncate=false`; validates response count, dimensions, finite numeric values and non-empty results; captures model tag/digest/dimensions/options/prefixes; embedding config fingerprint `45d09e974815a1df71ffab0f217dff77874528dac807d1412cad5cf75fbdfc23`; structured errors; no document/embedding payload logging.
- **Index (`src/lexground/index/vector_index.py`, `qdrant.py`, `lifecycle.py`):** minimal `VectorIndex` protocol; `QdrantLocalVectorIndex` persistent embedded Qdrant with cosine configuration, deterministic UUIDv5 point IDs (`uuid5(NAMESPACE_URL, "lexground:<chunk_id>")`), minimal payload metadata, collection/model/chunk-config validation, local lock, resource close and permission hardening; SQLite schema v2 adds `chunks`, FTS5 `chunk_fts` (`unicode61`), `index_state`, singleton `vector_index_meta` and append-only `security_events` (update/delete triggers abort) with v1→v2 migration; reconciliation marks stale `indexing` as `failed` (`index_interrupted`), verifies ready documents against metadata/config/recomputed chunks/FTS rows/point-ID sets, marks incomplete/corrupt/stale/config-mismatch documents failed, and makes failed/partial indexes unavailable; `--rebuild` resets the shared collection/index metadata and rebuilds.
- **Retrieval (`src/lexground/retrieve.py`):** semantic retrieval reconciles under lock, verifies embedding/chunk configuration against index metadata, embeds the query with the configured query prefix, queries all document points for exact deterministic tie-breaking `(-score, page_no, page_char_start, chunk_id)`, validates payload schema/point UUID/scope/allowlist against SQLite chunks and truncates to top-k; lexical retrieval uses SQLite FTS5 BM25 with the same document scope, tie-break and on-demand chunk validation and works without Ollama/Qdrant; scores are documented as cosine similarity / negated BM25, not probabilities; scope/provenance violations record append-only security events (`retrieval_scope_violation`, `retrieval_provenance_failure`) and fail closed.
- **Service/CLI/config (`src/lexground/service.py`, `cli.py`, `config.py`):** `LexGroundService.index_document`, `index_status`, `retrieve`; CLI `lexground index <document-id>`, `lexground index-status <document-id>`, `lexground retrieve <document-id> --query <query> --top-k 5 [--method lexical|semantic] [--rebuild]` preserving R1 JSON/stdout/stderr/exit conventions (runtime errors exit 1 with single-line structured JSON; invalid configuration exit 2); `LEXGROUND_EMBEDDING_MODEL` has no default and must be configured explicitly; document/query prefixes default empty and are recorded; batch/timeout/chunk settings validated.
- **Fixtures/tools:** `tools/gen_retrieval_queries.py` deterministically generates checked-in `evals/queries/retrieval_v1.jsonl` (80 queries), `retrieval_v1_qrels.jsonl` (136 qrels) and `retrieval_v1_manifest.json` (counts/splits/hashes/limitations); `tools/retrieval_metrics.py` implements pure metrics; `tools/eval_retrieval.py` runs isolated lexical/semantic evaluation, independent provenance/scope audit, repeated-index verification, source fingerprinting and report generation.
- **Tests (net +130; 243 offline total):** new `tests/retrieval_test_utils.py`, `test_chunking.py`, `test_embeddings.py`, `test_storage_r2.py`, `test_qdrant_index.py`, `test_config_r2.py`, `test_retrieval_models.py`, `test_service_indexing.py`, `test_service_retrieval.py`, `test_cli_r2.py`, `test_retrieval_metrics.py`, `test_eval_retrieval.py`, plus updates to license and frozen-R1-report tests; real embedded Qdrant adapter exercised in offline integration tests; no live Ollama tests were required for the default offline suite; checked-in R2 report fingerprint/lock/base-commit pinning test added after review.
- **Documentation:** ADR-0010 (`docs/adr/0010-r2-retrieval-conventions.md`), updated `docs/EVALUATION.md` §2, `docs/ARCHITECTURE.md`, `docs/THREAT_MODEL.md`, `docs/IMPLEMENTATION_PLAN.md`, `README.md`, `.env.example`, `docs/ACCEPTANCE.md` and this file.

## R2 security and isolation verification results

- Embedding endpoint must be loopback; cloud-tagged models and non-loopback hosts rejected; proxy/redirect routing disabled; request timeouts explicit; `truncate=false`; response count/dimension/finite checks reject malformed or silently truncated embeddings.
- Document isolation tested with twin fixtures (`msa_02` dev / `msa_03` held-out) and injected cross-document scope/provenance violations: retrieval fails closed, records security events, and leaks zero chunks across all 80 queries (638 lexical / 708 semantic returned hits audited independently; 0 cross-doc leaks, 0 provenance failures, 0 duplicate hits, 0 response-contract failures).
- Corrupt/missing/stale Qdrant storage, partial point sets, extra points, missing collection, config mismatch, lock conflicts and interrupted indexing are detected and fail closed; recovery/reconciliation tests cover failures between Qdrant writes and SQLite completion and persistence across restart.
- Index metadata contains no document text; error messages contain no document/query text; local index/SQLite paths and permissions hardened and runtime data excluded by `.gitignore`; synthetic documents only; no external transmission, paid APIs, secrets or model downloads; `opencode.jsonc` and `.opencode/**` untouched; secret scan 0 findings and gitleaks no leaks.

## R2 evaluation and measured baseline

- **Report:** `evals/reports/retrieval/r2_retrieval.json`, SHA-256 `037b5f9874e90266956f123f6485b94ce8bf8bea811002ad7efdbe5939c51728`; generated 2026-12-19; base commit `d26a82f96fc50efc1a53d59f78c3b4c441a838c3` with `git_dirty=true`; source fingerprint `fe9bc220a244b11317199670b576a91779b8d96e62350b1b5bef84e594019a03` over 43 files; lockfile SHA-256 `37a1069c4d1606c360076821979025fe7b242dc1fe37898096a7d90e55962967`; `all_requested_checks_passed=true`.
- **Dataset:** `retrieval_v1` 80 queries (40 dev / 40 held_out; 73 answerable, 7 unanswerable), 136 qrels (82 grade 2, 9 grade 1, 45 grade 0), document-disjoint split separating MSA twins; labels are R1 page-relative clause spans independent of chunk boundaries; single authored pass, limitations documented.
- **Answerable combined (73 queries / 82 targets):** lexical R@1 0.8973, R@3 0.9932, R@5 0.9932, R@10 1.0000, MRR@10 0.9726, nDCG@10 0.9699, page-hit@5 0.9932; semantic R@1 0.9178, R@3 1.0000, R@5 1.0000, R@10 1.0000, MRR@10 0.9863, nDCG@10 0.9840, page-hit@5 1.0000.
- **Dev (37):** lexical R@1 0.8784 / MRR 0.9459 / nDCG 0.9524; semantic R@1 0.9595 / MRR 1.0000 / nDCG 0.9909 (both R@3/5/10 = 1.0, page-hit@5 = 1.0). **Held-out (36):** lexical R@1 0.9167, R@3 0.9861, R@5 0.9861, R@10 1.0, MRR 1.0000, nDCG 0.9878, page-hit 0.9861; semantic R@1 0.8750, R@3/5/10 1.0, MRR 0.9722, nDCG 0.9768, page-hit 1.0. Held-out was run once after configuration freeze; observed differences are descriptive only.
- **Unanswerable (7, no qrels):** lexical 39 returned hits (mean 5.57), semantic 50 (mean 7.14); descriptive only, no abstention claim.
- **Indexing/latency/storage:** 17/17 documents ready, 187 points, 768 dimensions match, 0 duplicate point errors, 0 point-set mismatches, repeated indexing counts identical; first build 4.528 s, repeat 5.105 s; lexical mean latency 0.00285 s / p95 0.00335 s, SQLite 630,784 bytes; semantic mean 0.11948 s / p95 0.13408 s, SQLite 729,088 + Qdrant 1,561,178 bytes = 2,290,266 bytes. Single-machine observations, not a tuned performance benchmark.
- **Limitations:** small synthetic corpus, shared templates, single annotation pass, no hybrid/reranking/abstention, only `nomic-embed-text:latest` measured, no production threshold declared, remote CI was not executed at R2 acceptance (later R5 run `51142826446` passed).

## CI status

- **Local checks:** all evidence above was executed and observed locally on macOS arm64 against the locked `.venv`; those are not GitHub Actions runs.
- **Remote CI executed for R5 verification:** the temporary pre-acceptance commit `a747405` was pushed to the private GitHub repository on 2026-12-22. GitHub Actions run `51142826446` completed with conclusion `success`; jobs `Quality gate (offline)`, `Security audit (OSV, network)`, and `Native Linux x86-64 PDF sandbox verification` all completed `success`. The native job JSON reported `status: passed` with `sandbox_test.passed: 1` and `skipped: 0`.
- **Remote CI on final R5 commit:** GitHub Actions run `51150746026` on `7132c9b` completed with conclusion `failure`: `Quality gate (offline)` success, `Native Linux x86-64 PDF sandbox verification` success, `Security audit (OSV, network)` failure at `Audit locked Python dependencies` (new OSV advisory `GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312` in dev-only `pypdf 6.21.4`, published `2026-12-22T18:45:44Z`, fixed in `7.2.0`). The post-acceptance patch commit `49650a8` (`pypdf 7.3.1`) resolved it: GitHub Actions run `51154102184` on `49650a8` completed with conclusion `success` for all three jobs; native JSON reported `status: passed`, `sandbox_test.passed: 1`, `skipped: 0`, Linux `x86_64`, Docker `29.4.2`, ready preflight, image architecture `amd64`, and image lock SHA-256 `fe2b0e7c...29ad` matching `uv.lock`.
- **CI workflow:** `.github/workflows/ci.yml` pins `uv 0.14.0`, runs the offline quality gate, a separate `security-audit` job (OSV dependency audit, lock-labelled PDF worker build, `tools.audit_pdf_base --baseline`), and `native-linux-verify` (`tools.verify_r5_native_linux`). `actionlint` passed. Earlier R0–R4 acceptance states did not have GitHub Actions runs; the R5 run above is the first observed remote CI execution.

## Independent review history

### R0 (closed)

- **Review 1** (general subagent, read-only): CHANGES REQUIRED — opencode debug secret disclosure, documented false claims, shell/allow bypasses, MCP fail-open, missing nested rules, incomplete verifier, license wording, mypy strictness, CI marker filter, documentation gaps.
- **Review 2** (`reviewer` subagent, read-only): CHANGES REQUIRED — unfounded review-completion claims, nested secret/global-config read gaps, license-checker fail-open, error-code contradiction, verifier gaps, edit/shell bypasses, unpinned build backend wording, stale counts, `.gitignore` sidecars, documentation omissions, mypy strictness override.
- **Remediation after Reviews 1–2:** removed `opencode debug *`/`uv run python tools/*` allows; added exact shell allows and hard-deny policies for wrappers/chaining/bare variants; nested secret/global-config denies; recursive external_directory asks; fail-closed MCP policy; strict-term license checker with regression tests; extended `verify_opencode.py`; pinned mypy override; offline marker filter in CI; WAL/SHM/coverage ignores; corrected abstention `answer`, `unsupported_encrypted`, build-backend wording and commands.
- **Review 3** (`reviewer` subagent, read-only): CHANGES REQUIRED — ruff `.` count ambiguity; license checker fail-open on compound expressions/free text; hard-policy globs narrower than permissions; missing `*.sqlite3-journal` ignores; "exact" shell wording; verification coverage wording.
- **Remediation after Review 3:** rewrote license checker to require all expression terms recognised and allowlisted (reject `LicenseRef-*`, unknown terms, `WITH`, ambiguous aliases); added regression tests (42 total); aligned secret/edit policy globs; added journal ignores; clarified shell wildcards and guardrail limits; strengthened reviewer ordering checks.
- **Review 4** (`reviewer` subagent, targeted re-review): **ACCEPT WITH MINOR NOTES** — no blockers/material findings; minor notes: Ruff "non-ignored" wording clarified to files visited by traversal; `test_config_hardening.py` is static (ordering verified by `verify_opencode.py`, not in CI); `test_licenses.py` exercises `evaluate_license` but not all metadata-extraction paths. User approved R0; initial local commit `3cb8102` created with 40 files; not pushed.

### R1 (review completed; remediation applied; targeted final verification ACCEPT WITH MINOR NOTES)

- **Review 1** (`reviewer` subagent, read-only, on uncommitted R1 working tree): **ACCEPT WITH MINOR NOTES** — no blockers or material findings; no R2+ functionality, no fabricated results, no commit/push/publication. Minor notes: (1) evaluation report `command` hard-coded instead of recording actual invocation arguments; (2) persisted `parser_name` not round-tripped from SQLite on load; (3) page-offset validation allowed out-of-bounds indices for empty pages via Python slice clamping; (4) `EVALUATION.md` over-generalized model-backed report fields to all reports; (5) `.env.example` omitted R1 PDF caps; (6) `config.py` docstring retained stale R0 wording; (7) normalization docs overstated preserved line breaks (U+2028/U+2029 are collapsed); plus a CLI wording note that `config-check` emits plain text while `ingest` emits structured `invalid_configuration`.
- **Remediation after R1 Review 1:** evaluation report now derives `command` from actual `--corpus`/`--golden`/`--output` arguments with tests; storage loads persisted `parser_name` and fails closed on tamper with a test; model validator enforces bounded offsets with a test; `.env.example` documents both PDF caps with a test; `config.py`/`pdf.py` docstrings, `EVALUATION.md`, and ADR-0009 wording corrected; U+2028/U+2029 normalization test added. Offline tests then **109 passed**; report regenerated (`c7cac939...dae3`). Full local verification rerun green.
- **Targeted re-review** (`reviewer` subagent, read-only, on remediated working tree and updated docs): **ACCEPT WITH MINOR NOTES** — all eight prior review items verified addressed with no regressions, no blockers or material findings, and no out-of-boundary/R2+ changes. Remaining trivial notes: stale R0 breakdown heading in `IMPLEMENTATION_PLAN.md` and R0-only docstring in `tests/test_config.py`; both corrected.
- **Final acceptance remediation (R1-01–R1-03):** CLI contract alignment and tests (R1-01); deterministic evaluation source fingerprint/manifest/algorithm and report regeneration `dc19f175...45cd` over 33 files (R1-02); approved OpenCode shell wildcard documented accurately with read-only effective-rule verification (R1-03). Offline tests now **113 passed**; report regenerated with source fingerprint `278f807e3d832c4d0dbb048eeb085f2fc268b26bbe0d1c00e8dec86f37b4f0fb`; full local verification green.
- **Fresh final read-only review (Review 5):** **CHANGES REQUIRED** — material findings limited to documentation status/boundaries: several documents falsely stated R1/OpenCode commits already existed before creation, and shared docs interleaved the separate OpenCode permission decision with R1 application documentation so two approved commits could not be cleanly split. No blocker or material architecture, dependency, security-code, R2+ boundary or test-substance defect found. Minor notes: ADR-0007 will qualify its direct-read positive claim and add limitations with the separate configuration commit; `.opencode/agents/reviewer.md` remains R0-worded/protected; build-backend pinning and project licence remain documented pre-publication gaps.
- **Remediation after Review 5:** all pre-commit status claims corrected to pending/approved rather than committed; R1 application docs isolated to R1-01–R1-02 in the R1 application commit (no shell-wildcard permission-decision wording); separate approved OpenCode configuration documentation isolated to its own commit scope; ADR-0007 qualification and limitations recorded in that separate configuration commit.
- **Targeted re-review of Remedy 5 split:** **CHANGES REQUIRED** only for final-overlay post-commit status wording (the split structure was clean and the prior false-commit claims were corrected); final overlay updated to record created commits, checked acceptance items and updated next step before commit creation.
- **Targeted final read-only verification:** **ACCEPT WITH MINOR NOTES** — final overlay resolves the post-commit truthfulness issue; no blockers or material defects observed in the final overlay or intended two-commit split; `opencode.jsonc` retains only the approved shell wildcard change, no R2+ code/dependencies/models/publication artifacts, report provenance remains truthful and `.gitattributes` appropriately marks generated PDFs binary. Minor notes: replace pending-verification wording with this observed outcome before creating Commit 2 (applied in this final overlay); existing documented minor limitations remain (protected R0-worded reviewer prompt; unpinned `hatchling`/undeclared project licence). Read-only reviewer could not execute git/tests/fingerprint recomputation; local commands and staged fingerprint were verified separately.

### R2 (conditionally accepted locally 2026-12-20; review ACCEPT WITH MINOR NOTES, minor notes addressed; local commit authorized; not pushed)

- **Review 1** (`reviewer` subagent, read-only, explicit R2 context, on uncommitted R2 working tree): **ACCEPT WITH MINOR NOTES** — no blockers or material findings. Verified architecture consistency, dependency/license posture, workspace security configuration, R2-only boundary, report/document consistency, source fingerprint manifest completeness, metric correctness, label independence/split integrity, honest reporting and test coverage. Minor notes: stale R2 status/repository map in `docs/PRD.md` and `AGENTS.md`; ADR-0008 dependency/license wording not amended for R2 (`httpx` vs Ollama SDK, `certifi` exception); documented crash window between Qdrant collection creation and `vector_index_meta` persistence; `ensure_chunks` pending/failed behavior documentation; private `_now()` test helper; protected R0-worded reviewer prompt; unpinned `hatchling`/undeclared project licence; checked-in R2 report fingerprint not pinned by test.
- **Remediation after R2 Review 1:** updated `docs/PRD.md` and `AGENTS.md` status/boundary/repository map; qualified ADR-0008 dependency/license clauses with ADR-0010 §10; added explicit crash-window recovery note and `ensure_chunks` derived-data clarification to ADR-0010; added test pinning the checked-in R2 report's source fingerprint/file count/lock hash/base commit/dirty flag to the live tree; recorded review outcome across ACCEPTANCE/EVALUATION/ARCHITECTURE/THREAT_MODEL/IMPLEMENTATION_PLAN/README/PRD/ADR-0010. Remaining minor items (protected R0 reviewer prompt, private `_now()` helper, unpinned `hatchling`, undeclared project licence, documented operational limits) remain recorded; no material defects required targeted re-review.
- **Targeted follow-up read-only verification** (`reviewer` subagent, same session): **ACCEPT WITH MINOR NOTES** — all six remediation items verified present/consistent with no blockers, material defects or boundary issues; residual trivial notes: working-tree file list in this file was incomplete (corrected) and the R2 report-pin test must be converted to the frozen-historical pattern or the report regenerated when R3 changes source inputs (forward-maintenance comment added in test). Reviewer was read-only and did not execute commands or recompute hashes; local commands/fingerprints were verified separately.
- **R2 final acceptance (2026-12-20):** User conditionally accepted R2 and authorized the local R2 application commit after final verification. Final verification observed:
  - **R1 ingestion regression (temporary output):** `17 documents, 123 pages; discrepancies=0 issues=0 all_checks_passed=True`; measurements, database checks and dataset metadata identical to the accepted R1 baseline; checked-in `evals/reports/ingestion/r1_ingest.json` unchanged (SHA-256 `dc19f175ac2fbf825ea2a0ee0fd5d2084e1eaf14a3dcffe2b344d562de7245cd`); temporary regression report source fingerprint `adbdf863a5c83f79cf372b7d40a84788134e322362b4a3b2325c591dd385c291` over 41 files (R2 source/lock additions), lock SHA-256 `37a1069c4d1606c360076821979025fe7b242dc1fe37898096a7d90e55962967`.
  - **R2 evaluation integrity:** report SHA-256 `037b5f9874e90266956f123f6485b94ce8bf8bea811002ad7efdbe5939c51728` unchanged; 43-file source fingerprint `fe9bc220a244b11317199670b576a91779b8d96e62350b1b5bef84e594019a03` matches the final application source; corpus/golden/queries tree and file hashes, `uv.lock` hash and chunk/embedding config fingerprints match; held-out configuration frozen and evaluated once without tuning; docs avoid universal-superiority and production-default claims; report preserved with truthful `git_dirty=true` pre-commit provenance.
  - **Final local verification:** lock/sync, ruff check/format, mypy, full pytest and CI-equivalent marker filter (**243 passed** each), R1 regression subset (**57 passed**), license check (35 dependencies), secret scan (0 findings), gitleaks (no leaks), OpenCode verification (passed) all green; GitHub Actions CI was **not executed at R2 acceptance** (later R5 run `51142826446` passed); no R3 implementation, model downloads, OpenCode permission changes or global configuration changes.

## Remaining blockers, limitations and unverified items

- **R1 final acceptance:** user accepted R1 conditionally after prior review/remediation and approved final acceptance plus two separate local commits on 2026-12-18; fresh final review material documentation findings corrected, split re-review remediation applied, and targeted final read-only verification completed **ACCEPT WITH MINOR NOTES** (no blockers/material defects); R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; not pushed, published or deployed.
- **R2 acceptance:** conditionally accepted locally on 2026-12-20 after final verification; independent read-only review completed **ACCEPT WITH MINOR NOTES** (no blockers/material findings; minor documentation/hygiene notes addressed); local R2 application commit authorized; not pushed; GitHub CI was not executed at R2 acceptance.
- **Native Linux / remote CI:** verified for the R5 candidate in GitHub Actions run `51142826446` on temporary pre-acceptance commit `a747405` (`Quality gate (offline)`, `Security audit (OSV, network)`, and `Native Linux x86-64 PDF sandbox verification` completed success). On final R5 commit `7132c9b`, run `51150746026` passed the quality gate and native Linux verification but failed the security audit on a newly published dev-only `pypdf` advisory; the post-acceptance patch commit `49650a8` (`pypdf 7.3.1`) passed all three jobs in run `51154102184` on Linux `x86_64` (native JSON `status: passed`, `passed: 1`, `skipped: 0`, lock SHA-256 `fe2b0e7c...29ad`). Local macOS arm64 and emulated amd64 sandbox evidence remains recorded in the candidate report. R5 release was accepted locally on 2026-12-22 and the final local evidence/documentation commit was created and pushed.
- **R1 ingestion limits:** no hard per-parse timeout or process sandbox (PDFium runs in-process; resource control is byte/page caps), so adversarial PDF/DoS hardening, fuzzing, CVE monitoring and sandboxing remain R5 work; a crash between file link and SQLite commit can leave an unreferenced hash-named PDF (no overwrite; retry reuses matching file); no OCR, tables or adversarial layout fixtures; only synthetic text-based PDFs supported; no HTTP/Content-Type layer (R6).
- **R2 retrieval limits:** 80 synthetic queries with shared templates and a single authored annotation pass (no inter-annotator agreement); only `nomic-embed-text:latest` measured, no embedding-model default declared; no hybrid retrieval, reranking, query expansion or abstention; unanswerable queries reported descriptively; measured latency/storage are single-machine observations, not a tuned benchmark; no production retrieval threshold declared; lexical and semantic scores are not calibrated probabilities.
- **R2 operational limits:** SQLite and embedded Qdrant are not atomic across a crash; the index is derived/rebuildable and reconciliation may mark a document failed requiring re-index/`--rebuild`; local lock is filesystem-based and assumes one local process group per data directory; no multi-user/server deployment.
- Build backend `hatchling` is unpinned and outside `uv.lock`/license check; pin before public release.
- Project licence is declared as MIT in top-level `LICENSE` (`Copyright (c) 2026 LexGround contributors`) with PEP 639 metadata in `pyproject.toml` (`license = "MIT"`, `license-files = ["LICENSE"]`); this applies to original LexGround code/docs only, third-party dependencies retain their own licences (`docs/THIRD_PARTY_NOTICES.md`), and declaring it is not publication authorization.
- Embedding-model selection remains unconfirmed (only `nomic-embed-text:latest` was measured; no default declared); R3 generation comparison is recorded in its separate evaluation report.
- Global agent configuration and personal workstation concerns are out of scope. Project shell guardrails are not an OS sandbox.
- `.opencode/agents/reviewer.md` is still the R0-worded read-only reviewer prompt (lines reference R0 scope); it was not edited because `.opencode/**` is protected without explicit approval. Release review context (authorization, scope, evidence) is supplied in the invocation prompt; updating the reviewer text for future releases requires approval.

## R3 handover and implementation

OpenCode left the scoped generation provider, context assembly, citation
verification, analysis command, frozen data and draft metric code in the
uncommitted tree. The committed R2 archive independently passed all 243 tests.
The inherited tree passed 281 offline tests before remediation. The R3 work
built on those files, completed the evaluator, and closed the visible-span,
answer rendering, abstention, response bounds and storage-error gaps.

The independent reviewer checked architecture, scope, reproducibility,
benchmark split overlap and provenance. All 33 R1 and 43 R2 recorded source
hashes matched their release commit blobs. All authored evidence spans matched
normalized PDF page slices. Material findings on storage error output and
shallow-checkout history, plus related schema and abstention findings, were
addressed and confirmed in a focused follow-up. The model-facing schema still
lists the shared reserved verification-failure reason, which strict runtime
validation rejects.

The work uses existing Python and dependency locks. No Ollama models were
downloaded. Analysis adds no persistence schema, approval state, orchestration
framework, web service or interface. The Git base is still `0dd738b`.

## Next authorization

The user separately authorized R4 implementation after local R3 acceptance.

## R3 verification commands

| Command | Observed result |
|---|---|
| `uv lock --check` and `uv sync --locked` | 37 resolved, 36 installed or checked |
| `uv run --offline ruff check .` and `uv run --offline ruff format --check .` | Passed, 94 files formatted |
| `uv run --offline mypy` | Passed, 73 source files |
| `uv run --offline pytest` | 286 passed, one explicit live-model test skipped |
| `uv run --offline pytest -m 'not llm and not e2e and not slow'` | 286 passed, one live-model test deselected |
| `RUN_LEXGROUND_LLM=1 TEST_LEXGROUND_MODEL=gpt-oss:20b uv run --offline pytest -m llm -q` | One live service smoke test passed, 286 offline tests deselected |
| `uv run --offline python -m tools.eval_ingest --output .venv/lexground-checks/r1.json` | 17 documents, 123 pages, identical regression measurements, database checks and dataset hashes |
| `uv run --offline python -m tools.eval_retrieval --embedding-model nomic-embed-text:latest --document-prefix 'search_document: ' --query-prefix 'search_query: ' --output .venv/lexground-checks/r2-accepted-config.json` | Passed with original config, 17 documents, 187 vectors, held-out semantic Recall@5 1.0, zero duplicate vectors, cross-document returns or provenance failures |
| `uv run --offline python -m tools.gen_analysis_fixtures --output .venv/lexground-checks/analysis-fixtures` and `uv run --offline python -m tools.gen_analysis_questions --output-dir .venv/lexground-checks/analysis-questions --fixtures-dir .venv/lexground-checks/analysis-fixtures` | Generated 4 PDFs and 28 labels. Both directories matched the saved inputs byte-for-byte |
| `uv run --offline python tools/scan_secrets.py` | Zero findings |
| `gitleaks git . --no-banner --redact` | Four commits, zero findings |
| `uv run --offline python tools/check_licenses.py` | All 35 dependencies allowlisted |
| `uv run --offline python tools/verify_opencode.py` | Effective configuration and read-only reviewer verified on 2.5.1 |
| `git diff --check` | Passed |

The R1 report SHA-256 is
`dc19f175ac2fbf825ea2a0ee0fd5d2084e1eaf14a3dcffe2b344d562de7245cd`.
The R2 report SHA-256 is
`037b5f9874e90266956f123f6485b94ce8bf8bea811002ad7efdbe5939c51728`.
Both match their accepted Git blobs. Comparison and fingerprint checks used
only the synthetic fixtures and project files.

## R3 files and proposed change

- Runtime and command: `src/lexground/analyze/`, `src/lexground/verify/`, and
  `src/lexground/{cli,config,models,service}.py` plus `.env.example`.
- Tests: `tests/analysis_test_utils.py`, `tests/test_analysis_*.py`,
  `tests/test_eval_analysis.py`, and the frozen-evidence checks in
  `tests/test_eval_ingest.py` and `tests/test_eval_retrieval.py`.
- Evaluation: `tools/{analysis_metrics,eval_analysis,gen_analysis_fixtures,gen_analysis_questions}.py`,
  `evals/analysis/`, `evals/datasets/analysis_v1/`, and
  `evals/reports/analysis/r3_analysis.json`.
- Documentation: `README.md`, the release, product, architecture, evaluation
  and security documents in `docs/`, and ADR-0011.

The authorized local commit is `feat: implement R3 source-grounded analysis`.

Ollama 0.40.22 reported both candidates resident during the development
comparison. At 21:05 UTC on 2026-12-20, its loopback `/api/ps` endpoint
reported 19,519,105,924 bytes for GLM and 12,872,822,291 bytes for GPT-OSS
at an 8,192-token context, both marked GPU allocations by Ollama. These
are reported resident allocations. Peak process memory is `not_measured`.

## R3 live results and demo

`uv run --offline python -m tools.eval_analysis` finished at 21:10 UTC.
Both locally installed candidates ran the frozen development split. GPT-OSS
passed the selection targets and ran all 14 held-out cases; GLM missed the
structured-output and abstention targets. On held-out, GPT-OSS gave seven
complete and three partial answers, with 4/4 expected abstentions and no
technical failures. See EVALUATION for the A/B/C comparison and diagnostics.

The R3 report SHA-256 is
`d7e9dd6d4b8a3ecc8f14bc1bfeaca3b9a90dea64acd4ce9769e0f6f8d0cde0f1`.
The measured 42-file source fingerprint is
`de57c7061dc5f337c67fe5e958cb43b2e5877121650705024f6717436cbe630a`.
The report source manifest was independently recomputed from the working
files. Counts for all nine model, split and baseline groups were recomputed
from their stored case predictions. The frozen policy SHA-256 is
`d6294ebcc1b883701e2a9a319e05e57d31a4b86bb2619bb3d59775b014a99223`.
The report records the full model digests, frozen inputs and lockfile hash.

The CLI command below returned `answered` with a normalized quote on page 5,
characters 84–239. It reported the five-year agreement term and the survival
of obligations for earlier disclosures. A nonsense lexical query separately
returned `abstained` with `no_evidence` and no citations or generation call.

```sh
LEXGROUND_DATA_DIR=.venv/lexground-checks/demo LEXGROUND_GENERATION_MODEL=gpt-oss:20b \
  uv run --offline lexground analyze \
  doc_1aa4349aeb4394fa6761f43fce091888ef0c50cbbf94fcc492c267e633041b06 \
  --method lexical --question 'What is the confidentiality period?'
```

The measured working-tree Gitleaks snapshot flagged one known SHA-256 of
`tools/scan_secrets.py` in the R3 source manifest. The value exactly matched
the file hash. Zero findings remain unexplained.

## Optional oMLX extension

Qwen4 is available with `LEXGROUND_GENERATION_PROVIDER=omlx` and an explicit
installed model tag. Ollama remains the default provider and the embedding
provider. The optional CLI path uses the existing analysis and verification
pipeline. No additional dependencies or storage changes were introduced.

`uv run --offline python -m tools.eval_omlx --model Qwen4-35B-A3B-Uncensored-oQ4e-mtp --artifact-manifest .venv/lexground-checks/qwen4-model-manifest.json`
completed all 14 development cases with matching original prompt and schema
hashes. Qwen4 passed the development targets and tied GPT-OSS at 8/10 complete
verified answers. Median end-to-end latency was 2.953 s versus 6.214 s.
The original R3 report SHA-256 is unchanged. No held-out run or default
change was made. Evaluation details are in EVALUATION.

The Qwen4 artifact manifest SHA-256 is
`3589d907083fefb5a67f629f45eaf935f17b2d25d108dbe8fd9880d0f5180872`.
It covers 19 files and 35,220,971,868 bytes, observed at the selected model
path declared by oMLX. oMLX does not attest the loaded bytes. Its runtime
descriptor fingerprint is recorded separately.

The comparison report SHA-256 is
`81f6dc7cf804fcbd3c31b018a918de97fabae7ff7572ba732a014e0985103180`.
Its source fingerprint is
`4a6699700a36b7739537e66055054e2dd861198dd43db2c9f32b2114f933b246`.
The counts and source fingerprint were recomputed from the report and
working files. Independent review confirmed all 14 prompt and schema
pairs, preserved defaults and unchanged historical evidence.

The extension adds `src/lexground/analyze/omlx.py`,
`tools/{eval_omlx,fingerprint_omlx_model}.py`, `tests/test_analysis_omlx.py`
and `evals/reports/analysis/r3_omlx_qwen4_dev.json`. It extends generation
configuration, transport, result metadata and service selection.
`uv run --offline pytest -q` returned 294 passed and one live test skipped.
The CI marker-filtered command returned 294 passed.
Lock/sync, Ruff, mypy, the secret scan and the 35-dependency license check passed.

The live CLI demo used the documented oMLX selection with the artifact digest,
lexical retrieval and the synthetic NDA. It exited 0 with `answered`, cited
page 5 at offsets 84–239 and reported a 9.675 s end-to-end time. Its artifact and
descriptor fingerprints matched the benchmark. The working-tree Gitleaks
snapshot flagged two source-file hashes, both independently matched to the
recorded source file. The R3 commit builds on `0dd738b`.

The commit-time Gitleaks hook flagged the same two public source hashes.
The repository's `.gitleaks.toml` keeps the default rules and allows only the
exact manifest line in the two frozen R3 reports. A staged check with the
same report path and a different value still returned a finding.

## R4 local workflow evidence

The release builds on clean commit `87fcbee`. The user authorized R4 and
approved the exact meteorjson 3.13.0 licence exception. The original source
analysis and citation verifier are reused without changes. The workflow adds
`run`, `run-status`, `review`, and `finalize` commands and two local SQLite files
under the data directory. See ADR-0012 for the approval contract and its local
trust boundary. The documented CLI scope starts after ingestion. The model
provider default and opt-in oMLX settings remain unchanged.

On the synthetic NDA, `gpt-oss:20b` with lexical retrieval produced
`needs_review` in 9.746 seconds and cited page 5. Finalization before review
failed with `approval_required`. A separate process loaded the identical
draft. The demo reviewer approved its fingerprint and finalized the report in
another process. Repeating finalization returned the same JSON content.

- Run `run_d0f04c43e3d24c12bf6afde7f6a55ddc`
- Draft SHA-256 `52cecd69d54177ce7450d6c7580d2fafa00b3d2c9107084f4f5ee6491d5df8ed`
- Runtime outputs are under `.venv/r4-demo.inPzfx/` and excluded from Git.
- The lockfile resolves 66 packages, with 64 installed distributions and 63
  third-party dependencies checked by the licence gate. The R4 direct pins
  are LangGraph 1.3.5, SQLite checkpointer 3.2.0, aiosqlite 0.22.1 and LangSmith
  0.18.0. LangSmith is used to explicitly disable hosted tracing.
- The independent reviewer found corrupt-data error paths that could escape
  the CLI contract. The fixes cover malformed run fields and unsupported
  checkpoint values, with offline regression tests. The reviewer also
  confirmed the draft-change test now exercises canonical fingerprint binding.
- The four R1–R3 evaluation artifacts are byte-identical to their committed
  versions. GitHub Actions remained unexecuted at R4 acceptance (later R5 run
  `51142826446` passed).

| Final verification command | Observed result |
|---|---|
| `uv lock --check` and `uv sync --locked` | Passed |
| `uv run --offline ruff check .`, `uv run --offline ruff format --check .`, `uv run --offline mypy` | Passed |
| `uv run --offline pytest -q` | 310 passed, one opt-in live test skipped |
| `uv run --offline pytest -q -m 'not llm and not e2e and not slow'` | 310 passed, one live test deselected |
| `uv run --offline python tools/scan_secrets.py`, `uv run --offline python tools/check_licenses.py` | Zero secret findings and 63 dependencies passed |
| `gitleaks dir . --no-banner --redact=100` on a snapshot of the candidate files | Zero findings |
| `uv run --offline python tools/verify_opencode.py` and `git diff --check` | Passed |

## First R5 hardening pass

The R4 commit hook passed and its working tree was clean before R5 work began
on `76a042d`. R5 moves PDF extraction into a disposable worker, with a default
10-second wall-clock deadline, an 8 MiB accepted-output limit, and validation
before the R1 storage transaction. Worker failures retain structured,
content-free errors. The worker shares the local operating system account and
has no separate memory limit. See ADR-0013 for the exact boundary.

Real subprocess tests interrupted a workflow during analysis and after a
review decision was saved. The interrupted run failed closed without
calling the model again. A competing reviewer received `workflow_busy`
and a later conflicting decision was refused. The existing approval and
its fingerprint were recovered with exactly one audit row.

Both `uv run --offline pytest -q` and the CI-equivalent marker-filtered suite
passed **321 offline tests**. The first run skipped the explicit live-model
test and the second deselected it. Lock and sync, lint, formatting, mypy,
secret and licence checks, and independent read-only review passed. The
review found a late-exit edge at the parser deadline. The fix and the
closed-output-but-still-running worker test were verified in the final suite.

`uv run --offline python -m tools.eval_ingest --output .venv/r5-checks/r1-final.json`
reproduced 17 documents and 123 pages with zero discrepancies. The R2
regression used `nomic-embed-text:latest` with the original `search_document: `
and `search_query: ` prefixes, producing 187 vectors and held-out semantic
Recall@5 of 1.0. There were zero cross-document hits, provenance failures or
duplicate vectors.

The report at `evals/reports/security/r5_hardening.json` has SHA-256
`34046b4aa6ab542770dc64f1ad465b68e6a0ef0de5bb11383f63455ccedd9b69`.
Its 51-file source fingerprint is
`76eddaa25709c78a71bf1943285e37065b2df55ee609aba42cd0c324f04f52c0`.
The four R1–R3 reports match their committed bytes. Live analysis quality
was unmeasured. At this checkpoint protected CI remained unchanged and remote
CI had not executed (later R5 candidate run `51142826446` passed).

At this checkpoint, OS-enforced sandboxing, CI dependency auditing and the
remaining R5 release gates were open.

## Local setup, package and release preparation (2026-12-22)

The candidate over `43c2afe` adds local setup and release-review tooling
without starting R6/R7; its temporary pre-acceptance commit `a747405` also
contains the approved `.github/workflows/ci.yml` audit and native-Linux
verification jobs:

- `lexground` (root launcher) and `tools/launch.py`: sync once through the
  launcher shell script, build the Docker PDF image if needed, cache its image
  ID keyed by worker source, Dockerfile, lockfile, socket and platform under
  gitignored `.venv/lexground-pdf-sandbox.json`, and dispatch CLI or demo
  commands. Build logs go to stderr; CLI JSON stdout remains clean. Build
  failures return content-free `pdf_sandbox_unavailable`.
- `tools/demo.py`: bundled synthetic NDA demo over `ingest`, `run` (lexical),
  pre-approval `finalize` block (`approval_required`), `review` approval and
  `finalize`, using a temporary data directory and an explicit local model.
- `tools/verify_package_contents.py`: lists intended files via Git (with a
  walk fallback for archive copies without `.git`), rejects unexpected,
  runtime, secret, binary, symlink and non-synthetic-PDF paths, and
  regenerates all three synthetic datasets in memory to require byte-identical
  PDFs, manifests and labels.
- `tools/verify_clean_install.py`: copies only verified intended files into a
  fresh temporary directory and automates locked `uv sync` (with explicit
  `--offline-sync` or automatic offline fallback), `config-check`, Docker
  sandbox preflight, synthetic ingestion, optional demo and offline tests.
- `docs/RELEASE_NOTES.md`: local release notes, later refreshed for the
  accepted R7 release; annotated local `v0.1.0` tag created locally on
  2026-12-26 (not pushed); no publication or deployment created. Temporary
  pre-acceptance commit `a747405`, final local evidence/documentation commit
  `7132c9b`, and post-acceptance `pypdf` patch commit `49650a8` were pushed to
  the private GitHub repository.
- R5 release-gate decisions on 2026-12-22:
  - Debian residual risk is **conditionally accepted** for trusted synthetic
    PDFs only with the local Docker sandbox required and a 30-day review
    interval (next due by 2027-01-21, earlier on upstream fixes); recorded in
    the candidate evidence. The reviewed 99-entry baseline is
    `evals/reports/security/r5_accepted_debian_baseline.json`.
  - The approved `.github/workflows/ci.yml` edit pins `uv 0.14.0` and adds a
    separate `security-audit` job for `tools.audit_dependencies` and
    `tools.audit_pdf_base --baseline evals/reports/security/r5_accepted_debian_baseline.json`,
    plus a `native-linux-verify` job for `tools.verify_r5_native_linux`. The
    Debian check returns `accepted_findings` (exit 0) for accepted findings
    and fails on new advisories or scanner failure. `actionlint` passed.
    GitHub Actions run `51142826446` on temporary commit `a747405` completed
    success for all three jobs, so the live baseline audit against Docker/OSV
    executed successfully online. Baseline expiry is manual/governance-tracked
    (next due 2027-01-21), not enforced by the gate.
  - Native Linux x86-64 verification passed in that run; R5 release was
    accepted locally on 2026-12-22, the separate final local
    evidence/documentation commit `7132c9b` was created and pushed, and the
    subsequent CI failure on that commit is tracked under the post-acceptance
    remediation below.

Observed locally on macOS arm64 (2026-12-22):

| Command | Observed result |
|---|---|
| `./lexground --version`, `--help`, `config-check` | Passed; CLI metadata and plain-text config check unchanged |
| `./lexground pdf-sandbox-check` | Passed; built/cached Docker image `sha256:aec8c08b...f2ed598`, arm64, lock hash verified |
| `./lexground ingest evals/datasets/corpus_v1/pdfs/nda_01.pdf` | Passed; `doc_1aa4349a...b06`, 6 pages, pypdfium2 5.16.0 / PDFium 161.0.8216.0 |
| `./lexground demo --model gpt-oss:20b` | Finalized synthetic NDA after explicit review; pre-approval finalization blocked |
| `uv run --offline python -m tools.verify_package_contents` | Passed: 177 intended files, 21 synthetic PDFs, corpus_v1/golden/analysis_v1 byte-identical |
| `uv run --offline python -m tools.verify_clean_install --model gpt-oss:20b` | Passed all phases in fresh temporary copy; sync auto-fell back to cache (`used_offline=true`); demo finalized; tests 367 passed, 2 deselected |
| `uv run --offline pytest -q -m "not llm and not e2e and not slow"` | 367 passed, 2 deselected in 37.95s |
| `uv run --offline pytest -q --basetemp <isolated> --junitxml=...` | 367 passed, 2 skipped (opt-in LLM and Docker e2e) in 38.41s |
| `uv run --offline pytest -q tests/test_launcher.py tests/test_demo.py tests/test_package_contents.py tests/test_verify_clean_install.py tests/test_audit_pdf_base.py` | 30 passed (targeted setup/baseline tests) |
| `actionlint .github/workflows/ci.yml` | Passed (exit 0) |

### Post-acceptance security remediation (2026-12-22)

GitHub Actions run `51150746026` on final R5 commit `7132c9b` failed only the
security-audit job (`Audit locked Python dependencies`) because newly published
OSV advisory `GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312` affects dev-only `pypdf
6.21.4` (fixed in `7.2.0`, published `2026-12-22T18:45:44Z`). The runtime parser
remains `pypdfium2 5.16.0`. The patch changes the dev constraint to
`pypdf>=7.2,<8` and the lock to `7.3.1`; only the `pypdf` package changes in
`uv.lock` (new lock SHA-256 `fe2b0e7c10f6703bf87c1c510299ebb4b3f89e1775e13f4185ed8e0c6dee29ad`).

Observed locally on macOS arm64 (2026-12-22) after the patch:

| Command | Observed result |
|---|---|
| `uv lock --check` | Passed (`Resolved 66 packages in 2ms`) |
| `uv sync --locked --offline` | Installed `pypdf 7.3.1` (removed `6.21.4`) |
| `uv run --offline ruff check .` / `ruff format --check .` | Passed; 128 files formatted |
| `uv run --offline mypy` | Passed; no issues in 103 source files |
| `uv run --offline pytest -q -m "not llm and not e2e and not slow"` | 367 passed, 2 deselected in 41.96s |
| `uv run --offline python -m tools.verify_package_contents` | Passed: 177 files, 21 synthetic PDFs, 3 datasets byte-identical |
| `uv run --offline python tools/scan_secrets.py` | Passed: 0 findings |
| `uv run --offline python tools/check_licenses.py` | Passed: 63 dependencies, all allowlisted (`pypdf 7.3.1` BSD-3-Clause) |
| `actionlint .github/workflows/ci.yml` / `git diff --check` | Passed (exit 0) |

The patch was committed as `49650a8` and pushed to private `origin/main`.
GitHub Actions run `51154102184` on `49650a86a2b0df30be502bee5839209d45e05e13`
completed with overall conclusion `success`: `Quality gate (offline)`,
`Security audit (OSV, network)`, and `Native Linux x86-64 PDF sandbox
verification` all completed `success`. The native verifier JSON reported
`status: passed`, `sandbox_test.passed: 1`, `skipped: 0` on Linux `x86_64` with
Docker `29.4.2`, ready sandbox preflight, image architecture `amd64`, and image
lock SHA-256 `fe2b0e7c10f6703bf87c1c510299ebb4b3f89e1775e13f4185ed8e0c6dee29ad`
matching `uv.lock`. Independent read-only review of the patch delta returned
ACCEPT WITH MINOR NOTES (no blockers or material findings; evidence-provenance
note addressed).

This follow-up evidence/documentation update records run `51154102184` and
contains no code or dependency changes.

Remaining open items (updated 2026-12-26): R7 portfolio release was implemented
and accepted locally on 2026-12-26; final independent review returned ACCEPT
WITH MINOR NOTES and notes were addressed; the separate local R7 application
commit and annotated local `v0.1.0` tag were created locally and are not
pushed; the project licence decision was approved (MIT `LICENSE`, PEP 639
metadata) and the JS licence policy/NOTICE was declared in ADR-0017 during R7
implementation.
The v0.1.1 candidate resolves the six OpenCode mismatches through a service
reload and pins the Python build tool. The protected reviewer prompt, the
Debian review due by 2027-01-21 or earlier if fixes arrive, and authorization
for any push, publication or deployment remain separate decisions.

Native Linux x86-64 verification and remote GitHub Actions CI passed in run
`51142826446` on temporary commit `a747405`. Independent read-only review
completed for the setup/release and prior CI-edit delta: initial follow-up
ACCEPT WITH MINOR NOTES; the risk-acceptance/CI follow-up returned CHANGES
REQUIRED for the Debian baseline gate, the baseline gate remediation and
offline tests were added, and the re-review returned ACCEPT WITH MINOR NOTES
with the material finding resolved (minor notes closed). The final
CI-evidence/documentation delta read-only review returned ACCEPT WITH MINOR
NOTES; minor wording notes were addressed.
