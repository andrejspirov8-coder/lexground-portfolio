# LexGround — Product Requirements Document (PRD)

**Status:** R0 accepted locally and committed (`3cb8102`); R1 ingestion accepted locally (R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; not pushed); R2 semantic retrieval conditionally accepted locally on 2026-12-20 after final verification with measured baseline, independent review ACCEPT WITH MINOR NOTES (minor notes addressed), local commit authorized and not pushed; R3 accepted locally; R4 local review/finalization accepted locally; first R5 hardening pass accepted locally; the R5 release candidate (Docker PDF sandbox, locked audits, setup tooling and CI native Linux verification, temporary pre-acceptance commit `a747405`) passed GitHub Actions run `51142826446`; R5 was accepted locally on 2026-12-22 and final local evidence/documentation commit `7132c9b` was created and pushed. Run `51150746026` on `7132c9b` passed the quality gate and native Linux verification but failed the security audit on newly published dev-only `pypdf` advisory `GHSA-vxwm-8m4v-3m2w`; patch commit `49650a8` (`pypdf 7.3.1`) passed all three jobs in run `51154102184`. R6A (FastAPI service boundary) was accepted locally on 2026-12-25 after independent read-only review returned ACCEPT WITH MINOR NOTES (notes addressed); the separate local application commit `04f0a07` was created on top of `a3d2e12` and is not pushed. R6B local Next.js/TypeScript/Tailwind UI, pnpm lockfile/workspace, typecheck, 41 unit + 8 component tests, production build, loopback HTTP/nonce/CSP smoke and local Chromium workflow smoke were implemented/observed on 2026-12-25; final independent read-only review returned ACCEPT WITH MINOR NOTES on 2026-12-26 (all minor notes addressed), the user accepted R6B locally on 2026-12-26, and the separate local application commit `9690144` was created on top of `04f0a07` (not pushed). Docker sandbox runtime and GitHub Actions CI for R6A/R6B are unobserved; `pnpm audit --prod` on the final unchanged lockfile was user-observed as 0 vulnerabilities. R7 portfolio release was implemented and accepted locally on 2026-12-26 on top of `9690144`: MIT `LICENSE` and PEP 639 metadata, fail-closed JS dependency licence policy/NOTICE (ADR-0017, `tools/check_js_licenses.py`, `docs/THIRD_PARTY_NOTICES.md`, checked-in JS inventory report), checked-in reproducible live demo report, package-verifier allowances, offline tests, documentation polish and refreshed `v0.1.0` release notes. Final independent read-only review returned ACCEPT WITH MINOR NOTES and notes were addressed; the separate local R7 application commit and annotated `v0.1.0` tag were created locally and are not pushed; push, publication and deployment remain unauthorized.
**Scope of this document:** product intent and requirements for the local-first Python vertical slice (R0–R5) and later interface (R6–R7).

## 1. Purpose

LexGround is a portfolio-grade, local-first legal document intelligence application. It analyses **synthetic** text-based PDF contracts and answers structured questions about them with verifiable, page-anchored citations — or abstains when the documents do not support an answer — and requires human approval before a report is finalised.

The product demonstrates applied AI engineering: RAG, deterministic citation verification, stateful workflow orchestration, secure software development, automated evaluation and maintainable architecture.

## 2. Problem statement

Legal-document question answering with LLMs is prone to:
- citing text that does not exist or is on the wrong page ("citation spoofing" / hallucination),
- conflating a *real quotation* with a *correct conclusion*,
- answering when the document is silent or contradictory,
- leaking content across documents,
- letting untrusted document text steer the model (prompt injection),
- producing unstructured, unauditable outputs with no human accountability.

LexGround addresses these with deterministic verification, explicit abstention, document-scoped retrieval, schema-validated outputs, bounded retries, recorded evaluation and mandatory human approval.

## 3. Goals

1. Process synthetic text-based PDF contracts locally with no paid AI APIs or external hosting.
2. Preserve page-level source provenance from PDF bytes through findings to reports.
3. Use document-scoped retrieval (never cross document boundaries).
4. Produce schema-validated structured findings.
5. Verify source quotations deterministically and distinguish **citation validity** from **semantic correctness**.
6. Abstain explicitly when evidence is insufficient, contradictory or out of scope.
7. Use bounded retries and explicit failure states.
8. Require explicit human approval before finalising reports, with hash-bound audit records.
9. Record reproducible evaluation results with full run metadata.
10. Keep architecture minimal: one system of record (SQLite), one vector index behind an interface, CLI + service facade before any UI.

## 4. Non-goals

- Real, confidential or client legal documents; OCR of scanned documents; legal advice or autonomous legal decisions.
- Paid AI APIs, cloud hosting, external deployment, 1Password or other secret-manager dependencies.
- Multi-tenant auth, collaboration, billing or admin dashboards.
- Full LangChain agent frameworks, multi-agent autonomous loops, or tool-using analysis.
- Docker/Qdrant server deployment, Postgres, Redis or message queues for the local single-user slice.
- Frontend or HTTP API before R6 (R6A API accepted locally 2026-12-25; R6B frontend accepted locally 2026-12-26 after final review ACCEPT WITH MINOR NOTES, notes addressed, with dependency/build/smoke evidence observed and local application commit `9690144` created on top of `04f0a07`, not pushed).

## 5. Users and primary use cases

| User | Need |
|---|---|
| Portfolio reviewer / hiring engineer | Reproducible demonstration of grounded AI engineering and security discipline |
| Legal-tech analyst (simulated) | Ask a defined question about one synthetic contract, review cited findings, approve or reject the draft report |

