# LexGround — Architecture

**Status:** R1 ingestion accepted locally (R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; not pushed). **R2 semantic retrieval is conditionally accepted locally on 2026-12-20 after final verification with measured evaluation evidence; independent review completed ACCEPT WITH MINOR NOTES (no blockers/material findings; minor notes addressed); local R2 application commit authorized and not pushed.** R3 analysis is accepted locally. The R4 CLI review workflow is accepted locally. The first R5 hardening pass is accepted locally at `43c2afe`; the R5 release candidate (temporary pre-acceptance commit `a747405`) adds the default Docker PDF sandbox, locked audits, local setup tooling, package/clean-install verification and CI native Linux verification. GitHub Actions run `51142826446` completed success for the quality gate, OSV security audit and native Linux x86-64 PDF sandbox verification; R5 was accepted locally on 2026-12-22 and the final local evidence/documentation commit `7132c9b` was created and pushed. Run `51150746026` on `7132c9b` passed the quality gate and native Linux verification but failed the security audit on newly published dev-only `pypdf` advisory `GHSA-vxwm-8m4v-3m2w`; patch commit `49650a8` (`pypdf 7.3.1`) passed all three jobs in run `51154102184`. **R6A (FastAPI service boundary) was accepted locally on 2026-12-25 after independent read-only review returned ACCEPT WITH MINOR NOTES (notes addressed); the separate local application commit `04f0a07` was created on top of `a3d2e12` and is not pushed. R6B (local Next.js UI), pnpm lockfile/workspace, typecheck, 41 Node unit + 8 Vitest component tests, production build, loopback HTTP/nonce/CSP smoke and local Chromium workflow smoke were implemented/observed on 2026-12-25; final independent read-only review returned ACCEPT WITH MINOR NOTES on 2026-12-26 (all minor notes addressed), the user accepted R6B locally on 2026-12-26, and the separate local application commit `9690144` was created on top of `04f0a07` (not pushed); Docker sandbox runtime and GitHub Actions CI for R6A/R6B are unobserved. R7 portfolio release was implemented and accepted locally on 2026-12-26 on top of `9690144`: MIT `LICENSE` with PEP 639 metadata, fail-closed JS dependency licence policy and third-party notices (ADR-0017, `tools/check_js_licenses.py`, `docs/THIRD_PARTY_NOTICES.md`), reproducible checked-in synthetic demo report (`tools/report_demo.py`, `evals/reports/demo/r7_demo.json`), checked-in JS inventory (`evals/reports/security/r7_js_licenses.json`), package-verifier allowances, offline tests and documentation polish. Final independent read-only review returned ACCEPT WITH MINOR NOTES and notes were addressed; the separate local R7 application commit and annotated `v0.1.0` tag were created locally and are not pushed; push, publication and deployment remain unauthorized.**

## 1. Principles

1. **Local-first.** Everything runs on the local machine against local Ollama and local files. No paid APIs, no external hosting, no document data sent to remote providers.
2. **One system of record.** SQLite stores application state, document metadata, execution history, findings, citation checks and review decisions. One vector index (Qdrant local embedded) sits behind a `VectorIndex` interface.
3. **Determinism boundary.** The LLM only proposes structured drafts. Verification, abstention, state transitions, approval and report rendering are deterministic Python, testable without a model.
4. **Untrusted document data.** Extracted text is data, never instructions. Analysis calls expose no tools and output is schema-validated.
5. **Human authority.** A model can never approve or finalise a report.
6. **Python-first, CLI-first.** CLI + service facade until the domain is stable; FastAPI and frontend at R6.

## 2. Component boundaries

