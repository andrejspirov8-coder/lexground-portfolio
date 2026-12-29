# LexGround — Implementation Plan

**Next steps** · [Finishing LexGround](superpowers/plans/2026-12-27-project-completion.md)
covers the default Docker demo, release preparation and optional publication
after local acceptance of `v0.1.0`.

**Governance:** one approved release at a time; small reversible changes; explicit acceptance criteria before implementation; independent read-only review before release acceptance; no fabricated results.

## Release roadmap

| Release | Scope | Key deliverables | Exit gate | Status |
|---|---|---|---|---|
| **R0** | Engineering foundation | Governance docs, ADRs, `opencode.jsonc`, `uv` project + lock, minimal package + CLI, smoke tests, offline CI, secret scanner, license checker | R0 checklist in `docs/ACCEPTANCE.md`, CI executed on GitHub, independent review, initial commit approved | Accepted locally and committed (`3cb8102`); CI not executed at R0 acceptance (later R5 run `51142826446` passed); not pushed |
| **R1** | Document ingestion | `pypdfium2` ingestion, page-anchored text + offsets, SHA-256, metadata, storage controls, structured errors, corpus generator + manifest, golden fixtures, CLI `ingest`, tests, ingestion report artifact | R1 checklist in `docs/ACCEPTANCE.md`, ingestion report artifact (`evals/reports/ingestion/r1_ingest.json`), independent review, approval before commit | Accepted locally; final acceptance remediation R1-01–R1-03 complete; R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19 (targeted final read-only verification completed ACCEPT WITH MINOR NOTES); not pushed |
| **R2** | Semantic retrieval | Deterministic page-bounded chunker, hardened loopback Ollama embeddings, embedded Qdrant behind `VectorIndex`, SQLite schema v2/FTS5 lexical baseline, index lifecycle/reconciliation, doc-scoped filter + independent provenance assertion, versioned retrieval benchmark + measured baseline | Zero cross-document leaks, zero provenance failures, zero duplicate vectors after re-indexing, explicit config-mismatch rejection, persistent-index recovery across restarts, offline tests, script-generated report; no invented thresholds | Conditionally accepted locally 2026-12-20 after final verification; independent review ACCEPT WITH MINOR NOTES (minor notes addressed); local commit authorized; not pushed |
| **R3** | Grounded AI analysis | Versioned prompt, Ollama structured-output adapter + fake fixture adapter, Pydantic findings, deterministic citation verifier, abstention contract, golden semantic labels | Zero fabricated citations passing verification; abstention tests; recorded eval report | Accepted locally. Review and verification evidence in PROJECT_STATE. |
| **R4** | LangGraph orchestration + human approval | `workflow.py`, `workflow_store.py`, `workflow_models.py`, `AsyncSqliteSaver`, explicit states, bounded retries, `interrupt` approval, hash-bound approval, append-only audit, resume after restart | Tests prove finalisation blocked until approval; recovery/approval tests pass | Accepted locally |
| **R5** | Security, reliability, evaluation | Parser hardening and sandbox, adversarial injection tests, secret and dependency scans, model preflight, frozen eval sets, full threat-model verification | R5 security checklist complete and release acceptance report | Accepted locally on 2026-12-22. Docker worker and local dependency audit added; launcher, bundled demo, package verifier, clean-install automation and draft release notes prepared. Debian residual risk conditionally accepted; CI workflow edit (`actionlint` passed) executed in GitHub Actions run `51142826446` on temporary pre-acceptance commit `a747405`: quality gate, OSV security audit and native Linux x86-64 PDF sandbox verification all completed success. Final evidence/documentation commit `7132c9b` created and pushed; run `51150746026` on it failed only the security audit on newly published dev-only `pypdf` advisory `GHSA-vxwm-8m4v-3m2w`; patch commit `49650a8` (`pypdf 7.3.1`) passed all three jobs in run `51154102184`. |
| **R6A** | Application interface — API | FastAPI service boundary over existing service facade/workflow, loopback + Origin/CSRF security, full CLI-parity `/api/v1`, background workflow polling, offline API tests | API contract + web-layer security review; R6A checklist in `docs/ACCEPTANCE.md` | Accepted locally on 2026-12-25 after independent review ACCEPT WITH MINOR NOTES (notes addressed); separate local application commit `04f0a07` created on top of `a3d2e12`; not pushed; CI not executed for R6A |
| **R6B** | Application interface — UI | Next.js/TypeScript/Tailwind UI, approval UI, CSP/plain-text finding rendering | UI + web-layer security review; R6B checklist | Accepted locally 2026-12-26 after final independent review ACCEPT WITH MINOR NOTES (notes addressed) on 2026-12-26; implemented locally 2026-12-25 (ADR-0016) with pnpm lockfile/workspace, typecheck, 41 unit + 8 component tests, production build, loopback HTTP/browser smoke observed; separate local application commit `9690144` created on top of `04f0a07` (not pushed); Docker sandbox runtime and CI unobserved |
| **R7** | Portfolio release | MIT project licence, fail-closed JS dependency licence policy/NOTICE/inventory, reproducible synthetic demo report, docs polish, `v0.1.0` release notes and tag preparation | Final acceptance + independent review; no push/publication without explicit approval | Implemented and accepted locally 2026-12-26 on top of `9690144` (ADR-0017): MIT `LICENSE`/PEP 639 metadata, JS policy/report/NOTICE, checked-in live demo report, offline tests and refreshed release notes. Final independent read-only review returned ACCEPT WITH MINOR NOTES (notes addressed); local R7 application commit and annotated local `v0.1.0` tag created locally; not pushed/published; push and publication pending separate approvals |