Primary use cases:
1. Ingest a synthetic contract PDF and inspect page-anchored extracted text.
2. Ask a question scoped to one document; retrieve relevant page-anchored chunks.
3. Review structured findings with verbatim quotes, page numbers and verification status.
4. See explicit abstention when the document lacks supporting evidence.
5. Approve or reject a draft report; only approved reports are finalised.
6. Re-run evaluations and compare against a recorded baseline.

## 6. Functional requirements by release

### R0 — Engineering foundation
- Repository scaffold, governance docs, ADRs, workspace-scoped OpenCode configuration, locked dependencies, CLI skeleton with validated configuration, offline CI (lint, types, tests, secret scan, license check).

### R1 — Document ingestion
- Ingest synthetic text-based PDFs with PDF-only magic-byte checks, size/page caps, generated storage names, SHA-256 content hash, structured metadata, page-level text with 1-based page numbers and character offsets.
- Reject encrypted, malformed, zero-byte, oversized and wrong-type files with structured errors.
- Primary parser `pypdfium2`; independent `pypdf` comparison in tests; neither parser treated as ground-truth oracle.
- Deterministic synthetic corpus generator with manifest (doc_id, SHA-256, page spans, clause metadata).

### R2 — Semantic retrieval
- Page-bounded chunking with stable chunk IDs, page spans and character offsets.
- Embeddings via local Ollama (`nomic-embed-text` as candidate) and Qdrant local embedded vector index behind a minimal `VectorIndex` interface.
- Document-scoped retrieval: server-side `document_id` filtering plus post-retrieval allowlist assertion.
- Retrieval benchmark harness (Recall@k, MRR@10, nDCG@10, page-hit@5, leak rate) with recorded baseline.

### R3 — Grounded AI analysis
- Versioned prompt and structured-output adapter for a local generation model (`gpt-oss:20b` as candidate; `glm-4.7-flash` alternate), with a fake/recorded adapter for offline tests.
- Schema-validated findings containing claim, quote, chunk/page reference and abstention fields.
- Deterministic citation verifier (normalization, page/chunk/hash checks, outcome categories) separate from semantic correctness evaluation.
- Abstention contract and tests; zero fabricated citations may pass verification.

### R4 — LangGraph orchestration and human approval
- Stateful workflow with explicit states, SQLite checkpointer, bounded retries (no retry of verification/policy failures), idempotent nodes, terminal failure states.
- Human approval as a separate state transition (`interrupt`), recording reviewer, timestamp, run ID and canonical report hash; append-only audit trail; finalisation blocked without matching approval.

### R5 — Security, reliability and evaluation
- Parser hardening and adversarial test corpus (injection, crafted PDFs, cross-document leakage), full threat-model verification, secret/dependency scanning in CI, frozen evaluation sets and recorded reports.

### R6 — Application interface
- **R6A — FastAPI service boundary (accepted locally 2026-12-25; not pushed):** loopback-only `/api/v1` HTTP API with full CLI parity over `LexGroundService` and `WorkflowService`, Host/Origin/CSRF/CORS and bounded-body controls, content-free errors, background workflow polling with synchronous hash-bound review/finalize, and `lexground serve` bound to loopback.
- **R6B — UI (accepted locally 2026-12-26; final review ACCEPT WITH MINOR NOTES, notes addressed; local application commit `9690144` created, not pushed):** local Next.js/TypeScript/Tailwind UI in `web/` consuming the API directly on loopback with a validated base URL (no proxy), rendering findings as plain text under a per-request nonce CSP (no `unsafe-inline`; no production `unsafe-eval`; loopback-only `connect-src`), and providing explicit review/finalize screens; recent runs are bounded `localStorage` hints only. Dependencies are locked in `web/pnpm-lock.yaml` with `postcss 8.5.35` override and ignored optional `sharp`; install/typecheck/41 unit + 8 component tests/build/HTTP/browser smoke observed. R7 declares the JS licence policy/NOTICE.

### R7 — Portfolio release
- **Implemented and accepted locally 2026-12-26 on top of `9690144`; final independent review returned ACCEPT WITH MINOR NOTES (notes addressed); local application commit and annotated local `v0.1.0` tag created; not pushed/published/deployed:** declare the MIT project licence (`LICENSE`, PEP 639 metadata) for original LexGround code/docs while third-party dependencies retain their own licences; enforce a fail-closed JavaScript dependency licence policy with notices (`tools/check_js_licenses.py`, `docs/THIRD_PARTY_NOTICES.md`, ADR-0017) and a checked-in live inventory report (140 packages: 15 production, 125 development-only); check in a reproducible synthetic demo report generated through the explicit approval flow with deterministic citation verification (`tools/report_demo.py`, `evals/reports/demo/r7_demo.json`); polish documentation and prepare `v0.1.0` release notes. No new product features, API/UI changes, dependency/lockfile changes, CI workflow edits or publication authorization.

## 7. Quality attributes

| Attribute | Requirement |
|---|---|
| Reproducibility | Locked dependencies, deterministic offline tests, recorded run metadata, corpus immutability by version |
| Grounding | Every accepted finding cites a verbatim quote verified on the stated page of the stated document |
| Honesty | Explicit abstention and failure states; unrun metrics reported as `not_measured`; no fabricated results |
| Security | Untrusted document data, no tools in analysis, document-scoped retrieval, loopback-only models, no secrets in Git, human approval |
| Maintainability | Small modules, Pydantic schemas, typed code, ADRs, incremental dependencies |

## 8. Constraints

- macOS Apple Silicon development environment; local Ollama inference; no paid APIs or external hosting.
- Python 3.13 retained only if dependency resolution and smoke tests succeed (verified in R0).
- Synthetic or public-domain documents only.
- No global configuration changes; workspace-scoped tooling permissions.
- No autonomous legal advice; reports require human approval.
