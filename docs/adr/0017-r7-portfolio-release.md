# ADR-0017 — R7 portfolio release: MIT licence, JS dependency policy and reproducible demo report

**Status:** Implemented and accepted locally as the R7 portfolio release on
2026-12-26; final independent read-only review returned ACCEPT WITH MINOR NOTES
(no blockers or material defects; reviewer could not execute shell/tests/builds)
and all minor notes were addressed (source-fingerprint currentness assertion,
sandbox validation symmetry hardening with regenerated demo report, third-party
notice precision). The separate local R7 application commit and annotated local
`v0.1.0` tag were created locally after explicit approval. Nothing is pushed,
published or deployed. Docker PDF sandbox runtime success and CI for R6A/R6B/R7
have not been observed locally.

**Date:** 2026-12-26.

## Context

R7 is the final roadmap release on top of locally accepted R6B commit
`9690144`. R6B left three release blockers: no declared project licence, no
formal JavaScript dependency licence policy/NOTICE for the pnpm graph, and no
checked-in reproducible evidence report that exercises the local approved demo
flow with citation verification and human approval. R7 closes those items,
polishes documentation and prepares `v0.1.0` release notes without adding
product features, changing dependencies or lockfiles, changing the API/UI,
editing CI workflows or authorizing publication.

The local release environment has two truthful-evidence limits:

- The Docker daemon/socket is unavailable on this machine, so the default
  Docker PDF sandbox runtime (`LEXGROUND_PDF_SANDBOX_MODE=required`) is not
  observed locally. Demo/clean-install verification uses explicit
  `process-only` / `--skip-docker` with trusted synthetic data only; the
  release default stays `required` and Docker remains the documented runtime
  for untrusted input.
- The agent shell has no DNS, so `pnpm audit --prod` and remote registry/OSV
  checks cannot be rerun here. The final unchanged lockfile has a
  user-observed `pnpm audit --prod` result of 0 vulnerabilities. R7 introduces
  no dependency or lockfile changes.

## Decision

### 1. Project licence

- Declare the MIT License in top-level `LICENSE` with copyright
  `2026 LexGround contributors`.
- Declare PEP 639 metadata in `pyproject.toml`:
  `license = "MIT"` and `license-files = ["LICENSE"]`.
- MIT applies to original LexGround source code and documentation only;
  third-party dependencies retain their own licences. Declaring a licence is
  not publication authorization.
- `hatchling` remains unpinned in `[build-system]` per the approved scope; this
  remains a documented public-release gate alongside publication approval.

### 2. JavaScript dependency licence policy and verification

`tools/check_js_licenses.py` implements a fail-closed policy over the installed
pnpm graph (`pnpm licenses list --json` and `--prod`):

- **Production allowlist:** MIT, ISC, BSD-2-Clause, BSD-3-Clause, Apache-2.0
  and 0BSD. CC-BY-4.0 is allowed **only** for the `caniuse-lite` data package,
  with attribution in `docs/THIRD_PARTY_NOTICES.md`.
- **Development-only additions:** MIT-0 and BlueOak-1.0.0; MPL-2.0 is allowed
  only for `lightningcss` and its platform packages (`lightningcss-*`).
- **Fail closed:** GPL/AGPL/LGPL/SSPL/EUPL/BUSL, production use of dev-only
  licences, CC-BY-4.0 on any other package, MPL-2.0 outside `lightningcss*`,
  unknown identifiers, `WITH` qualifiers, malformed/empty expressions and
  compound expressions containing any disallowed or unknown term are rejected.
  SPDX licence identifiers are matched case-insensitively; `AND`/`OR` operators
  are uppercase.
- Optional `sharp`/libvips (LGPL-3.0-or-later) remains excluded from the
  resolved graph by `ignoredOptionalDependencies: [sharp]` in
  `web/pnpm-workspace.yaml`.