```text
src/lexground/
  config.py          R0–R6A: validated LEXGROUND_* settings (loopback host, PDF caps/sandbox,
                     chunking, retrieval/analysis, optional embedding model/prefixes,
                     loopback API Origin allowlist)
  cli.py             R0–R6A: argparse CLI (--help, --version, config-check, pdf-sandbox-check,
                     ingest, index, index-status, retrieve, analyze, run, run-status,
                     review, finalize, serve)
  service.py         R0–R6A: LexGroundService facade (ingest, ingest_bytes, get_document,
                     list_documents, index_document, get_index_status, retrieve, analyze)
  api/               R6A: create_app factory, /api/v1 routes, Host/Origin/CSRF/CORS/body-limit
                     middleware, content-free error handlers, managed workflow task registry
                     and loopback-only `serve` integration (ADR-0015)
  models.py          R1/R2: IngestedDocument/Page/metadata/parser, ErrorCode, IngestError
  pdf.py             R1: validation, normalization, pypdfium2 adapter, SHA-256, offsets
  pdf_subprocess.py  R5: bounded parser worker process and response validation
  pdf_worker.py      R5: isolated parser stdin/stdout worker
  pdf_sandbox.py     R5: Docker PDF sandbox, preflight, worker source hash and lock labels
  storage.py         R1/R2: SQLite schema v2 (documents/pages/chunks/chunk_fts/index_state/
                     vector_index_meta/security_events), generated-file store, containment
  retrieval_models.py R2: Chunk/ChunkingConfig/EmbeddingConfig/IndexStatus/RetrievalResponse,
                     fingerprints, RetrievalError, strict invariants
  chunking.py        R2: deterministic page-bounded chunks with page/document spans
  embeddings.py      R2: hardened loopback Ollama /api/tags, /api/show, /api/embed adapter
  retrieve.py        R2: lexical FTS5 BM25 and semantic provenance/scope validation/ranking
  index/vector_index.py R2: minimal VectorIndex protocol, VectorPoint, deterministic point IDs
  index/qdrant.py    R2: Qdrant local embedded adapter behind VectorIndex
  index/lifecycle.py R2: exclusive-lock reconciliation of SQLite index state and Qdrant
  analyze/           R3: versioned prompt, OllamaFindingModel (structured JSON), FakeFindingModel,
                     evidence context, pipeline and analysis models
  verify/            R3: deterministic citations.py + abstain.py (pure functions)
  workflow.py        R4: LangGraph workflow with AsyncSqliteSaver + interrupt-based approval
  workflow_models.py R4: RunView, ReviewInput, WorkflowError and run/review validators
  workflow_store.py  R4: workflow ledger, process lock, append-only review records
```

Implemented supporting tools and fixtures: R1 `tools/pdf_writer.py`, `tools/gen_corpus.py`,
`tools/gen_golden.py`, `tools/eval_ingest.py`, `evals/datasets/corpus_v1/`,
`evals/datasets/golden/`, `evals/reports/ingestion/r1_ingest.json`; R2
`tools/gen_retrieval_queries.py`, `tools/retrieval_metrics.py`, `tools/eval_retrieval.py`,
`evals/queries/retrieval_v1*`, `evals/reports/retrieval/r2_retrieval.json`.
R3 adds `tools/eval_analysis.py`, frozen questions in `evals/analysis/` and a separate measured report.
R5 adds `tools/build_pdf_sandbox.py`, `tools/audit_dependencies.py`,
`tools/audit_pdf_base.py`, `tools/verify_r5_native_linux.py`, the local launcher/demo
(`lexground`, `tools/launch.py`, `tools/demo.py`) and the package/clean-install verifiers.
R6B adds `web/` (Next.js App Router, TypeScript strict, Tailwind CSS):
`web/pnpm-lock.yaml` and `web/pnpm-workspace.yaml` pin the reviewed graph
(`next 15.5.31`, `react`/`react-dom 19.3.1`, `postcss 8.5.35` override,
optional `sharp` ignored, `esbuild` build allowed); `web/lib/` pure modules
(loopback URL/CSP/security headers, typed R6A client, polling, bounded
recent-run store, review/finalize gating, formatting), `web/middleware.ts`,
`web/app/` screens and `web/components/` client UI, `web/tests/unit/` 41 Node
no-dependency tests and `web/tests/components/` 8 Vitest/Testing Library
component tests; Python `tests/test_web_security.py` scans web source,
lockfile/workspace policy and security properties. There is no Next-to-API
proxy; the browser calls R6A directly.
R7 adds top-level `LICENSE` (MIT) and PEP 639 metadata in `pyproject.toml`;
`docs/THIRD_PARTY_NOTICES.md`; `tools/check_js_licenses.py` (fail-closed
SPDX-style JS licence policy over live pnpm inventory, checked-in
`evals/reports/security/r7_js_licenses.json`); `tools/report_demo.py`
(recording runner over the bundled approval flow, checked-in
`evals/reports/demo/r7_demo.json`); `tests/test_js_licenses.py` and
`tests/test_report_demo.py`; and package-verifier allowances for `LICENSE` and
report kind `demo`. R7 introduces no runtime code, API, UI, dependency or
lockfile change.

## 3. Data flow (implemented through R4; R5 wraps PDF parsing in the sandbox)