## R5–R7 acceptance history (2026-12-22 to 2026-12-26)

1. **R5 release accepted locally on 2026-12-22.** The Debian residual risk was
   conditionally accepted on 2026-12-22 (trusted synthetic PDFs only, local
   Docker sandbox required, 30-day review interval, earlier on upstream fixes)
   and the approved CI workflow was applied (`uv 0.14.0`, separate
   `security-audit` job, and `native-linux-verify` job; `actionlint` passed).
   GitHub Actions run `51142826446` on temporary pre-acceptance commit `a747405`
   completed success for the quality gate, OSV security audit, and native Linux
   x86-64 PDF sandbox verification (`status: passed`, `skipped: 0`). The user
   accepted R5 locally and authorized the separate final local
   evidence/documentation commit `7132c9b`, which was created and pushed
   (including setup and release-preparation files, excluding the user's
   uncommitted `opencode.jsonc` change). GitHub Actions run `51150746026` on
   `7132c9b` passed the quality gate and native Linux verification but failed
   the security audit on newly published OSV advisory `GHSA-vxwm-8m4v-3m2w` /
   `CVE-2026-150312` in dev-only `pypdf 6.21.4`; the post-acceptance patch
   commit `49650a8` bumps dev-only `pypdf` to `>=7.2,<8` (locked `7.3.1`),
   passes offline checks, and passed all three jobs in GitHub Actions run
   `51154102184` (native JSON `status: passed`, `passed: 1`, `skipped: 0`,
   image lock SHA-256 `fe2b0e7c...29ad`). No further push, tag, publication or
   deployment is authorized without explicit approval.
