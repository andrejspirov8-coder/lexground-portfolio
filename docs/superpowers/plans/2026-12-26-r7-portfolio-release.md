# R7 Portfolio Release Implementation Plan

> **For agentic workers:** Execute the checklist sequentially in the current session unless independent task dispatch is available. Steps use checkbox (`- [ ]`) syntax for tracking. One approved release at a time; stop for explicit acceptance, commit and tag approval.

**Goal:** Complete LexGround R7 portfolio release implementation and verification on top of R6B commit `9690144`: MIT licence, fail-closed JS dependency licence policy/NOTICE, checked-in reproducible live demo report, documentation polish and release notes for `v0.1.0`, followed by final independent read-only review and a stop for explicit user approval before local commit/tag.

**Architecture:** Reuse the bundled `tools/demo.py` approval flow via a recording runner in `tools/report_demo.py` to freeze one live local-model demo run (pre-approval gate, hash-bound approval, finalized `RunView`, verification/citations) under `evals/reports/demo/`. Add `tools/check_js_licenses.py` with explicit production/dev-only allow policies, live `pnpm licenses list` inventory validation and a checked-in security inventory report. Add `LICENSE`, `docs/THIRD_PARTY_NOTICES.md`, ADR-0017, package-verifier allowances and offline tests pinning report/inventory/input integrity. Keep Docker/CI/hatchling/publication gates truthful and separate.

**Tech Stack:** Python 3.13, Pydantic v2, pytest, ruff, mypy strict, uv, pnpm 11/Node 26 (local web inventory only), existing local Ollama `gpt-oss:20b`.

## Global Constraints

- Work only in the existing workspace on top of `9690144`; no push, tag, publication, deployment or commit until separately approved; no dependency/lockfile changes; no API/UI changes; no CI workflow, `opencode.jsonc` or protected reviewer-prompt edits.
- No secrets/client data; only synthetic inputs; loopback-only model endpoints; no model downloads.
- Docker is unavailable locally: use explicit `LEXGROUND_PDF_SANDBOX_MODE=process-only` / `verify_clean_install --skip-docker` with trusted synthetic data only and record default Docker runtime as locally unobserved.
- Agent shell has no DNS: do not claim network `pnpm audit`/OSV checks; record user-observed `pnpm audit --prod` 0 vulnerabilities on the final unchanged lockfile.
- Never claim unrun checks passed; `hatchling` remains unpinned documented public-release gate; GitHub Actions CI for R6A/R6B/R7 remains unexecuted; protected reviewer prompt/`verify_opencode.py` issue remains separate config decision.

## Tasks

### Task 1 — Design spec, plan and baseline

**Files:** `docs/superpowers/specs/2026-12-26-r7-portfolio-release-design.md`, `docs/superpowers/plans/2026-12-26-r7-portfolio-release.md`.

- [x] Confirm clean baseline at `9690144` and inspect existing demo/verifier/licence/report tooling.
- [x] Record approved R7 design decisions, evidence limits and verification plan; no R7 artifact exists yet.

### Task 2 — Live demo report tooling and tests

**Files:** `tools/report_demo.py`, `tests/test_report_demo.py`, `evals/reports/demo/r7_demo.json`.

- [x] Add `tools/report_demo.py` reusing `tools/demo.py` (`run_demo`) with a recording runner in a temporary data directory; require explicit `--model` (or `LEXGROUND_GENERATION_MODEL`); capture ingest/run/blocked-finalize/review/finalized payloads.
- [x] Validate invariants fail-closed: finalized status, analysis answered/verified citations, generation model matches requested tag and digest present, draft hash equals run/review/finalize draft, review approve with expected reviewer/draft, pre-approval finalize exit 1/error code `approval_required`, document ID/hash match checked-in synthetic NDA; record sandbox mode and `docker_runtime_observed=false` when `process-only`.
- [x] Build report metadata: schema/report id, generated_at, command, platform/Python, git commit/dirty/branch, source fingerprint, input/lock hashes (`uv.lock`, `pyproject.toml`, PDF, corpus manifest, `web/pnpm-lock.yaml`), model identity/digest/server/options/prompt/schema, workflow proof, finalized `RunView`, verification summary and citations, limitations/reproduce command; write atomically and support `--data-dir`.
- [x] Generate live checked-in report with `LEXGROUND_PDF_SANDBOX_MODE=process-only uv run --offline python -m tools.report_demo --model gpt-oss:20b --output evals/reports/demo/r7_demo.json`; inspect output and confirm approval gate/verified citations.
- [x] Add offline tests: frozen report SHA-256 pin, schema/invariants, current PDF/`uv.lock`/`pyproject.toml`/`web/pnpm-lock.yaml` hashes match report, source/report provenance, replay/tamper rejection and validation unit tests with synthetic payloads.

### Task 3 — Project licence, JS licence policy, NOTICE and inventory

**Files:** `LICENSE`, `pyproject.toml`, `docs/adr/0017-r7-portfolio-release.md`, `tools/check_js_licenses.py`, `tests/test_js_licenses.py`, `evals/reports/security/r7_js_licenses.json`, `docs/THIRD_PARTY_NOTICES.md`.