```text
PDF bytes
  -> validate (regular file, .pdf extension, zero-byte, size cap, %PDF- magic bytes,
               encryption check, page cap) [R1 implemented]
  -> SHA-256 + generated storage name (<sha256>.pdf, path containment) [R1 implemented]
  -> pypdfium2 page-by-page text extraction + normalization [R1 implemented]
  -> SQLite: documents + pages[page_no, text, document-relative char offsets,
     parser version], transactional with stored PDF [R1 implemented]
  -> deterministic page-bounded chunks[chunk_id, doc_id, ordinal, page_no,
     page-relative and document-relative end-exclusive spans, sha256,
     chunker/config fingerprints] + chunk_fts [R2 implemented]
  -> explicit configured local Ollama embedding model (model tag/digest/dimensions/
     prefixes/batch/timeout) -> embedded Qdrant local collection (payload: doc_id,
     chunk_id, spans, sha256; deterministic UUID point IDs) [R2 implemented]
  -> lexground index builds/reconciles one document into the shared collection;
     chunks/index_state/vector_index_meta stored in SQLite schema v2 [R2 implemented]
  -> question + explicit doc_id -> lexical (SQLite FTS5 BM25, no model) or semantic
     (query embed -> Qdrant doc_id filter -> count/provenance/allowlist validation) [R2 implemented]
  -> post-retrieval assertion: every hit point/chunk/payload matches verified SQLite
     chunks and source slices/hashes; scope or provenance failure fails closed and
     appends a content-free security_event [R2 implemented]
  -> bounded, provenance-checked evidence as untrusted JSON [R3 implemented]
  -> fixed local Ollama prompt, strict FindingDraft, no tools [R3 implemented]
  -> visible-span citation verification and claim-based answer rendering [R3 implemented]
  -> answered | abstained | generation_failed | verification_failed as JSON [R3 implemented]
  -> [R4 implemented] checkpointed review gate stores a sealed draft fingerprint and
     blocks finalization until an explicit local review decision matches it
  -> [R4 implemented] deterministic finalization emits the approved report JSON only
     after rechecking the sealed analysis and approval record
```

## 4. Persistence and storage

- **SQLite** (WAL mode, schema `user_version = 2`): R1 creates `documents` and `pages`; R2 adds `chunks`, `chunk_fts` (FTS5 `unicode61`), `index_state` (`pending|indexing|ready|failed`), singleton `vector_index_meta` and append-only `security_events` (UPDATE/DELETE triggers abort). Existing v1 databases migrate transactionally to v2 with R1 data preserved (`lexground.sqlite3`). R4 adds a separate `workflow/` directory: `workflow/checkpoints.sqlite3` stores LangGraph checkpoints, and `workflow/runs.sqlite3` is the authoritative ledger for sealed analysis snapshots, append-only review decisions and finalization timestamps (ADR-0012). R6A adds no schema migration; it reuses the same storage under one lifespan-managed service per API process. R6B adds no schema or API change; it is a local browser client over the same API and keeps only bounded recent-run hints in browser `localStorage` (never authoritative state).
- **Qdrant local embedded** (`QdrantClient(path=...)`, R2, `<data_dir>/qdrant`): no server process, no Docker. Embedded behind the minimal `VectorIndex` protocol (`collection_exists`, `ensure_collection`, `delete_collection`, counts, document point IDs, delete/upsert/query scoped by `doc_id`, close); deterministic UUIDv5 point IDs; payload contains metadata/spans/hash only, not chunk text; cosine distance and observed embedding dimension validated on open and on every upsert/query. Known limitations documented in ADR-0003/ADR-0010: exclusive single-process file lock (`index_locked`), exact brute-force search, payload-index limitations, warning above ~20k points — acceptable for a single-user local corpus; the R6A API initialises it inside one process and rejects multi-worker deployment. Index state is derived/rebuildable from SQLite documents; Qdrant writes and SQLite updates are not assumed atomic, and lock-held reconciliation converts stale `indexing` rows to failed (`index_interrupted`), validates ready records against recomputed chunks/FTS/point-ID sets, and never serves partial or failed indexes.
- **Filesystem (R1/R2):** input PDFs are stored under `<data_dir>/documents/<sha256>.pdf` with path-containment checks (symlinked/escaping storage paths rejected as `path_escape`); the original filename is kept only as sanitized metadata. Data directory, `documents/` and Qdrant storage directories are `0700`; the SQLite database, stored PDFs and Qdrant files are `0600` (best-effort hardening); SQLite `-wal`/`-shm` sidecars inherit directory protection. New files are temp-written, `fsync`ed and hard-linked without overwrite; database rows and a newly created file roll back together on failure (crash window documented in ADR-0009).
- **Sqlite-vec** is deferred; no second vector-store adapter is implemented unless a specific requirement justifies it (ADR-0003). R2 implements only the Qdrant adapter. `--rebuild` deletes the shared Qdrant collection and resets shared chunk/index state, then rebuilds only the requested document; other documents return to pending and require re-indexing.