2. **Implement R6 application interface in two accepted steps** (unblocked by
   R5 acceptance; R6A authorized 2026-12-25 as split by user decision):
   - **R6A FastAPI service boundary (accepted locally 2026-12-25; separate
     local application commit `04f0a07` created; not pushed):** loopback + Origin/CSRF
     security, full CLI-parity `/api/v1`, document upload/list, background
     workflow polling/recovery, offline API tests, ADR-0015. Local offline
     quality gates and clean-install verification were observed (`446 passed, 2
     deselected`); independent read-only review returned ACCEPT WITH MINOR
     NOTES (minor notes addressed).
   - **R6B Next.js/TypeScript/Tailwind UI (accepted locally 2026-12-26;
     implemented locally 2026-12-25; final review ACCEPT WITH MINOR NOTES,
     notes addressed; local application commit `9690144` created on top of
     `04f0a07`, not pushed):** local-only `web/` app calling the R6A
     API directly on loopback with loopback-validated base URL, per-request
     nonce CSP and static security headers, plain-text rendering, explicit
     review/finalize screens, bounded `localStorage` hints, Node offline logic
     tests and Python source-security tests; ADR-0016. Observed locally:
     `pnpm install --frozen-lockfile --offline` with `pnpm-lock.yaml`/
     `pnpm-workspace.yaml` (`postcss 8.5.35` override, ignored optional
     `sharp`), `pnpm typecheck`, 41 Node unit + 8 Vitest component tests,
     production `pnpm build`, loopback HTTP/nonce/CSP smoke and local Chromium
     workflow smoke (explicit trusted-synthetic `process-only` API mode because
     Docker was unavailable; default remains `required`); `pnpm audit --prod`
     on the final lockfile was user-observed as 0 vulnerabilities; R7 now
     declares the JS licence policy/NOTICE and checked-in inventory. Final full
     independent read-only review on 2026-12-26 returned ACCEPT WITH MINOR
     NOTES; minor notes were addressed (stale R6A README heading, document-link
     ID guard with component test, build-time `NEXT_PUBLIC_*` documentation)
     and final gates rerun. The user accepted R6B locally on 2026-12-26 and
     the separate local application commit `9690144` was created on top of
     `04f0a07` (not pushed); Docker sandbox runtime and CI remain unobserved.
3. **Complete R7 portfolio release (implemented and accepted locally on
   2026-12-26 on top of `9690144`; final independent review returned ACCEPT
   WITH MINOR NOTES and notes were addressed; local R7 application commit and
   annotated local `v0.1.0` tag created locally; not pushed, published or
   deployed; publication authorization remains pending):** per ADR-0017 and the
   approved 2026-12-26
   design, add MIT `LICENSE` and PEP 639 metadata, the fail-closed JS
   dependency licence policy/checker/NOTICE and checked-in 140-package
   inventory, the reproducible live synthetic demo report
   (`evals/reports/demo/r7_demo.json`), package-verifier allowances, offline
   tests, documentation polish and refreshed `v0.1.0` release notes. Observed
   locally: `uv lock --check`, ruff check/format, mypy, offline pytest **477
   passed, 2 deselected**, secret/licence/package/JS-inventory checks, web
   install/typecheck/tests/build and `verify_clean_install --offline-sync
   --skip-docker --model gpt-oss:20b` all passed; Docker PDF sandbox runtime
   success and GitHub Actions CI for R6A/R6B/R7 remain unobserved/unexecuted
   and agent-run `pnpm audit` was not possible (no DNS; user-observed 0
   vulnerabilities on the unchanged lockfile). No push, publication, tag or
   external deployment is authorized by this plan.

## R0 work breakdown (accepted and committed locally `3cb8102`; not pushed; CI not executed on GitHub)

1. **Dependency verification:** official docs checked (OpenCode V2 config/permissions/policies/agents/MCP, pydantic-settings via Context7, GitHub action versions from official repos).
2. **Dependency resolution:** `uv lock` and `uv sync --locked` on Python 3.13 (uv-managed CPython 3.13.14, arm64 macOS). Python 3.13 retained after successful resolution + smoke tests.
3. **Skeleton:** `src/lexground/{__init__,config,cli,service,__main__}.py`; CLI `--help`, `--version`, `config-check`; loopback-only Ollama host validation.
4. **Tests:** 42 offline tests covering config validation, CLI smoke, module entry point, service facade, secret scanner, license policy/expression fail-closed cases and OpenCode config checks.
5. **Quality tooling:** ruff, mypy (strict), `tools/scan_secrets.py`, `tools/check_licenses.py`, `tools/verify_opencode.py`; local `gitleaks` run as supplementary check.
6. **CI:** `.github/workflows/ci.yml` pinned action SHAs, uv 0.13.17, offline quality gate (lock check, lint, format, mypy, tests, secret scan, license check). **Not yet executed on GitHub** (no push/publication). The uv pin was later superseded by the approved 2026-12-22 R5 audit edit (`uv 0.14.0` plus the separate `security-audit` job).
7. **OpenCode workspace config:** `opencode.jsonc` V2 permissions + policies, external research disabled, fail-closed MCP policy, read-only `reviewer` subagent; verified against installed OpenCode 2.5.1 via `tools/verify_opencode.py` (which reads `opencode debug config`/`opencode debug agents`).
8. **Docs/ADRs:** PRD, architecture, plan, state, acceptance, threat model, evaluation, ADR-0001..0008.

