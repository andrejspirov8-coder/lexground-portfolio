# LexGround — Release Notes

## v0.1.1 local handoff · 27 December 2026

The Python package, command line, local service and private web package use
version 0.1.1. The isolated package build uses Hatchling 1.33.0 (MIT).
The default Docker reader passed clean installation and browser review on
macOS arm64 with the synthetic NDA. The [candidate demo](../evals/reports/demo/v0_1_1.json)
records one verified citation on page 5. The [updated inventory](../evals/reports/security/v0_1_1_js_licenses.json)
covers 140 web packages. Both original R7 reports are retained.

The PDF reader now ships only the libraries it needs for parsing and
package inspection. Removing OpenSSL and SQLite cleared the 20 new matches
from the first scan. The repeat audit found 26 previously accepted matches
across five of the 13 Debian source packages. Python and production web scans passed.
The original review deadline is 21 January 2027 or earlier if fixes arrive.
[Connected audit evidence](../evals/reports/security/v0_1_1_audits.json)

OpenCode passed live verification after a reload. The local Docker result
covers arm64. GitHub's native Linux x86-64 run remains pending.
See [local checks](ACCEPTANCE.md#v011-local-candidate)
and the [Docker demo instructions](../README.md#reproduce-the-current-docker-demo).
Use synthetic documents only. Human review remains mandatory for each draft.

## v0.1.0 local release history

**Status:** Updated on 2026-12-26 for the accepted local R7 portfolio release on
top of locally accepted R6B commit `9690144`. R7 was accepted locally by the
user on 2026-12-26; the separate local R7 application commit and annotated
local tag **`v0.1.0`** were created locally. The version is **`0.1.0`**,
matching `pyproject.toml` and `lexground --version` (`0.1.0`). Final
independent read-only review returned ACCEPT WITH MINOR NOTES (no blockers or
material defects) and the minor notes were addressed. This file does not
authorize or perform a push, publication or deployment; the annotated tag exists
only locally.

Earlier verified CI history: GitHub Actions run `51142826446` on temporary R5
pre-acceptance commit `a747405` completed success for all three jobs
(including native Linux x86-64 PDF sandbox verification); final R5 commit
`7132c9b` passed the quality gate and native verification in run `51150746026`
but failed the security audit on newly published dev-only `pypdf 6.21.4`
(`GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312`, fixed in 7.2.0). Post-acceptance
patch `49650a8` (dev-only `pypdf 7.3.1`) passed all three jobs in run
`51154102184` (native JSON `status: passed`, `passed: 1`, `skipped: 0`, image
lock SHA-256 `fe2b0e7c...29ad`).

**Publication and licence boundary:** LexGround is a local-only application.
On 2026-12-26 the user approved declaring the MIT License for original
LexGround source code and documentation (`LICENSE`, `Copyright (c) 2026
LexGround contributors`); third-party dependencies retain their own licences
(see `docs/THIRD_PARTY_NOTICES.md`). Declaring a licence is **not** publication
authorization: push, publication and deployment remain separate explicit
approvals and are not granted by this release; the annotated `v0.1.0` tag exists
only locally and is not pushed.

## Release snapshot

- **Accepted locally:** R0 engineering foundation (`3cb8102`), R1 document
  ingestion, R2 semantic retrieval (conditional acceptance 2026-12-20), R3
  source-grounded analysis, R4 local review and approval, R5 security/
  reliability/evaluation (accepted 2026-12-22; evidence commit `7132c9b`,
  post-acceptance `pypdf` patch `49650a8` passed CI run `51154102184`), R6A
  FastAPI service boundary (`04f0a07`, accepted 2026-12-25) and R6B local
  Next.js UI (`9690144`, accepted 2026-12-26). R0–R6B are committed locally;
  the earlier R5 commits were pushed to the private repository, while R6A and
  R6B commits are not pushed. Nothing has been published or deployed.
- **R7 portfolio release (accepted locally 2026-12-26; final review returned
  ACCEPT WITH MINOR NOTES with notes addressed; local application commit and
  annotated local `v0.1.0` tag created locally, not pushed):** adds
  the MIT project licence and PEP 639 metadata, the fail-closed JavaScript
  dependency licence policy and third-party notices (ADR-0017), a checked-in
  reproducible live demo report for the existing synthetic NDA, JS inventory
  evidence, package-verifier allowances, offline tests, documentation polish
  and these refreshed `v0.1.0` release notes. R7 changes no API/UI, dependency
  version, lockfile, CI workflow or protected configuration.
- **Setup and release preparation (included through R5/R7):** single local
  launcher, bundled synthetic demo, intended-package and synthetic-input
  verification, and automated clean-install walkthrough.
- **R6A local release (accepted locally 2026-12-25 after independent review
  ACCEPT WITH MINOR NOTES, notes addressed; local application commit `04f0a07`
  on top of `a3d2e12`, not pushed):** local FastAPI `/api/v1` service boundary
  over the existing service facade and workflow service, loopback
  Host/Origin/CSRF/CORS and bounded-body controls, content-free errors, managed
  background workflow execution with polling, and `lexground serve`.
- **R6B local release (accepted locally 2026-12-26; implemented 2026-12-25;
  final review ACCEPT WITH MINOR NOTES, notes addressed; local application
  commit `9690144` on top of `04f0a07`, not pushed):** local-only
  Next.js/TypeScript/Tailwind workflow UI in `web/` consuming the R6A API
  directly on loopback (no API changes, no proxy), with `pnpm-lock.yaml`
  (lockfile v9; `next 15.5.31`, `react`/`react-dom 19.3.1`, overridden
  `postcss 8.5.35`, optional `sharp` ignored) and `pnpm-workspace.yaml`
  (`allowBuilds: esbuild: true`), health/sandbox/upload/list home, document
  provenance/index/retrieval/direct analysis/workflow creation, workflow
  polling/analysis/review/finalize screens, per-request nonce CSP and static
  security headers, loopback-validated API base URL, plain-text rendering, CSRF
  header/no credentials/no redirects, and bounded `localStorage` recent-run
  hints. Observed locally: install, typecheck, 41 Node unit + 8 component
  tests, production build, loopback HTTP/nonce/CSP smoke and local Chromium
  workflow smoke. Default Docker sandbox runtime and GitHub Actions CI for
  R6A/R6B/R7 remain unobserved; `pnpm audit --prod` on the final unchanged
  lockfile was user-observed as 0 vulnerabilities (agent shell has no DNS).

## What is included

- Local CLI workflow: `ingest`, `index`, `retrieve`, `analyze`, `run`,
  `run-status`, `review`, `finalize`, `config-check`, `pdf-sandbox-check` and
  `serve` (R6A, accepted locally 2026-12-25; commit `04f0a07`).
- Local `web/` Next.js/TypeScript/Tailwind workflow UI over the R6A API with
  pnpm lockfile/workspace, per-request nonce CSP and plain-text rendering
  (R6B accepted locally 2026-12-26; commit `9690144`; dependency install,
  typecheck, 41 Node unit + 8 component tests, production build and loopback
  HTTP/browser smoke observed; default Docker sandbox runtime and CI
  unobserved).
- Project licence and third-party notices: MIT `LICENSE` (`Copyright (c) 2026
  LexGround contributors`), PEP 639 metadata in `pyproject.toml`,
  `docs/THIRD_PARTY_NOTICES.md`, and the fail-closed JS dependency licence
  policy/checker `tools/check_js_licenses.py` (ADR-0017) with checked-in
  inventory `evals/reports/security/r7_js_licenses.json`.
- Reproducible demo evidence: `tools/report_demo.py` and checked-in
  `evals/reports/demo/r7_demo.json`, generated live with local `gpt-oss:20b`
  under explicit `process-only` mode through the bundled approval flow
  (pre-approval finalize blocked, explicit reviewer approval, finalized run
  with 1 deterministically verified citation on page 5 and 0 rejected claims).
- Default Docker PDF worker isolation with bounded memory, swap, processes,
  deadline, read-only filesystem, no external network and validated cleanup.
- Page-anchored ingestion with deterministic synthetic fixtures and frozen
  R1–R5 evidence reports plus R7 demo/JS-inventory evidence reports.
- Local review and approval workflow with append-only decisions and a
  fail-closed approval gate before report finalization.
- Single launcher: `./lexground` syncs the locked environment once, builds and
  caches the local PDF sandbox image, and dispatches the CLI.
- Bundled demo: `./lexground demo --model <installed-local-model>` ingests the
  checked-in synthetic NDA, runs lexical retrieval and analysis, verifies that
  finalization is blocked before approval, records an explicit local approval,
  and finalizes the report in a temporary data directory.
- Verification tools:
  - `python -m tools.verify_package_contents` checks the intended package file
    set (including `LICENSE` and the R7 demo/security reports) and confirms all
    checked-in PDFs and manifests are byte-identical to regeneration from the
    synthetic fixture generators.
  - `python -m tools.verify_clean_install` copies only intended files into a
    fresh temporary directory and automates sync, configuration check, sandbox
    preflight, synthetic ingestion, optional bundled demo, and offline tests.
  - `python tools/check_js_licenses.py` validates the live pnpm licence graph
    against the policy; `--verify-report` checks the frozen inventory offline.
  - `python -m tools.report_demo` reproduces the synthetic demo report with an
    explicit local model (and `--output <new-path>`).

## Quick start

Requirements: macOS or Linux, Python 3.13 via `uv`, and a reachable local Docker
engine for the default sandbox. Analysis requires an installed local loopback
Ollama model; no model downloads are performed automatically.

```sh
./lexground config-check
./lexground pdf-sandbox-check
./lexground ingest evals/datasets/corpus_v1/pdfs/nda_01.pdf
./lexground demo --model gpt-oss:20b
```

Clean-install check (use `--offline-sync` when dependencies and build backend
are already cached locally):

```sh
uv sync --locked
uv run --offline python -m tools.verify_package_contents
uv run --offline python tools/check_js_licenses.py --verify-report
uv run --offline python -m tools.verify_clean_install --offline-sync --model gpt-oss:20b
```

R7 evidence and reproduction (use a new `--output` path; live report generation
requires an installed local model and an explicitly trusted synthetic workflow;
`process-only` is shown only because Docker is unavailable on this machine and
is **not** the release default):

```sh
LEXGROUND_PDF_SANDBOX_MODE=process-only uv run --offline python -m tools.report_demo \
  --model gpt-oss:20b --output <new-report-path>
uv run --offline python tools/check_js_licenses.py   # requires pnpm store/graph
```

Set `LEXGROUND_PDF_SANDBOX_MODE=process-only` only for trusted synthetic
development without Docker; that mode has host-account access and is not the
release default. Docker PDF sandbox runtime success and GitHub Actions CI for
R6A/R6B/R7 are not observed/executed; see `docs/ACCEPTANCE.md` R7 for exact
evidence and limits. Project licence: MIT (`LICENSE`); third-party notices:
`docs/THIRD_PARTY_NOTICES.md`.

## Observed local verification (macOS arm64, 2026-12-22)

These are local observations on macOS arm64. GitHub Actions CI subsequently
executed on temporary pre-acceptance commit `a747405` (private repository,
run `51142826446`) and completed success for all three jobs;
native Linux x86-64 verification passed in the `native-linux-verify` job with
JSON `status: passed`, host Linux `x86_64`, kernel `7.0.0-1024-azure`, Docker
`29.4.2`, preflight `sandbox_ready: true`, image architecture `amd64`, lock
SHA-256 `6f1aaa83...90f80` matching `uv.lock`, sandbox test `passed: 1` and
`skipped: 0`.

| Check | Observed result |
|---|---|
| `uv run --offline ruff check .` / `ruff format --check .` / `mypy` | Passed; 103 source files type-check clean |
| `uv run --offline pytest -q -m "not llm and not e2e and not slow"` | 367 passed, 2 deselected in 37.95s |
| `uv run --offline pytest -q --basetemp <isolated> --junitxml=...` | 367 passed, 2 skipped (opt-in LLM and Docker e2e) in 38.41s |
| `actionlint .github/workflows/ci.yml` | Passed (exit 0) |
| `./lexground config-check` | `configuration ok` |
| `./lexground pdf-sandbox-check` | `sandbox_ready=true`, Docker backend, arm64 image, lock hash verified |
| `./lexground ingest evals/datasets/corpus_v1/pdfs/nda_01.pdf` | Ingested 6-page synthetic NDA with pypdfium2 5.16.0 / PDFium 161.0.8216.0 |
| `./lexground demo --model gpt-oss:20b` | Finalized after explicit review; pre-approval finalization blocked |
| `uv run --offline python -m tools.verify_package_contents` | Passed: 177 intended files, 21 synthetic PDFs, all three datasets byte-identical to generators |
| `uv run --offline python -m tools.verify_clean_install --model gpt-oss:20b` | Passed all phases in a fresh temporary copy, including offline suite; sync automatically fell back to local cache (`used_offline=true`); tests 367 passed, 2 deselected in 43.39s |
| `uv run --offline python tools/scan_secrets.py` / `tools/check_licenses.py` | Zero secret findings; all 63 installed dependencies allowlisted |

## Post-acceptance security remediation (2026-12-22)

GitHub Actions run `51150746026` on final R5 commit `7132c9b` passed the
quality gate and native Linux verification but failed the security audit at
`Audit locked Python dependencies`: newly published OSV advisory
`GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312` (published `2026-12-22T18:45:44Z`,
fixed in `pypdf 7.2.0`) affects dev-only `pypdf 6.21.4`. The runtime parser
`pypdfium2 5.16.0` is unchanged. The patch changes the dev constraint to
`pypdf>=7.2,<8` and the lock to `7.3.1` (only `pypdf` changed in `uv.lock`).

Observed locally after the patch: `uv lock --check` passed; `uv sync --locked
--offline` installed `pypdf 7.3.1`; ruff check/format, mypy, offline pytest
(`367 passed, 2 deselected in 41.96s`), package-content verification (177
files, 21 synthetic PDFs), secret scan (0 findings), license check (63
dependencies), `actionlint` and `git diff --check` passed. The patch was
committed as `49650a8` and pushed; GitHub Actions run `51154102184` completed
overall `success` for `Quality gate (offline)`, `Security audit (OSV, network)`,
and `Native Linux x86-64 PDF sandbox verification` on Linux `x86_64` with Docker
`29.4.2`, ready preflight, image architecture `amd64`, image lock SHA-256
`fe2b0e7c10f6703bf87c1c510299ebb4b3f89e1775e13f4185ed8e0c6dee29ad` matching
`uv.lock`, `sandbox_test.passed: 1`, and `skipped: 0`.

## R6B observed local verification (2026-12-25)

- `pnpm install --frozen-lockfile --offline` passed; `web/pnpm-lock.yaml` v9
  resolves `next 15.5.31`, `react`/`react-dom 19.3.1`, `postcss 8.5.35`
  (override; no `8.4.31`) and ignores optional `sharp`; pnpm 11 reported the
  lockfile passes supply-chain policies; `esbuild` install script explicitly
  allowed.
- `pnpm typecheck` passed; `pnpm test` passed **41 Node unit + 8 Vitest/Testing
  Library component tests**; `NEXT_TELEMETRY_DISABLED=1 pnpm build` passed with
  dynamic routes (`/`, `/documents/[docId]`, `/workflows/[runId]`, 35 kB
  middleware, no multiple-lockfile warning).
- Loopback HTTP smoke on `127.0.0.1:3000` observed HTTP 200 for all screens,
  unique per-request CSP nonce, all script tags nonced (0 nonceless), strict
  production CSP with `connect-src 'self' http://127.0.0.1:8000`, security
  headers, no `x-powered-by`, `Cache-Control: no-store`; invalid base URL
  returned a content-free `text/plain` HTTP 500 with `default-src 'none'`.
- Local Chromium smoke (temporary `http://127.0.0.1:8001` API override because
  port 8000 was occupied by unrelated `omlx-server`; temporary FastAPI instance
  with explicit `LEXGROUND_PDF_SANDBOX_MODE=process-only` and trusted synthetic
  `nda_01.pdf`, embedding `nomic-embed-text:latest` and generation
  `gpt-oss:20b`) observed health, upload/list, provenance, lexical/semantic
  retrieval, index build (`ready`, 11 chunks/points, 768 dims), direct analysis
  with 1 verified citation, workflow create/poll to `needs_review`, explicit
  approval as `Synthetic Reviewer`, explicit finalization, bounded `localStorage`
  hint only, 0 scripts without nonce and loopback-only requests with no CSP
  violations. Default Docker sandbox returned 503 `pdf_sandbox_unavailable`
  because Docker is unavailable locally; Docker sandbox success is not claimed.
- JS license inventory (counts corrected from the fresh R7 inventory): 140
  unique packages total (MIT 120, Apache-2.0 6, ISC 4, BSD-2-Clause 2,
  BSD-3-Clause 2, MPL-2.0 2, 0BSD 1, BlueOak-1.0.0 1, CC-BY-4.0 1, MIT-0 1);
  production 15 after ignoring `sharp` (MIT 10, Apache-2.0 1, BSD-3-Clause 1,
  ISC 1, 0BSD 1, CC-BY-4.0 1), with only `caniuse-lite` CC-BY-4.0 outside the
  Python allowlist; dev includes MIT-0, BlueOak-1.0.0 and MPL-2.0
  (`lightningcss`). R7 declares the policy/NOTICE and checked-in inventory.
  `pnpm audit --prod` on the final unchanged lockfile was user-observed in an
  online terminal as **0 vulnerabilities**; agent shell has no DNS.
- Final Python/repository checks: `tests/test_web_security.py` **10 passed**;
  full offline pytest **457 passed, 2 deselected in 47.81s**; ruff check/format
  (150 files) and mypy (118 source files) passed; secret scan **0 findings**;
  Python license check **70 dependencies allowlisted**; package verification
  **243 files, 21 synthetic PDFs**; `git diff --check` passed; clean-install
  `--skip-docker` passed (457 passed, 2 deselected in 51.82s; Docker phase skipped).
- **Final review:** full independent read-only `reviewer` review on 2026-12-26
  returned **ACCEPT WITH MINOR NOTES** (no blockers/material defects; prior
  provider-limit attempt retried successfully); all minor notes were addressed
  and final gates rerun. The reviewer was read-only and did not execute tests
  or builds.
- **Not observed:** GitHub Actions CI for R6B, Docker PDF sandbox runtime
  success, push, tag, publication or deployment. (User acceptance and the
  separate local application commit `9690144` were completed on 2026-12-26.)

## R7 observed local verification (2026-12-26; post-remediation rerun)

- `uv lock --check` passed (`Resolved 73 packages in 2ms`); ruff check passed;
  ruff format check **158 files already formatted**; mypy **no issues in 122
  source files**; offline pytest **477 passed, 2 deselected in 44.01s**.
- `tools/scan_secrets.py` **0 findings**; `tools/check_licenses.py` **70
  dependencies allowlisted**; `verify_package_contents` passed **254 files, 21
  synthetic PDFs**, all three datasets byte-identical; `git diff --check`
  passed.
- `tools/check_js_licenses.py --verify-report` and live check passed: **140
  unique packages** (15 production, 125 development-only), all allowed;
  checked-in report SHA-256 `34f59d43...885c0c`.
- Web gates on the unchanged graph: `pnpm install --frozen-lockfile --offline`
  (`Already up to date`, pnpm 11.28.9), `pnpm typecheck`, `pnpm test` **41 Node
  unit + 8 component tests**, `NEXT_TELEMETRY_DISABLED=1 pnpm build` (Next.js
  15.5.31 dynamic routes, middleware 35 kB); no lockfile changes.
- `gitleaks` candidate-snapshot scan with `.gitleaks.toml` — `no leaks found`;
  `.gitleaks.toml` allowlists only the exact `tools/scan_secrets.py`
  source-manifest line for `evals/reports/demo/r7_demo.json`.
- Live demo report `evals/reports/demo/r7_demo.json` (SHA-256
  `b0884145...fc6d8`; regenerated after sandbox-validation hardening) generated
  under explicit `process-only` with local `gpt-oss:20b`: pre-approval finalize
  blocked (`exit 1`, `approval_required`), explicit `Local demo reviewer`
  approval, finalized run `run_048e41cd43de4255a76a2600928f4174`, draft
  `2ccbad97...8628f`, 1 answered claim, 0 rejected claims, 1 verified citation
  (page 5, `normalized_match`, `review_required`), `git_dirty: true` over
  `9690144`, `docker_sandbox_runtime_observed: false`; the suite asserts the
  stored source fingerprint equals the current tree.
- `verify_clean_install --offline-sync --skip-docker --model gpt-oss:20b
  --verbose` passed: 254 files/21 PDFs copied, offline sync (71 packages),
  config/ingest passed, demo `run_e43735204dce44b88f0d136797bec4d9` (draft
  `3968122d...1642`) finalized with pre-approval block, offline tests **477
  passed, 2 deselected in 47.56s**, sandbox phase skipped.
- Explicit `LEXGROUND_PDF_SANDBOX_MODE=process-only ./lexground demo --model
  gpt-oss:20b` passed 5/5 steps: finalized
  `run_fe6d7224c36f4dd9b0bdba115b08135b`, draft `d0fd4135...a241df`, pre-approval
  finalize blocked. Docker was unavailable; default sandbox remains `required`
  and Docker runtime success is not claimed.
- An earlier clean-install rerun exposed a test-only Git metadata assumption in
  `tests/test_report_demo.py` (fresh copy has no `.git`); the test injects
  deterministic Git state and adds a fail-closed `_git_state` test. After the
  final-review minor notes, sandbox validation was hardened in
  `tools/report_demo.py` and the live report regenerated; the suite now asserts
  the stored source fingerprint equals the current `source_fingerprint()`.
- **Final review:** final independent read-only `reviewer` review returned
  **ACCEPT WITH MINOR NOTES** (no blockers or material defects; reviewer could
  not execute shell/tests/builds). All minor notes were addressed
  (source-fingerprint currentness assertion, sandbox validation symmetry
  hardening with regenerated report, third-party notice precision) and gates
  rerun. R7 was accepted locally on 2026-12-26; the separate local application
  commit and annotated local `v0.1.0` tag were created locally and are not
  pushed.
- **Not observed:** GitHub Actions CI for R6A/R6B/R7, Docker PDF sandbox
  runtime success, agent-run `pnpm audit --prod` (no DNS; final unchanged
  lockfile user-observed 0 vulnerabilities), push, tag, publication or
  deployment.

## Open items at the v0.1.0 checkpoint

- **R5 release accepted locally on 2026-12-22:** the Debian residual risk was
  conditionally accepted on 2026-12-22 under the documented synthetic-only,
  required local-sandbox and 30-day-review conditions; native Linux x86-64
  `tools.verify_r5_native_linux` passed in GitHub Actions run `51142826446` on
  temporary commit `a747405`; the separate final local evidence/documentation
  commit was authorized. The Debian baseline review remains due by 2027-01-21
  (or earlier on upstream fixes).
- **CI workflow:** the approved edit was applied to `.github/workflows/ci.yml`:
  `uv 0.14.0` pin, a separate `security-audit` job running
  `tools.audit_dependencies` and `tools.audit_pdf_base --baseline
  evals/reports/security/r5_accepted_debian_baseline.json` (accepted baseline
  findings return exit 0; new advisories or scanner failure fail the job), and
  a `native-linux-verify` job running `tools.verify_r5_native_linux`.
  `actionlint` passed. GitHub Actions run `51142826446` on `a747405` completed
  success for all three jobs; the live baseline audit against Docker/OSV passed
  in that run. Run `51150746026` on `7132c9b` failed only the Python dependency
  audit on a newly published dev-only `pypdf` advisory; patch commit `49650a8`
  to `7.3.1` passed all three jobs in run `51154102184`. Baseline expiry
  (2027-01-21) is a manual review obligation, not mechanically enforced by the
  gate.
- **R5 acceptance and commit authorization:** the R5 candidate (including the
  setup/release-preparation files and CI edit) is in temporary pre-acceptance
  commit `a747405`; R5 was accepted locally on 2026-12-22 and the separate
  final local evidence/documentation commit `7132c9b` was created and pushed
  (excluding the user's uncommitted `opencode.jsonc` change). Run
  `51150746026` on `7132c9b` failed only the security audit on a new dev-only
  `pypdf` advisory; patch commit `49650a8` (`pypdf 7.3.1`) passed all three
  jobs in run `51154102184`.
- **R6A and R6B (accepted locally):** R6A FastAPI service boundary was accepted
  locally on 2026-12-25 after independent review ACCEPT WITH MINOR NOTES (notes
  addressed); its separate local application commit `04f0a07` is not pushed.
  R6B Next.js/TypeScript/Tailwind UI was implemented locally on 2026-12-25 and
  accepted locally on 2026-12-26 after final independent review ACCEPT WITH
  MINOR NOTES (notes addressed); separate local application commit `9690144`
  on top of `04f0a07` is not pushed. R6B observed install, typecheck, 41 Node
  unit + 8 component tests, production build, loopback HTTP/nonce/CSP smoke and
  local Chromium workflow smoke (explicit trusted-synthetic `process-only` API
  because Docker was unavailable); default Docker sandbox runtime success and
  GitHub Actions CI for R6A/R6B are unobserved.
- **R7 portfolio release (accepted locally 2026-12-26; final review returned
  ACCEPT WITH MINOR NOTES with notes addressed; local application commit and
  annotated local `v0.1.0` tag created locally, not pushed):** MIT `LICENSE`
  (`Copyright (c) 2026 LexGround contributors`) and PEP 639 metadata; fail-closed
  JS dependency licence policy/checker in `tools/check_js_licenses.py`,
  ADR-0017 and `docs/THIRD_PARTY_NOTICES.md`; checked-in JS inventory
  `evals/reports/security/r7_js_licenses.json` (SHA-256 `34f59d43…885c0c`, 140
  packages: 15 production, 125 development-only); checked-in live demo report
  `evals/reports/demo/r7_demo.json` (SHA-256 `b0884145…fc6d8`) generated with
  local `gpt-oss:20b` under explicit `process-only` mode, recording the blocked
  pre-approval finalize (`exit 1`, `approval_required`), explicit `Local demo
  reviewer` approval, finalized run
  `run_048e41cd43de4255a76a2600928f4174`, 1 answered claim/verified citation
  (page 5, `normalized_match`, `review_required`), 0 rejected claims and
  `docker_sandbox_runtime_observed: false`; package-verifier allowances,
  offline tests and documentation polish. Local verification observed: 477
  offline tests, package verifier 254 files/21 PDFs, JS live/offline checks,
  web install/typecheck/41+8 tests/build, clean-install
  (`--offline-sync --skip-docker --model gpt-oss:20b`) 477 tests and finalized
  demo `run_e43735204dce44b88f0d136797bec4d9`, explicit `process-only` launcher
  demo run `run_fe6d7224c36f4dd9b0bdba115b08135b`. Final independent read-only
  review returned ACCEPT WITH MINOR NOTES (no blockers/material defects; reviewer
  could not execute tests/builds); notes addressed. GitHub Actions CI for R7 is
  unexecuted (protected workflow unchanged), Docker sandbox runtime is
  unobserved locally, `pnpm audit --prod` by the agent was not run (user-observed
  0 vulnerabilities on the unchanged lockfile), and `hatchling` remains
  unpinned. The local R7 commit and annotated local `v0.1.0` tag were created
  after separate explicit approval; push, publication and deployment are not
  authorized and none has been performed.
- **Build backend:** `hatchling` is resolved by uv's isolated build environment
  outside `uv.lock`. The v0.1.1 patch pins its version in `pyproject.toml`.
- **Configuration history:** At R7, the active service used six outdated
  permission and policy entries. A configuration reload on 27 December
  resolved these discrepancies. Updating the protected reviewer prompt
  requires a separate decision.
- **Security and product limits:** synthetic documents only; not legal advice;
  no autonomous legal decisions; Docker sandbox is the release default; local
  embedded Qdrant is single-process; local review is single-user; remote
  model providers and external transmission are prohibited.
- **Synthetic fixtures only:** the repository contains no confidential
  client documents; every checked-in PDF is regenerated byte-identically from
  the synthetic fixture generators during package verification.

## Tag checklist (local tag created; publication approval still required)

- [x] Approve the version `0.1.0` and annotated local tag name `v0.1.0`
      (approved and created locally on 2026-12-26).
- [x] Complete R5 release acceptance (accepted locally on 2026-12-22).
- [x] Complete R6A acceptance (accepted locally on 2026-12-25; commit `04f0a07`, not pushed).
- [x] Complete R6B acceptance (accepted locally 2026-12-26 after final
      independent review ACCEPT WITH MINOR NOTES and notes were addressed;
      separate local application commit `9690144` created; Docker sandbox
      runtime and CI still unobserved).
- [x] Decide the project licence (MIT approved 2026-12-26; `LICENSE` and PEP 639
      metadata) and JS dependency licence policy/NOTICE (ADR-0017,
      `docs/THIRD_PARTY_NOTICES.md`, checked-in JS inventory); declaration does
      not grant publication authorization.
- [x] Complete R7 acceptance after final independent read-only review ACCEPT
      WITH MINOR NOTES (notes addressed); authorize and create the local R7
      commit separately (not pushed).
- [x] Pin `hatchling` before public release. The v0.1.1 candidate builds with 1.33.0.
- [ ] Authorize publication/push/deployment separately; only then prepare
      release publication (none is authorized by these notes).
- [x] Create an annotated local tag `v0.1.0` after explicit tag approval and
      R7 acceptance (created locally; do not push, publish or deploy without
      separate authorization).