## 5. PDF extraction strategy

- **Primary (implemented R1):** `pypdfium2` (bindings Apache-2.0/BSD-3-Clause; PDFium BSD-3-Clause). Page-level text extraction with 1-based pages, deterministic normalization and document-relative page offsets (conventions in ADR-0009). Encrypted PDFs, malformed PDFs, over-limit files and all-empty/image-only documents fail with structured error codes. Text extraction never renders/executes JavaScript, launch actions or attachments.
- **Independent comparison (implemented R1 tests):** `pypdf` (BSD-3-Clause, dev-only) runs against the same PDFs in tests/evaluation to surface extraction differences (whitespace, ligatures, hyphenation, ordering). Neither parser is treated as unquestionable ground truth: corpus manifest and golden labels declare expected page text/clause spans, and disagreements are investigated and documented rather than silently resolved.
- **R5 Docker isolation:** Ingestion checks a locally built worker image by ID and verifies the container's restrictions before supplying PDF bytes on stdin. The host validates a bounded response and confirms container removal before saving. Invalid output, timeouts, memory failures, and uncertain cleanup stop the ingestion. Search, SQLite, Qdrant and model calls remain host processes. See ADR-0014.
- **R1 limits:** Single-column ASCII synthetic fixtures only; no OCR, tables or adversary corpus yet. R5 adds a bounded worker process (ADR-0013) and default Docker isolation (ADR-0014).
- PyMuPDF is rejected for licensing reasons (AGPL-3.0/commercial; ADR-0002). `pdfplumber` is deferred until table/layout extraction is required.

## 6. Verification and abstention (R3)

- The verifier uses normalized R1 source text and returns authoritative page and
  document offsets. It checks the requested document, chunk and visible span.
  Exact and normalized matches are distinguished, and ambiguous or invalid
  citations reject the whole draft. Matching rules are in ADR-0011.
- Each returned claim has verified references. Semantic support is a separate
  benchmark assessment. Answer text is assembled from those claim texts.
- Empty evidence abstains before a generation request. Model abstentions carry
  only an application-owned explanation and bounded reason code. Citation
  rejection and provider failure have distinct technical statuses.
- Analysis creates no new persistence or approval state.

## 7. Workflow, retries and human approval (R4)

- The R4 CLI wraps R3 analysis for a previously ingested document. The
  separate review node pauses with a run ID and sealed draft fingerprint.
- A SQLite checkpoint database stores graph progress. A separate local ledger
  stores the run, approved analysis snapshot and append-only review record.
- A local reviewer supplies the exact fingerprint and an approve/reject
  decision. Finalization checks the sealed analysis again and requires the
  matching approval. Repeated commands return the saved record.
- The workflow uses the existing R3 retry policy. Its analysis deadline seals
  a late run as failed. Failed and abstained runs never open a review gate.
- Runtime commands and boundaries are documented in ADR-0012.

## 8. Model integration

- **Candidates, not defaults:** `nomic-embed-text:latest` (embeddings, Apache-2.0, 768-dim, ~2K default context) and `gpt-oss:20b` (generation, Apache-2.0) are recorded candidates; `glm-4.7-flash:q4_K_M` (MIT) is an alternate. R2 requires `LEXGROUND_EMBEDDING_MODEL` to be set explicitly; blank/unset means `embedding_model_not_configured`, and no default model is declared. R2 measured `nomic-embed-text:latest` (digest `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`) as the only installed embedding candidate; R3 model comparison is recorded in its separate report (ADR-0006, ADR-0010).
- **Embedding adapter (`src/lexground/embeddings.py`):** direct `httpx` client with loopback-only validated origin, `trust_env=False`, no redirects, no transport retries, explicit connect/request timeouts, bounded batch size, `truncate=false`, response count/dimension/finite validation, model identity (`/api/tags` digest, `/api/show` capability and unambiguous dimension), and structured errors. Prefixes and config fingerprints are recorded in `vector_index_meta`; changed model/digest/dimension/prefix/chunk config rejects the existing index (`index_config_mismatch`) and requires `--rebuild`.
- **R3 Ollama native structured output** (`format=<json schema>`) plus Pydantic validation; temperature 0 and fixed seed where supported as best effort, not a determinism guarantee.
- **R3 `FindingModel` protocol:** production `OllamaFindingModel`, test `FakeFindingModel` replaying recorded JSON fixtures. CI never calls a model.
- No remote model providers; endpoints must be loopback (`LEXGROUND_OLLAMA_HOST` validation and hardened embedding client in R0/R2).