## R1 work breakdown (accepted; implemented; independently reviewed; final acceptance remediation R1-01–R1-03 completed; R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; targeted final read-only verification completed ACCEPT WITH MINOR NOTES; not pushed)

1. Added `pypdfium2 5.15.2` (runtime) and `pypdf 6.21.4` (dev-only comparison); lockfile resolved 22 packages, 21 installed distributions; reviewed exact legacy-metadata license override in `tools/check_licenses.py`.
2. Domain models and error codes in `src/lexground/models.py`; SQLite `documents`/`pages` schema and transactional store in `src/lexground/storage.py` (ADR-0009).
3. PDF validation controls: `.pdf` extension, `%PDF-` magic bytes at byte 0, size cap default 20 MiB, page cap default 300, encrypted PDF rejection (`unsupported_encrypted`), zero-byte/malformed/no-extractable-text/size/page errors, generated `<sha256>.pdf` filenames + path containment (`path_escape`), rollback on failure.
4. `pypdfium2` adapter in `src/lexground/pdf.py`: page-by-page text (1-based), deterministic normalization, document-relative page offsets (`text[char_start:char_end] == page.text`), metadata and parser/PDFium versions stored.
5. `pypdf` independent comparison tests against corpus manifest and golden labels; neither parser is the expectation source.
6. Deterministic corpus generator `tools/gen_corpus.py` (seed 42, version `corpus_v1`, 12 PDFs / 93 pages + JSON manifest) and hand-authored golden generator `tools/gen_golden.py` (5 PDFs / 30 pages + labels) checked in under `evals/datasets/`; deterministic PDF writer `tools/pdf_writer.py`.
7. CLI `lexground ingest <pdf>...` → structured JSON/error output; service facade `ingest_file`/`get_document`; offline tests covering error paths, normalization, offsets, provenance, rollback, path escape, CLI contract, corpus regeneration, parser comparison and eval report.
8. Evidence artifact `evals/reports/ingestion/r1_ingest.json` generated by `tools/eval_ingest.py` (commit, dirty flag, deterministic source fingerprint + included file manifest and algorithm, lockfile/corpus hashes, parser versions, actual command, measurements, discrepancies). The report truthfully records the pre-commit evaluation on the uncommitted R1 tree over base commit `3cb8102` (`git_dirty=true`).
9. Final acceptance remediation R1-01/R1-02: CLI exit-code/stream/JSON contract aligned across `cli.py`, ADR-0009, README and tests (exit 0 success; exit 1 ingestion failures with JSON on stderr; exit 2 invalid configuration/usage; `config-check` plain text preserved); deterministic source fingerprint added to the ingestion report and verified against current and staged inputs.
10. Final acceptance R1-03: user-approved OpenCode shell wildcard `*` change (`ask` → `allow`) preserved without other config edits; effective permission ordering and residual limitations verified/documented in ADR-0007, THREAT_MODEL and PROJECT_STATE; committed separately from R1 application code.

**Known R1 limits:** no hard per-parse timeout or process sandbox (byte/page caps only; R5); in-process native PDFium remains a parser-exploit surface to harden/fuzz in R5; crash window can leave an unreferenced hash-named PDF (no overwrite); no OCR/tables/adversarial layouts. See ADR-0009.

## R2 work breakdown (conditionally accepted locally 2026-12-20; independent review ACCEPT WITH MINOR NOTES, minor notes addressed; local commit authorized; not pushed)

