# R7 — Portfolio release design

**Date:** 2026-12-26
**Status:** Approved by the user on 2026-12-26 for implementation. R7 was accepted locally on 2026-12-26 after final independent review returned ACCEPT WITH MINOR NOTES (notes addressed); the separate local R7 application commit and annotated `v0.1.0` tag were created locally. Nothing is pushed, published or deployed.
**Scope:** R7 only — reproducible synthetic demo evidence, project and JS dependency licence policy, documentation polish, release notes/tag preparation, verification and final independent read-only review. No new product features, no API/UI changes, no dependency graph changes, no CI workflow edits, no push/tag/publication.

## 1. Goal

Close the final roadmap release on top of locally accepted R6B commit `9690144`:

- declare the approved MIT project licence;
- turn the recorded JS licence inventory into a fail-closed policy and third-party notice;
- check in a reproducible live demo report for the existing synthetic
  `nda_01.pdf`, generated through the bundled demo flow with the local
  `gpt-oss:20b` model;
- polish release documentation and prepare the `v0.1.0` release notes while
  keeping acceptance, commit, tag, push and publication as separate approvals.

## 2. Environment and truthful-evidence constraints

- Local Docker daemon is unavailable (socket missing), so the default Docker
  PDF sandbox runtime remains unobserved locally. Demo and clean-install
  verification use explicit `process-only` / `--skip-docker` with trusted
  synthetic data only, and record that mode in the report/evidence. The release
  default stays `required`.
- Agent shell lacks DNS, so `pnpm audit --prod` (user-observed 0
  vulnerabilities on the final lockfile) and remote OSV/registry checks cannot
  be rerun by the agent. No new dependency versions or lockfile changes are
  introduced by R7.
- GitHub Actions CI for R6A, R6B and R7 is unexecuted; `.github/workflows/ci.yml`
  is protected and unchanged. The stale protected `.opencode/agents/reviewer.md`
  prompt and `tools/verify_opencode.py` 6-rule issue remain separate
  configuration decisions.
- `hatchling` stays unpinned per approved scope; this remains a documented
  public-release gate alongside publication authorization.
- All checked-in PDFs/inputs remain synthetic; no secrets, no client data, no
  external transmission, loopback-only model endpoints, synthetic-document
  tooling only (not legal advice).

## 3. Decisions