## 9. Service boundary

- R0/R1: `cli.py` (`--help`, `--version`, `config-check`, `ingest <pdf>...`) and `LexGroundService` (`ingest_file`, `get_document`); `ingest` JSON output and structured errors are defined in ADR-0009.
- R2: `LexGroundService` adds `index_document(doc_id, rebuild=False)`, `get_index_status(doc_id)` and `retrieve(doc_id, query, top_k=5, method="semantic")`; CLI adds `index <doc_id> [--rebuild]`, `index-status <doc_id>` and `retrieve <doc_id> --query <query> [--top-k N] [--method semantic|lexical]`. Successful commands emit model JSON on stdout; runtime failures exit 1 with single-line structured JSON on stderr; invalid configuration exits 2 with structured `invalid_configuration`; argparse usage errors exit 2. Retrieval is explicit-document scoped and fails closed (`retrieval_scope_violation`/`retrieval_provenance_failure`, content-free security events). Conventions in ADR-0010.
- R3: `analyze <doc_id> --question ...` delegates to `LexGroundService.analyze` and emits JSON. See ADR-0011.
- R4: `run`, `run-status`, `review` and `finalize` use `WorkflowService` over the R3 analysis service, a LangGraph checkpoint database and a separate authoritative ledger. See ADR-0012.
- R5: `pdf-sandbox-check` validates the configured local sandbox; ingestion uses the bounded worker process and, by default, the lock-labelled local Docker image. See ADR-0013/ADR-0014.
- **R6A (accepted locally 2026-12-25; separate local application commit `04f0a07` created on top of `a3d2e12`; not pushed):** `src/lexground/api/` exposes a local FastAPI `/api/v1` boundary over the same `LexGroundService` and `WorkflowService`. One process/lifespan owns one shared service pair (embedded Qdrant and workflow lock ownership preserved). Endpoints cover health/sandbox, bounded multipart upload, document list/get, index/index-status, retrieve, analyze and workflow create/status/review/finalize. `POST /workflows` persists a queued run synchronously and returns `202` while a managed background task runs `WorkflowService.process`; `GET` polls persisted state; review/finalize stay synchronous and hash-bound. Middleware enforces loopback `Host`, allowlisted loopback `Origin`, CSRF header on mutations, loopback-only CORS without credentials, and bounded request bodies; interactive docs are disabled while `GET /api/v1/openapi.json` remains available; errors use a content-free envelope. `lexground serve [--host 127.0.0.1] [--port 8000]` refuses non-loopback bind hosts. See ADR-0015.
- **R6B (accepted locally 2026-12-26; implemented locally 2026-12-25; dependency/build/smoke evidence observed; final review ACCEPT WITH MINOR NOTES, notes addressed; local application commit `9690144` created on top of `04f0a07`, not pushed):** local-only Next.js/TypeScript/Tailwind UI in `web/` consuming the R6A API directly from the browser at a loopback-validated base URL (default `http://127.0.0.1:8000`, no Next-to-API proxy). Middleware emits a per-request nonce CSP (no `unsafe-inline`, no production `unsafe-eval`, loopback-only `connect-src`) plus static security headers, returns a plain-text configuration error for an invalid base URL, and forwards the nonce/CSP request headers; the root layout reads `headers()` and pages are dynamic so rendered scripts receive the nonce (confirmed in production build/HTTP smoke: unique nonces, all script tags nonced, 0 CSP violations in browser smoke). Screens cover home health/sandbox/upload/list/recent-run hints, document provenance/index/retrieval/direct one-off analysis/workflow create, and workflow run polling/analysis/review/finalize. All document/model/question/error text renders as React text nodes/`<pre>`; API client sends `X-LexGround-CSRF: 1` on POST with `credentials: "omit"` and `redirect: "error"`; review/finalize controls are explicitly gated on `needs_review`/`approved` with a read-only draft hash; recent runs use bounded `localStorage` hints only with authoritative state always fetched from `GET /api/v1/workflows/{run_id}`. `web/pnpm-lock.yaml` v9 and `web/pnpm-workspace.yaml` pin `next 15.5.31`, `react`/`react-dom 19.3.1`, `postcss 8.5.35` override, ignored optional `sharp` and allowed `esbuild` build. Observed locally: `pnpm install --frozen-lockfile --offline`, `pnpm typecheck`, `pnpm test` (41 unit + 8 component), `pnpm build`, loopback HTTP/nonce/CSP smoke and local Chromium workflow smoke (using explicit trusted-synthetic `process-only` API mode because Docker was unavailable; default Docker sandbox remains `required`). `pnpm audit --prod` on the final unchanged lockfile was user-observed as 0 vulnerabilities; JS license inventory was recorded at R6B and is now governed by the R7 policy/NOTICE below. Final full read-only review on 2026-12-26 returned ACCEPT WITH MINOR NOTES and all minor notes were addressed (home-workspace document links validate `isDocumentId`; build-time `NEXT_PUBLIC_*` rebuild behavior documented); the user accepted R6B locally on 2026-12-26 and the separate local application commit `9690144` was created on top of `04f0a07` (not pushed); Docker sandbox runtime and CI are unobserved. See ADR-0016.
- **R7 (portfolio release implemented and accepted locally 2026-12-26; final independent review ACCEPT WITH MINOR NOTES, notes addressed; local application commit and annotated local `v0.1.0` tag created; not pushed):** adds no runtime code, API, UI, dependency or lockfile change. Original LexGround code and documentation are MIT-licensed (`LICENSE`, `Copyright (c) 2026 LexGround contributors`, PEP 639 metadata in `pyproject.toml`); third-party dependencies retain their own licences (`docs/THIRD_PARTY_NOTICES.md`, ADR-0017). `tools/check_js_licenses.py` enforces a fail-closed JS licence policy over the pnpm graph (production allowlist MIT/ISC/BSD-2-Clause/BSD-3-Clause/Apache-2.0/0BSD plus CC-BY-4.0 only for `caniuse-lite`; dev-only MIT-0/BlueOak-1.0.0 and MPL-2.0 only for `lightningcss*`; GPL/AGPL/LGPL/SSPL/EUPL/BUSL, unknown, `WITH` and disallowed/unknown compound expressions fail closed; optional `sharp` excluded) and validates the checked-in inventory report `evals/reports/security/r7_js_licenses.json` (140 unique packages: 15 production, 125 development-only). `tools/report_demo.py` reuses `tools/demo.py` with a recording runner in a temporary data directory to generate the checked-in live demo report `evals/reports/demo/r7_demo.json` with an explicit local model (`gpt-oss:20b`), capturing the pre-approval finalize block, explicit approval and finalized verified-citation run; the report records `process-only` sandbox mode and `docker_sandbox_runtime_observed: false` because Docker is unavailable locally. `tools/verify_package_contents.py` allows `LICENSE` and report kind `demo`; offline tests pin the reports and policy/notice consistency. See ADR-0017.