1. Added runtime `httpx>=0.27,<1` (resolved `0.29.0`) and `qdrant-client>=1.20,<2` (resolved `1.20.1`); lockfile resolves 37 packages (36 installed distributions: 35 third-party + project); user-approved MPL-2.0 policy exception limited to reviewed `pathspec`/`certifi`; exact `hyperframe 6.1.0` embedded MIT text hash override (`tools/check_licenses.py`, ADR-0010 §10).
2. Deterministic page-bounded chunker `src/lexground/chunking.py`: `page-window-v1`, default 500 chars/80 overlap, stable IDs covering version/doc/ordinal/page/span/text hash, page- and document-relative offsets, config fingerprint, recomputation-based validation; no page-crossing or empty-page chunks.
3. SQLite schema v2 (`storage.py`): chunk records, FTS5 lexical table, per-document `index_state` lifecycle, singleton `vector_index_meta`, append-only `security_events`; v1→v2 migration preserves R1 data; transactional chunk/FTS/ready completion.
4. Hardened embedding adapter (`embeddings.py`, `config.py`): explicit `LEXGROUND_EMBEDDING_MODEL` (no default), loopback-only `httpx` client with proxies/redirects/retries/truncation disabled, explicit timeouts, bounded batches and strict response/identity/dimension validation; optional configured prefixes recorded in fingerprints.
5. Minimal `VectorIndex` protocol and Qdrant local embedded adapter (`index/vector_index.py`, `index/qdrant.py`): cosine collection validation, deterministic UUIDv5 point IDs, minimal metadata/spans/hash payload, document-filtered query/upsert/delete, structured error mapping, permission hardening and lock/corruption handling.
6. Index lifecycle (`index/lifecycle.py`, `service.py`): `pending|indexing|ready|failed`; embedding computed before marking indexing; failure cleanup and recoverability; lock-held reconciliation of interrupted builds and exact ready verification (chunks/FTS/config/point IDs); explicit `--rebuild` resets shared collection/state.
7. Semantic retrieval validation/ranking and lexical FTS5 BM25 baseline (`retrieve.py`): explicit doc scope, Qdrant filter + independent payload/point/chunk/source provenance checks, deterministic tie-break, fail-closed security events (content-free, append-only); lexical path available without Ollama/Qdrant; hybrid deferred.
8. CLI/service (`cli.py`, `service.py`): `index <doc_id> [--rebuild]`, `index-status <doc_id>`, `retrieve <doc_id> --query ... [--top-k N] [--method semantic|lexical]`; R1 exit/stream/JSON contracts preserved; new structured error codes and response models.
9. Benchmark dataset `evals/queries/retrieval_v1*`: 80 queries/136 qrels over 17 R1 fixtures, source-clause spans independent of chunk config, document-disjoint dev/held-out splits (MSA twins separated), 8 styles including 7 unanswerable; generator `tools/gen_retrieval_queries.py`; limitations recorded.
10. Evaluator/metrics `tools/retrieval_metrics.py`, `tools/eval_retrieval.py`: identical isolated conditions for lexical/semantic, top-k=10, span-overlap mapping, Recall@1/3/5/10, MRR@10, clause-deduped graded nDCG@10, page-hit@5, separate unanswerable counts, independent provenance/scope audit, semantic re-index/point-set/config checks, latency/storage/model metadata, deterministic source fingerprint; script-generated report `evals/reports/retrieval/r2_retrieval.json`.
11. Offline tests across chunking, embeddings, schema migration/storage, Qdrant adapter, config, retrieval models, service indexing lifecycle/recovery, service retrieval/security, CLI contracts, metric correctness, evaluator/dataset tamper detection; live Ollama evaluation run bounded locally against installed `nomic-embed-text:latest` only; no model downloads. Measured results in `docs/EVALUATION.md`; decisions/limits in ADR-0010.

**Known R2 limits:** local embedded Qdrant is single-process/exact brute-force and shares one collection across documents (`--rebuild` resets shared state); no abstention (R3), hybrid retrieval, reranking, model-default selection, HTTP API or UI; synthetic template-based 17-document/80-query benchmark with single annotation pass; `git_dirty=true` pre-commit report; report provenance is SHA-256, not a signature.

## R3 implementation sequence

1. Preserve the OpenCode working tree and verify the accepted Git baseline and frozen reports.
2. Finish the scoped analysis pipeline and cover provenance, provider failure and abstention offline.
3. Validate frozen annotations, compare installed candidates on development questions, and
   run the held-out split only for an eligible candidate under frozen configuration.
