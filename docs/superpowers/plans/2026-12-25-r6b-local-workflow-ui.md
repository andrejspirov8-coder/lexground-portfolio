# R6B Local Workflow UI Implementation Plan

> **For agentic workers:** Use subagent-driven-development when independent task dispatch is available; otherwise execute the checklist sequentially in the current session. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a local-only Next.js/TypeScript/Tailwind workflow UI over the accepted R6A `/api/v1` boundary, with CSP and plain-text rendering, verified with locked dependencies, tests, production build and loopback runtime smoke while recording unobserved Docker sandbox/CI limits truthfully.

**Architecture:** New `web/` Next.js App Router app calls the FastAPI loopback service directly from the browser. Pure TypeScript modules in `web/lib/` hold security, API client, polling and recent-run logic runnable under Node's built-in test runner; React client components compose document, retrieval/analysis and workflow review/finalize screens. Dependency resolution is locked in `web/pnpm-lock.yaml` with reviewed `web/pnpm-workspace.yaml` policy (`esbuild` build allowed, optional `sharp` ignored, `postcss 8.5.35` override). Typecheck, Vitest/Testing Library component tests, production build and loopback HTTP/browser smoke were observed on 2026-12-25.

**Tech Stack:** Next.js App Router, React, TypeScript strict, Tailwind CSS v4, pnpm, Node 26 built-in test runner; existing FastAPI R6A API and Python tests.

## Global Constraints

- Python 3.13; `from __future__ import annotations`; strict mypy for `src`, `tests`, `tools`; ruff check/format.
- No R6A API changes; no R7 work; no CI workflow edits (protected, separate approval).
- Loopback only for both Next server and API base URL; no cookies/credentials; CSRF header on all POSTs.
- CSP with per-request nonce, no `unsafe-inline`, production no `unsafe-eval`, connect-src loopback only.
- Never render document/model output as HTML/Markdown; no `dangerouslySetInnerHTML`, `innerHTML`, external fonts/scripts/images or telemetry.
- No secrets or document text in `localStorage`; recent runs store IDs, question and status only.
- Never claim unrun checks passed; record unobserved items (Docker sandbox runtime, CI) truthfully.

## Tasks

### Task 1 — Contracts, security helpers and offline tests

**Files:** `web/lib/security.ts`, `web/lib/types.ts`, `web/lib/api-client.ts`, `web/lib/format.ts`, `web/tests/unit/*.test.ts`.

- [x] Add loopback API base URL validation, nonce generation, CSP/security-header builder (production/development modes).
- [x] Add typed R6A request/response interfaces.
- [x] Add typed fetch client with injected `fetch`, CSRF header on POST, `credentials: "omit"`, `redirect: "error"`, bounded ID validation and content-free error mapping.
- [x] Add deterministic formatting/ID helpers.
- [x] Add Node built-in tests for all pure logic; run `node --test web/tests/unit/*.test.ts` (41 passed on 2026-12-25).

### Task 2 — Workflow polling and recent-run storage

**Files:** `web/lib/workflow-poll.ts`, `web/lib/recent-runs.ts`, `web/tests/unit/workflow-poll.test.ts`, `web/tests/unit/recent-runs.test.ts`.

- [x] Poll only `queued`/`analyzing`, stop on `needs_review`/terminal, abortable, injectable sleep.
- [x] Bounded `localStorage` recent-run hint store with validation, dedupe, cap, malformed/storage-error tolerance.
- [x] Unit tests run under Node.

### Task 3 — Next.js app scaffold, CSP middleware and screens

**Files:** `web/package.json`, `web/tsconfig.json`, `web/next.config.ts`, `web/postcss.config.mjs`, `web/middleware.ts`, `web/app/**`, `web/components/**`, `web/tests/components/**`, `web/README.md`.

- [x] Scaffold Next.js/TypeScript/Tailwind app with loopback scripts and telemetry disabled; lock dependency graph in `web/pnpm-lock.yaml` + `web/pnpm-workspace.yaml`; set `outputFileTracingRoot` to avoid multiple-lockfile warning.
- [x] Add middleware/proxy nonce CSP and static security headers with validated loopback API base.
- [x] Build Home (health/sandbox/upload/list/recent runs/manual run lookup), Document workspace (provenance/index/retrieve/direct analyze/workflow create), Workflow run (polling/analysis/review/finalize) screens.
- [x] Render all untrusted text as React text nodes; show content-free errors; explicit review/finalize gating.
- [x] Add and run Vitest/Testing Library component tests (8 passed across 3 files; jsdom explicit in-memory `Storage` and loopback URL).

### Task 4 — Python source security checks and repository integration

**Files:** `tests/test_web_security.py`, `.gitignore`, `.env.example`, `README.md`, `web/README.md`.

- [x] Add Python tests scanning web app/components/lib for forbidden HTML/external patterns and verifying CSP/security config/scripts/loopback binding.
- [x] Ignore Node build artifacts and local env files; document env placeholders and run commands truthfully.
- [x] Run Python full offline gate plus Node unit tests (results recorded in `docs/ACCEPTANCE.md` R6B).

### Task 5 — Documentation, acceptance and independent review

**Files:** `docs/adr/0016-local-web-ui.md`, `docs/ACCEPTANCE.md`, `docs/PROJECT_STATE.md`, `docs/THREAT_MODEL.md`, `docs/ARCHITECTURE.md`, `docs/PRD.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/RELEASE_NOTES.md`, `README.md`, `AGENTS.md`.

- [x] Record ADR-0016 and update docs with implemented state, lockfile/workspace policy, observed verification and remaining limits.
- [x] Update R6B acceptance checklist; check only observed items; record unobserved items (Docker sandbox runtime, CI) truthfully.
- [x] Resolve dependencies and verify: `pnpm install --frozen-lockfile --offline`, `pnpm typecheck`, `pnpm test` (41 unit + 8 component), `pnpm build`, loopback HTTP/nonce/CSP smoke, invalid-config HTTP smoke, local Chromium workflow smoke (opt-in trusted-synthetic `process-only` because Docker unavailable), JS license inventory, user-observed `pnpm audit --prod` 0 vulnerabilities on final lockfile, full Python/repository gates and clean-install `--skip-docker`.
- [x] Final independent read-only reviewer review on 2026-12-26 returned ACCEPT WITH MINOR NOTES (no blockers/material defects); minor notes addressed (stale R6A README heading, home-workspace document-ID link guard and component test, build-time `NEXT_PUBLIC_*` rebuild/fail-closed documentation) and final gates rerun. (Initial review returned CHANGES REQUIRED with a material CSP nonce/static-rendering finding; remediation applied and source test added; targeted re-review returned ACCEPT for the remediation delta only; a first final-review attempt hit a provider free-usage-limit error and was retried successfully.) User accepted R6B locally on 2026-12-26 and authorized the separate local application commit, created on top of `04f0a07` (not pushed); Docker sandbox runtime and CI remain unobserved.