## 10. Deferred / rejected alternatives

| Alternative | Status | Reason |
|---|---|---|
| PyMuPDF | Rejected | AGPL-3.0/commercial incompatible with permissive portfolio (ADR-0002) |
| sqlite-vec | Deferred | Approved primary is Qdrant local embedded; avoid redundant adapters (ADR-0003) |
| Qdrant server / Docker for Qdrant | Not needed for local slice | Local embedded mode sufficient for single-user; Docker is used only for PDF parser isolation in R5 (ADR-0014) |
| FastAPI before R6 | Resolved | R6A API accepted locally; CLI + service facade remained the authority until R6 (ADR-0001, ADR-0015) |
| Next.js UI before R6B | Resolved | R6B UI accepted locally 2026-12-26 after final review ACCEPT WITH MINOR NOTES (notes addressed) with install/typecheck/tests/build/smoke observed; local application commit `9690144` created on top of `04f0a07` (ADR-0016) |
| Next.js proxy / server actions | Rejected | Browser calls loopback R6A directly with its Origin/CSRF/CORS controls; no second HTTP surface (ADR-0016) |
| Full LangChain chains/agents | Not required | LangGraph at R4 only unless a specific requirement justifies more (ADR-0005) |
| OCR, tables, multi-tenant auth | Out of scope | Not required for synthetic text-based contracts |