- The checker validates the live inventory and can write an atomically
  generated machine-readable report. The checked-in report
  `evals/reports/security/r7_js_licenses.json` records package
  name/version/licence/scope, pnpm/Node versions, platform/Python, workspace
  `package.json`/`pnpm-lock.yaml`/`pnpm-workspace.yaml` SHA-256 hashes, counts
  and the policy summary. `--verify-report` verifies the report offline against
  the current policy and workspace hashes. Failures are content-free.
- Platform-specific optional binaries not installed on macOS arm64 (for example
  `@esbuild/*`, `@rollup/rollup-*`, other `@next/swc-*`, `lightningcss-*` and
  `@tailwindcss/oxide-*` entries in the frozen lockfile) are covered by the
  frozen lockfile hash and reviewed same-family licence rules; the installed
  macOS arm64 inventory is 140 unique `name@version` packages (15 production,
  125 development-only, with the 7 production packages that also appear in the
  full list classified as production). Observed licence totals: MIT 120,
  Apache-2.0 6, ISC 4, BSD-2-Clause 2, BSD-3-Clause 2, MPL-2.0 2, 0BSD 1,
  BlueOak-1.0.0 1, CC-BY-4.0 1, MIT-0 1. This corrects earlier R6B prose counts
  (MIT 118 / 138 sum) that were inconsistent with the observed 140 packages.

`docs/THIRD_PARTY_NOTICES.md` records the MIT scope, the 15 production packages
with versions/licences, CC-BY-4.0 attribution for `caniuse-lite`, the reviewed
dev-only exception packages, and the relationship to the Python licence check.
Offline tests pin the report SHA-256, validate every entry, reject policy
violations/tampering/hash drift and require notice coverage of all production
packages plus the required attribution.

### 3. Reproducible synthetic demo report

- `tools/report_demo.py` reuses the bundled `tools/demo.py` approval flow with a
  recording runner in a temporary data directory, requires an explicit model
  tag (`--model` or `LEXGROUND_GENERATION_MODEL`) and fails closed unless all
  invariants hold.
- Input is the existing synthetic
  `evals/datasets/corpus_v1/pdfs/nda_01.pdf`
  (SHA-256 `1aa4349a…041b06`, 6 pages), question
  `What is the confidentiality period?`, method `lexical`, reviewer
  `Local demo reviewer`, local model `gpt-oss:20b`.
- The checked-in report `evals/reports/demo/r7_demo.json` records the schema and
  report ID, UTC generation timestamp, actual command, platform/Python, Git
  commit/branch/dirty flag, canonical source fingerprint (69 files), input/lock
  hashes (PDF, corpus manifest, `uv.lock`, `pyproject.toml`, `web/pnpm-lock.yaml`,
  `web/package.json`, `web/pnpm-workspace.yaml`), sandbox mode and Docker
  observation flag, model identity/digest/server/prompt/schema/options,
  workflow IDs/question hashes, pre-approval finalization gate proof
  (`exit_code: 1`, `approval_required`), draft/review hashes, the full finalized
  `RunView` (analysis, generation metadata, claims, citations, verification
  summary, review/finalization timestamps), and top-level result summary.
- The report was generated from the uncommitted R7 working tree on top of
  `9690144` (`git.dirty: true`) and is not rewritten to appear clean, because
  the tooling and licence changes are part of the R7 evidence. Locally observed
  run: `run_048e41cd43de4255a76a2600928f4174`, draft SHA-256
  `2ccbad97…8628f`, model digest `f38aa0c5…56fdfe`, Ollama `0.40.25`,
  `prompt_version r3-analysis-v1`, one answered claim and one deterministically
  verified citation (page 5, `normalized_match`) with zero rejected claims. The
  report was regenerated after the final-review note hardening sandbox
  mode/runtime/limitation validation symmetry in `tools/report_demo.py`; it
  records report SHA-256
  `b088414540a981545eb40cebdefb9b48385b6caac9d5b2e3ae4fe4480fcfc6d8`.
  The report records `LEXGROUND_PDF_SANDBOX_MODE=process-only` and
  `docker_sandbox_runtime_observed: false`; the default Docker runtime is not
  claimed.