- [x] Add MIT `LICENSE` (`Copyright (c) 2026 LexGround contributors`) and `pyproject.toml` PEP 639 metadata; verify `uv lock --check` stays valid.
- [x] Write ADR-0017 covering MIT licence approval, JS production/dev-only licence policy, CC-BY-4.0 `caniuse-lite` attribution, dev-only MPL-2.0 `lightningcss*`/MIT-0/BlueOak-1.0.0 scope, fail-closed GPL/AGPL/LGPL/unknown rules, inventory report, demo report provenance and unobserved Docker/CI/hatchling/publication limits.
- [x] Implement `tools/check_js_licenses.py`: SPDX-style expression parser (fail closed on unknown/`WITH`/disallowed/ambiguous), scope-aware policy evaluator, live `pnpm licenses list --json` + `--prod` collection/classification, report builder/validator with workspace/lock/package hashes, `--write-report`/verify/offline report mode and content-free failures.
- [x] Run live checker and write `evals/reports/security/r7_js_licenses.json` (expected 140 unique installed packages: production 15, dev-only 125; package counts license totals); inspect.
- [x] Write `docs/THIRD_PARTY_NOTICES.md` with production table (15 packages, versions/licences/homepages), CC-BY-4.0 caniuse-lite attribution, dev-only exceptions table (`@csstools/color-helpers 5.1.0` MIT-0, `graceful-fs 4.2.12` BlueOak-1.0.0, `lightningcss 1.33.0` + `lightningcss-darwin-arm64 1.33.0` MPL-2.0), Python licence note and MIT scope.
- [x] Add offline tests: policy allow/deny cases (GPL/AGPL/LGPL/unknown/compound/WITH, CC-BY scope, MPL lightningcss-only, production rejects dev-only), report frozen hash, counts, lock/package/workspace hash match, tamper rejection, notice covers all production packages and required attribution.

### Task 4 — Package verifier and offline tests

**Files:** `tools/verify_package_contents.py`, `tests/test_package_contents.py`.

- [x] Add `LICENSE` to top-level allowlist and `demo` to report kinds; keep existing path/PDF/secret/regeneration checks.
- [x] Update/extend tests to assert `LICENSE`, `docs/THIRD_PARTY_NOTICES.md`, `tools/report_demo.py`, `tools/check_js_licenses.py`, `evals/reports/demo/r7_demo.json`, `evals/reports/security/r7_js_licenses.json` allowed and disallowed artifacts rejected.
- [x] Run package verifier; confirm all three synthetic datasets remain byte-identical (21 PDFs unchanged).

### Task 5 — Documentation polish, acceptance and release notes

**Files:** `README.md`, `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/THREAT_MODEL.md`, `docs/EVALUATION.md`, `docs/PROJECT_STATE.md`, `docs/ACCEPTANCE.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/RELEASE_NOTES.md`, `AGENTS.md`, `web/README.md`.

- [x] Update status/roadmap/quickstart/licence/NOTICE/demo-report/JS-licence-check references across README and web README; remove stale undeclared project licence/JS policy statements; correct JS licence counts with fresh inventory; preserve historical R1–R6B evidence and release boundaries.
- [x] Update PRD/ARCHITECTURE/THREAT_MODEL/EVALUATION with R7 artefacts, licence posture, inventory/demo provenance, synthetic-only/process-only limitations, remaining risks (hatchling, Docker runtime, CI, protected reviewer config).
- [x] Add R7 section to ACCEPTANCE with observed local verification, unobserved items and unchecked pending review/acceptance/commit/tag/publication; update PROJECT_STATE and IMPLEMENTATION_PLAN R7 status/release path.
- [x] Refresh RELEASE_NOTES for `v0.1.0`: R7 implemented candidate pending review/acceptance, MIT licence declared, JS policy/NOTICE, demo report, observed local evidence, open gates (R7 acceptance, commit/tag approval, publication authorization, hatchling, Docker runtime, R6A–R7 CI, protected config), tag checklist unchecked only where approval is still pending.
- [x] Update AGENTS.md governance current release boundary to R7 implemented candidate pending review/acceptance; keep no push/publication without explicit approval.

### Task 6 — Full verification, independent review and approval stop

**Files:** all R7 files; evidence recorded in `docs/ACCEPTANCE.md`, `docs/PROJECT_STATE.md`, `docs/RELEASE_NOTES.md`.

- [x] Run full Python gates: `uv lock --check`, ruff check/format, mypy, offline pytest, secret scan, Python licence check, package verifier, `git diff --check`, `check_js_licenses.py --verify-report` and live check.
- [x] Run web gates: `pnpm install --frozen-lockfile --offline`, `pnpm typecheck`, `pnpm test`, `NEXT_TELEMETRY_DISABLED=1 pnpm build`; record results; no lockfile changes.
- [x] Run clean-install `uv run --offline python -m tools.verify_clean_install --offline-sync --skip-docker --model gpt-oss:20b --verbose` and explicit process-only launcher/demo smoke; record Docker phase skipped truthfully.
- [x] Record exact observed outputs/results in R7 acceptance/state/release notes; do not claim Docker runtime, R6A–R7 CI, agent-run network audit, tag/push/publication.
- [x] Request final independent read-only `reviewer` review (returned ACCEPT WITH MINOR NOTES, no blockers/material defects; reviewer could not execute shell/tests/builds); address minor notes (source-fingerprint currentness test, sandbox validation symmetry with regenerated report, notice precision) and rerun affected/full gates; update docs truthfully.
- [x] Stop for explicit user R7 acceptance, then only if separately authorized create local R7 commit and annotated local `v0.1.0` tag; no push, publication or deployment. (User accepted R7 and authorized local completion on 2026-12-26; local R7 application commit and annotated local `v0.1.0` tag created; not pushed.)