| Topic | Decision |
|---|---|
| Project licence | MIT licence in top-level `LICENSE` with copyright `2026 LexGround contributors`; add PEP 639 metadata (`license = "MIT"`, `license-files = ["LICENSE"]`) to `pyproject.toml`. Declaring a licence is not publication authorization. |
| JS licence policy | New ADR-0017 and `tools/check_js_licenses.py`. Production permits MIT, ISC, BSD-2-Clause, BSD-3-Clause, Apache-2.0 and 0BSD, plus CC-BY-4.0 only for the `caniuse-lite` data package with attribution in the notices. Non-production (dev-only) additionally permits MIT-0, BlueOak-1.0.0 and MPL-2.0 only for `lightningcss` / platform packages (`lightningcss-*`). GPL/AGPL/LGPL/SSPL/EUPL/BUSL, CC-BY-4.0 on other packages, MPL-2.0 outside `lightningcss*`, production use of dev-only licences, unknown identifiers, `WITH` qualifiers and expressions containing disallowed/unknown terms fail closed. Optional `sharp` remains ignored/excluded. |
| JS inventory verification | `tools/check_js_licenses.py` collects live `pnpm licenses list --json`/`--prod` inventory, validates the policy, and writes/validates a checked-in report `evals/reports/security/r7_js_licenses.json` recording package name/version/licence/scope, pnpm/Node versions, platform, workspace/lockfile/package hashes, counts and policy summary. Offline tests pin the report hash, validate every recorded entry and reject policy violations/tampering; live `pnpm` run is executed for acceptance evidence (macOS arm64 inventory 140 unique packages; production 15; dev-only 125 excluding 7 shared with production). Platform-specific optional binaries not installed on macOS are covered by the frozen lockfile hash and reviewed licence rules (same package family). |
| Third-party notices | `docs/THIRD_PARTY_NOTICES.md` explains that MIT applies to original LexGround code only, lists production JS packages with versions/licences and attribution (`caniuse-lite` CC-BY-4.0 data attribution), lists dev-only exception packages (MIT-0, BlueOak-1.0.0, MPL-2.0 `lightningcss*`), notes Python dependency licences are checked by `tools/check_licenses.py`/`uv.lock`, and points to package licence files without changing those licences. |
| Demo report | Add `tools/report_demo.py` reusing `tools/demo.py` (`run_demo`) with a recording runner and temporary data directory. Input is existing synthetic `evals/datasets/corpus_v1/pdfs/nda_01.pdf`; question `What is the confidentiality period?`, method `lexical`, reviewer `Local demo reviewer`, model `gpt-oss:20b`. It captures ingest, run, blocked finalize (`approval_required`), approve and finalized `RunView`. Checked-in report `evals/reports/demo/r7_demo.json` records schema/report id, generated-at UTC, actual command, platform/Python, git base commit and dirty flag, source fingerprint, input/lock hashes (PDF, corpus manifest, `uv.lock`, `pyproject.toml`, `web/pnpm-lock.yaml`), effective sandbox mode (`process-only`, Docker runtime not observed), model tag/digest/server/prompt/schema from generation metadata, workflow question/method/reviewer, pre-approval gate proof, draft/review hashes, finalized `RunView` (full analysis, claims, citations, verification summary, review/finalization timestamps) and top-level verification/citation summary. Script validates invariants (finalized, model match, draft hash matches review/run, approval recorded, all accepted citations verified, pre-approval blocked) and fails closed. Report is generated from the uncommitted R7 tree over `9690144` (`git_dirty=true`) and not rewritten to look clean. |
| Package verifier | Allow top-level `LICENSE`; allow report kind `demo` (`evals/reports/demo/*.json`) alongside existing kinds; keep synthetic dataset regeneration and PDF/secret/binary rules intact. |
| Release docs | Add ADR-0017; update README, PRD, ARCHITECTURE, THREAT_MODEL, EVALUATION evidence index, PROJECT_STATE, ACCEPTANCE (R7 section with observed evidence and unchecked pending acceptance/review/commit/tag/publication items), IMPLEMENTATION_PLAN, AGENTS.md governance status, RELEASE_NOTES and web README. Correct recorded JS inventory counts to the fresh observed totals (140 unique total: MIT 120, Apache-2.0 6, ISC 4, BSD-2-Clause 2, BSD-3-Clause 2, MPL-2.0 2, 0BSD 1, BlueOak-1.0.0 1, CC-BY-4.0 1, MIT-0 1; production 15). |

## 4. Non-goals

- No push, publication, deployment, release tag creation or commit before
  explicit approval.
- No dependency upgrades/downgrades, lockfile regeneration, Python package
  version bump, API/UI changes, CI workflow edits, `opencode.jsonc` or protected
  reviewer-prompt edits, Docker image rebuild claim, or live model evaluation
  beyond the single reproducible demo report.
- No legal advice or autonomous decisions; no real/confidential documents.

## 5. Verification plan

1. Generate `evals/reports/demo/r7_demo.json` with
   `LEXGROUND_PDF_SANDBOX_MODE=process-only uv run --offline python -m tools.report_demo --model gpt-oss:20b --output evals/reports/demo/r7_demo.json`.
2. Run `uv run --offline python tools/check_js_licenses.py` and
   `uv run --offline python tools/check_js_licenses.py --write-report evals/reports/security/r7_js_licenses.json`.
3. Run offline tests (including new report-demo/JS-licence/package tests), ruff
   check/format, mypy, `uv lock --check`, secret scan, Python licence check,
   package verifier, `git diff --check`, web typecheck/tests/build and live JS
   licence verification.
4. Run `verify_clean_install --offline-sync --skip-docker --model gpt-oss:20b
   --verbose` and record skipped Docker phase truthfully; run launcher/demo
   smoke with explicit `LEXGROUND_PDF_SANDBOX_MODE=process-only`.
5. Update docs with exact observed evidence; request final independent
   read-only `reviewer` review; address minor notes and rerun gates; stop for
   explicit R7 acceptance and separate commit/tag approval.