- Offline tests pin the report SHA-256, check all invariants, current workspace
  input hashes and that the stored source fingerprint equals the current tree's
  `source_fingerprint()`, reject tampered reports (including sandbox
  mode/runtime/limitation mismatches) and exercise capture/report building with
  a fake runner so the offline suite needs no Ollama server.

### 4. Package verifier and documentation

- `tools/verify_package_contents.py` allows top-level `LICENSE` and report kind
  `demo` (`evals/reports/demo/*.json`) while preserving all existing path, PDF,
  binary, secret and synthetic-dataset byte-identity checks.
- R7 updates README, PRD, ARCHITECTURE, THREAT_MODEL, EVALUATION, PROJECT_STATE,
  ACCEPTANCE, IMPLEMENTATION_PLAN, AGENTS.md, RELEASE_NOTES and `web/README.md`
  with R7 evidence and truthful unexecuted/unobserved items.

## Alternatives considered

- **No project licence / all-rights-reserved default** — rejected; the approved
  portfolio release requires an explicit MIT licence and attribution notices.
- **Blanket allowlist for every observed JS licence** — rejected; MPL-2.0,
  MIT-0, BlueOak-1.0.0 and CC-BY-4.0 are scoped to reviewed packages/scopes so a
  new dependency with the same licence fails unless it is deliberately added.
- **Hand-maintained JS package table only** — rejected; a live checker plus a
  script-generated, hash-pinned inventory report gives reproducible evidence and
  offline drift detection without requiring pnpm in offline tests.
- **Regenerate the demo report at commit time to hide `dirty: true`** — rejected;
  the report truthfully records the working-tree generation context, and the
  report SHA is pinned in tests. The final commit hash belongs in Git history
  and release notes, not in a fabricated clean report.
- **Rerun live model evaluation and report benchmark metrics in R7** — rejected;
  R7 freezes one reproducible demo run only. Model output is non-deterministic
  and is not a benchmark or legal advice.

## Consequences and limits

- MIT is declared for original LexGround code/docs; third-party licences remain
  in their packages and are summarized in `docs/THIRD_PARTY_NOTICES.md`.
- The JS inventory report reflects the macOS arm64 installed graph and the
  unchanged frozen lockfile; production deployments on other platforms must
  re-run `tools/check_js_licenses.py` (live `pnpm` required) and keep the same
  package-family policy, or explicitly review any new package.
- The demo report is a single local synthetic run with a non-deterministic
  model; rerunning may yield a different answer, run ID and timestamps. It
  demonstrates the approval gate, hash-bound review, verification and citation
  provenance and is not a benchmark or legal advice. Default Docker sandbox
  runtime remains locally unobserved; the clean-install Docker phase remains
  skipped locally.
- `pnpm audit --prod`/OSV were not rerun by the agent (no DNS); the final
  unchanged lockfile result of 0 vulnerabilities is user-observed. GitHub
  Actions CI is unexecuted for R6A, R6B and R7 because the protected workflow is
  unchanged. The stale protected `.opencode/agents/reviewer.md` prompt and
  `tools/verify_opencode.py` 6-rule mismatch remain separate configuration
  decisions, as does the unpinned `hatchling` build backend and publication
  authorization.
- Final independent read-only review returned ACCEPT WITH MINOR NOTES (no
  blockers or material defects; reviewer could not execute shell/tests/builds)
  and the minor notes were addressed and gates rerun. R7 was accepted locally
  on 2026-12-26; the separate local R7 application commit and annotated local
  `v0.1.0` tag were created locally. Push, publication and deployment require
  separate explicit approval and none is performed by this ADR.