4. Run offline quality checks and temporary R1/R2 regressions. Record live evidence and
   independent review, then stop for separate R3 commit authorization.

## R4 implementation sequence

1. Reuse an ingested document and the existing R3 analysis service.
2. Persist the run and its checkpoint locally. Pause on a sealed, verified draft.
3. Review an exact draft fingerprint and finalize only after a recorded approval.
4. Verify restart, replay, fail-closed paths, frozen R3 evidence and the local CLI demo.

## R5 first hardening pass

1. Reproduce workflow interruption and competing review behavior with
   separate processes using synthetic fixtures.
2. Bound PDF parsing with a dedicated child, a wall-clock deadline, and a
   capped result. Validate the worker response before storing any document.
3. Re-run the frozen ingestion and retrieval cases. Record observed evidence
   in a new R5 report. Keep full sandboxing, protected CI changes and fresh
   held-out model evaluation separate.

## R7 implementation sequence (implemented and accepted locally 2026-12-26; final review returned ACCEPT WITH MINOR NOTES and notes addressed; local commit and annotated tag created; not pushed)

1. Add MIT `LICENSE` (`Copyright (c) 2026 LexGround contributors`) and PEP 639
   `license`/`license-files` metadata in `pyproject.toml`; keep `hatchling`
   unpinned as a documented public-release gate. Declaring a licence is not
   publication authorization.
2. Implement fail-closed `tools/check_js_licenses.py` over the live pnpm graph
   and checked-in `evals/reports/security/r7_js_licenses.json` (140 unique
   packages: 15 production, 125 development-only), with ADR-0017 and
   `docs/THIRD_PARTY_NOTICES.md` covering production packages, `caniuse-lite`
   CC-BY-4.0 attribution and dev-only MIT-0/BlueOak-1.0.0/MPL-2.0 exceptions;
   optional `sharp` remains excluded.
3. Implement `tools/report_demo.py` over `tools/demo.py` (recording runner,
   temporary data directory, explicit local model) and check in the live
   synthetic NDA demo report `evals/reports/demo/r7_demo.json` with truthful
   dirty-tree provenance and `process-only`/`docker_sandbox_runtime_observed:
   false` limitations; add fail-closed validation and offline tests.
4. Allow top-level `LICENSE` and report kind `demo` in the package verifier;
   keep synthetic-input regeneration and binary/secret checks intact. Update
   docs, `v0.1.0` release notes and acceptance evidence; run full local gates,
   web gates, clean-install (`--skip-docker --offline-sync --model gpt-oss:20b`)
   and explicit `process-only` launcher demo smoke.
5. Complete final independent read-only review and address notes; stop for
   explicit user R7 acceptance. After separate explicit approvals, the local R7
   commit and annotated local `v0.1.0` tag were created; never push, publish or
   deploy without explicit approval (none performed).

## R4–R5 planning notes

- **R2:** baseline recorded; future threshold policy requires user review and an agreed tolerance before gating; hybrid retrieval remains a follow-up.
- **R4:** LangGraph only; no full LangChain unless justified by a specific requirement; checkpointer SQLite in separate DB; explicit approval tests.
- **R5:** consolidate security/eval; add dependency vulnerability audit, broader secret scanning, parser adversarial tests; freeze evaluation sets.

## Deferred items

- FastAPI (R6A, accepted locally 2026-12-25; local commit `04f0a07` not pushed), Next.js UI (R6B, accepted locally 2026-12-26 after final review ACCEPT WITH MINOR NOTES, notes addressed; local application commit `9690144` on top of `04f0a07`, not pushed), OCR/tables (not planned), sqlite-vec (deferred, not planned unless required), Qdrant server/Docker (not needed), multi-tenant auth (out of scope), remote model providers (prohibited for document data). Publication, deployment and any later release are not authorized; R7 was accepted locally on 2026-12-26 after final independent review returned ACCEPT WITH MINOR NOTES (notes addressed), and its local application commit and annotated local `v0.1.0` tag were created locally (not pushed).
