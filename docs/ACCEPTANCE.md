# LexGround — Release Acceptance Criteria

**Governance:** acceptance requires observed evidence; unexecuted checks are recorded as "not executed"; unrun metrics are `not_measured`. Independent read-only review is required before release acceptance. Historical R0–R2 sections record CI as not executed as of those acceptance dates; the later R5 temporary verification commit `a747405` executed GitHub Actions run `51142826446` successfully (quality, security audit, and native Linux x86-64 sandbox verification).

---

## R0 — Engineering foundation (accepted; committed locally `3cb8102`)

**Status:** Implemented; four independent read-only reviews completed (Reviews 1–3 CHANGES REQUIRED; Review 4 ACCEPT WITH MINOR NOTES); user approved R0 and initial local commit created; not pushed.

### Scope boundary
- [x] R0 foundation files only: `AGENTS.md`, `opencode.jsonc`, `.opencode/agents/reviewer.md`, `README.md`, `.gitignore`, `.env.example`, docs + ADRs, `pyproject.toml`, `uv.lock`, minimal package skeleton (`config.py`, `cli.py`, `service.py`), smoke tests, CI workflow, quality tools.
- [x] No R1 functionality (no PDF parsing, ingestion, chunking, retrieval, indexing, model calls, orchestration or approval logic).
- [x] No publication, deployment, paid services, model downloads or global configuration changes.

### Acceptance checklist (evidence recorded in `docs/PROJECT_STATE.md`)

| Criterion | Status | Evidence |
|---|---|---|
| `uv lock` resolves on Python 3.13 and `uv sync --locked` installs in repo-local `.venv` | Pass | 20 packages resolved (18 third-party + project + win32-only `colorama`); 19 installed in `.venv`; CPython 3.13.14 (uv-managed), arm64 macOS |
| `uv run lexground --help` exits 0; `--version`, `config-check`; `python -m lexground --version` | Pass | Command output recorded in PROJECT_STATE |
| Invalid/fake environment rejected by config validation | Pass | `LEXGROUND_ENVIRONMENT=invalid` exits 2; non-loopback `LEXGROUND_OLLAMA_HOST` rejected (tests) |
| `uv run pytest` green (42 offline smoke tests) | Pass | `42 passed in 0.40s`; marker-filtered `42 passed in 0.39s` |
| `uv run ruff check .` and `uv run ruff format --check .` green | Pass | `All checks passed!`; `uv run ruff format --check src tests tools` -> `16 files already formatted`; `uv run ruff format --check .` -> `34 files already formatted` (Ruff 0.17.8 `.` traversal visits 34 repository files, including non-Python/Markdown paths) |
| `uv run mypy` green (strict, src/tests/tools) | Pass | `Success: no issues found in 16 source files` |
| `opencode.jsonc` V2-native, schema-shaped, validated against installed 2.5.1 | Pass | `tools/verify_opencode.py` checks plugin output via `opencode debug config`/`opencode debug agents`; all 102 project permissions and 70 policies loaded |
| Project permissions override global allow-all; external research disabled; reviewer read-only | Pass | Verified effective order: global allow-all idx 0; sampled build denies after allow-all 3/3; `share` disabled; MCP fail-closed ordering; `.env.example` read/edit policy ordering; reviewer wildcard denies last; 110 effective build permission rules |
| `.gitignore` excludes `.env*` except `.env.example`, keys, stores, SQLite WAL/SHM/journal, models, coverage; `.env.example` has placeholders only | Pass | Files inspected; custom secret scan 0 findings; gitleaks `no leaks found` |
| `docs/*` present: PRD, ARCHITECTURE, IMPLEMENTATION_PLAN, PROJECT_STATE, ACCEPTANCE, THREAT_MODEL, EVALUATION + ADR-0001..0008; README accurate | Pass | Files created and cross-checked during remediation |
| No fabricated results; unexecuted CI reported honestly; review record appended | Pass | Four review verdicts recorded in PROJECT_STATE; ruff `.`/Python counts clarified; **CI not executed on GitHub at R0 acceptance** (no push/publication at that time; later R5 temporary commit CI run `51142826446` passed) |
| Independent read-only review before acceptance | Pass | Reviews 1–3 CHANGES REQUIRED, remediation applied; Review 4 targeted re-review **ACCEPT WITH MINOR NOTES** (no blockers/material findings; non-blocking notes recorded in PROJECT_STATE) |
| Initial commit approved and created | Pass | User approved; initial local commit `chore: establish R0 engineering foundation` created with exactly the 40 approved files; not pushed |
| CI green on GitHub | **Not executed at R0 acceptance** | Local checks verified on macOS arm64; GitHub Actions required push (not approved at R0). Later observed: R5 temporary pre-acceptance commit `a747405`, run `51142826446` completed success for all three jobs |

### R0 review gate
- [x] Independent read-only review 1 completed (CHANGES REQUIRED).
- [x] Independent read-only review 2 completed (CHANGES REQUIRED).
- [x] Independent read-only review 3 completed (CHANGES REQUIRED).
- [x] Material defects corrected within R0 scope.
- [x] Targeted independent read-only re-review completed (Review 4: ACCEPT WITH MINOR NOTES).
- [x] User approval of initial commit.
- [x] Initial local commit created; not pushed.
- [ ] CI execution on GitHub (requires publication; not authorised in R0 execution).

---

## R1 — Document ingestion (accepted locally; final acceptance remediation R1-01–R1-03 complete; R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; targeted final verification completed ACCEPT WITH MINOR NOTES)

**Status:** Implemented on top of R0 commit `3cb8102d0e9c1d87978cf31ecb9487ec7f02c7ee`; initial independent read-only review and targeted re-review both completed **ACCEPT WITH MINOR NOTES** (no blockers/material findings), minor items addressed; user conditionally accepted R1 on 2026-12-18 and approved final acceptance remediation plus local commits; fresh final read-only review returned **CHANGES REQUIRED** for pre-commit status/split documentation only (no code/security/architecture/R2+ blocker), remediation applied; targeted fresh read-only re-review of the split returned **CHANGES REQUIRED** only for final-overlay post-commit status wording, corrected before commit creation; targeted final read-only verification completed **ACCEPT WITH MINOR NOTES** (no blockers/material defects; minor note to replace pending-verification wording with observed outcome applied); **R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; not pushed**. No R2+ functionality exists.

### Scope
Synthetic text-based PDF ingestion using primary `pypdfium2`, with `pypdf` as an independent comparison in tests (neither treated as unquestionable ground truth); page-level provenance; SQLite persistence for documents/pages; deterministic synthetic corpus generator and manifest; hand-authored golden set; CLI `ingest` via service facade. No retrieval, embedding, LLM analysis or UI.

### Acceptance criteria (verifiable)

**CLI / service**
- [x] `uv run lexground ingest <pdf>...` (CLI delegates to `LexGroundService.ingest_file`) emits schema-valid structured JSON: `doc_id`, `sha256`, `page_count`, `parser` name/version, `metadata`, `pages[{page_no, text, char_start, char_end}]` with 1-based pages and documented document-relative offsets into top-level `text = "\n".join(page.text...)` satisfying `text[char_start:char_end] == page.text` (convention clarified in ADR-0009; manifest clause spans are page-relative).
- [x] CLI contract aligned across implementation, ADR-0009, README, ACCEPTANCE and tests without changing already-correct behavior: success exit 0; ingestion failures exit 1 with single-line structured JSON errors on stderr; invalid configuration exit 2 (`ingest` emits JSON `invalid_configuration`; `config-check` retains plain-text diagnostic); argparse usage errors exit 2 on stderr; mixed multi-file results emit successes on stdout and failures on stderr.
- [x] Structured error responses (no tracebacks) with stable codes for `malformed_pdf`, `unsupported_encrypted`, `zero_byte`, `oversized_file`, `too_many_pages`, `unsupported_type`, `path_escape`, plus `no_extractable_text`, `file_not_found`, `storage_error`, `invalid_configuration` (documented in ADR-0009).

**Ingestion controls**
- [x] PDF-only validation: case-insensitive `.pdf` extension + `%PDF-` magic-byte check at byte 0 (no HTTP/Content-Type surface in R1).
- [x] Configurable size cap (default 20 MiB) and page cap (default 300) enforced with structured errors (`oversized_file`, `too_many_pages`).
- [x] Encrypted PDFs rejected with `unsupported_encrypted`.
- [x] Text-only extraction: never executes JavaScript, launch actions or attachments; tested with an open-action JavaScript entry and embedded attachment; no page rendering.
- [x] Generated storage filename `<sha256>.pdf` with path-containment check (escaping/symlinked storage paths rejected as `path_escape`); original filename kept only as sanitized metadata; existing stored files never overwritten and verified by hash.
- [x] SHA-256 computed and equals `shasum -a 256`; parser name/version and PDFium version persisted; page → document hash provenance preserved in SQLite with transaction rollback and no-overwrite checks.
- **Known limit:** no per-parse timeout/process sandbox; byte/page caps only, deferred to R5 (ADR-0009, THREAT_MODEL §4).

**Corpus & extraction quality**
- [x] `uv run python tools/gen_corpus.py --seed 42 --version corpus_v1` produces 12 synthetic contracts (NDA 2, MSA 3, SaaS 3, employment 2, lease 2; 93 pages) + `manifest.json` (doc_id, SHA-256, page_count, document-relative page spans, page-relative clause spans, parties/dates/governing law) under `evals/datasets/corpus_v1/`; corpus is checked in; regeneration produces byte-identical PDFs and manifest (verified by tests and explicit regeneration).
- [x] Five hand-authored 6-page golden PDFs (one per contract type) with labels derived from authored strings in `tools/gen_golden.py`; tests compare `pypdfium2 5.15.2` and `pypdf 6.21.4` outputs against both corpus manifest and golden labels; 0 discrepancies observed, neither parser used as sole oracle.
- [x] Determinism: re-ingesting the same file returns identical content/hash/page records and leaves counts and stored file unchanged (fresh stores reproduce identical records apart from timestamps); no network, no OCR, synthetic documents only.

**Evidence & review**
- [x] Offline tests (**113 passed**, recorded in `docs/PROJECT_STATE.md`) cover provenance, bounded offsets including out-of-bounds rejection, normalization (including U+2028/U+2029), all structured error paths, active content, rollback, path escape, filename sanitization, corrupted-record and tampered-`parser_name` fail-closed reads, CLI JSON/errors/exit codes/streams/usage errors, corpus/golden regeneration, parser comparison and eval report generation with actual command arguments; CI-equivalent marker command green locally.
- [x] Script-generated evidence artefact `evals/reports/ingestion/r1_ingest.json` with commit, dirty flag, `uv.lock` SHA-256, dataset hashes, parser versions, actual command, measured counts and discrepancies, plus deterministic `source_fingerprint` (SHA-256 over 33 included files, sorted manifest and algorithm recorded): `278f807e3d832c4d0dbb048eeb085f2fc268b26bbe0d1c00e8dec86f37b4f0fb`; report SHA-256 `dc19f175ac2fbf825ea2a0ee0fd5d2084e1eaf14a3dcffe2b344d562de7245cd`; truthful base commit `3cb8102d...`, `git_dirty=true`; exclusions cover generated report, Git metadata, local env/secrets, runtime DBs/caches, OpenCode config and docs/tests/CI.
- [x] Independent read-only R1 review and targeted re-review completed: **ACCEPT WITH MINOR NOTES** (no blockers/material findings); minor items addressed.
- [x] R1 conventions documented (ADR-0009) and `docs/PROJECT_STATE.md` updated with review/remediation record; fresh final read-only review returned **CHANGES REQUIRED** only for pre-commit status/split documentation (corrected), targeted fresh read-only re-review of the split returned **CHANGES REQUIRED** only for final-overlay post-commit status wording (corrected before commit creation); targeted final read-only verification completed **ACCEPT WITH MINOR NOTES** (no blockers/material defects; pending-verification wording updated).
- [x] R1 application commit created locally; separate approved OpenCode configuration commit created locally after it (not part of this R1 application commit); CI on GitHub remains **not executed** (no push/publication).

### R1-03 — Approved OpenCode configuration (separate commit)

**Status:** User-approved `opencode.jsonc` shell wildcard `*` change (`ask` → `allow`) preserved with no other configuration edits; effective configuration verified read-only; limitations documented in ADR-0007 addendum, THREAT_MODEL §9 and PROJECT_STATE; separate local commit created on 2026-12-19; not pushed.

- [x] `opencode.jsonc` carries only the approved shell wildcard effect change (plus its explanatory comment); no other configuration edits.
- [x] Effective project configuration re-verified read-only: 110 effective build permission rules, 102 project permissions, 70 project policies, global allow-all precedes project rules, 55 shell rules (wildcard allow + 20 narrow allows + 34 denies, no shell asks), 35 shell policy hard denies, reviewer loaded read-only.
- [x] Limitations documented: shell rules are pattern-based guardrails, not an OS sandbox; non-denied commands may run without approval. Use the filtered verification tool rather than printing effective configuration.
- [x] Approved OpenCode configuration commit created separately after the R1 application commit (not pushed).

---

## R2 — Semantic retrieval (conditionally accepted locally 2026-12-20; independent review ACCEPT WITH MINOR NOTES, minor notes addressed; local commit authorized; not pushed)

**Status:** Conditionally accepted locally by the user on 2026-12-20 on top of accepted R1 HEAD `d26a82f96fc50efc1a53d59f78c3b4c441a838c3`, after final verification: R1 ingestion regression evaluation returned 17 documents / 123 pages / 0 discrepancies / 0 issues with the checked-in R1 report unchanged; R2 report source fingerprint, dataset/lock/config hashes and metrics verified; full local verification suite green; independent read-only review completed **ACCEPT WITH MINOR NOTES** (no blockers or material findings; minor notes addressed). **Local R2 application commit authorized; not pushed; GitHub CI not executed; R3 was outside the R2 release.** The measured results are a reproducible baseline, not a production retrieval threshold; `nomic-embed-text:latest` is the single measured installed candidate, not extensively benchmarked and not a production default.

### Scope

Deterministic page-bounded chunking; loopback-only Ollama embeddings; embedded Qdrant behind a minimal `VectorIndex`; SQLite schema v2 (`chunks`, FTS5 `chunk_fts`, `index_state`, `vector_index_meta`, append-only `security_events`); index lifecycle/recovery; document-scoped semantic and lexical retrieval; CLI/service facade; versioned synthetic benchmark; offline tests; ADR-0010 and evidence docs. No R3 analysis, LangGraph, frontend, hybrid retrieval, reranking or embedding-model default selection.

### Acceptance criteria (evidence recorded in `docs/PROJECT_STATE.md`, `docs/EVALUATION.md` §2 and ADR-0010)

**Chunking and provenance**
- [x] Configurable maximum size/overlap (`chunk_max_chars` 1–4000, `chunk_overlap_chars` 0 ≤ overlap < max); chunks never cross page boundaries; empty pages produce no chunks; single-character, long-text, Unicode and overlap cases tested.
- [x] Every chunk preserves normalized text, `doc_id`, 1-based page number, document-relative `char_start`/`char_end`, page-relative `page_char_start`/`page_char_end`, SHA-256 and a deterministic stable ID incorporating document, position and algorithm version; algorithm/config version recorded.
- [x] Invariants `document.text[char_start:char_end] == chunk.text` and `page_text[page_char_start:page_char_end] == chunk.text` enforced by models and tested; persisted chunks are re-derived and every field compared before index/retrieval use (`validate_chunks_for_document`).

**Embedding provider (Ollama)**
- [x] Typed provider interface; loopback-only endpoint; cloud-tagged models (`:cloud`/`-cloud`) rejected; explicit connect/read/write/pool timeouts; bounded batches (1–256); `truncate=false`; count, dimensions, finite numeric values and empty-result validation; structured errors.
- [x] Model tag, digest, dimensions, options and document/query prefixes recorded in index metadata and the evaluation report; cross-model index mixing rejected via config fingerprint checks.
- [x] Installed models only; `nomic-embed-text:latest` (digest `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`, 768 dims) was the only measured candidate; no downloads and no declared default model.

**Vector index (Qdrant local embedded)**
- [x] Persistent local storage, cosine configuration, deterministic UUIDv5 point IDs, minimal payload metadata; collection dimension/model/chunk-config validation; idempotent re-indexing with zero duplicate points; explicit `--rebuild`; explicit resource close and local lock/concurrent-access handling.
- [x] Corrupt/stale/incomplete state detection; explicit `pending`/`indexing`/`ready`/`failed` lifecycle; partial/failed indexes unavailable to retrieval; failure between Qdrant writes and SQLite completion tested and recovered; index treated as derived/rebuildable (no assumed atomicity with SQLite).

**Retrieval**
- [x] Explicit `doc_id` scope; Qdrant server-side document filter plus independent post-retrieval allowlist/provenance resolution against SQLite chunks; stale/missing/inconsistent/unauthorized references rejected; deterministic tie-break `(-score, page_no, page_char_start, chunk_id)`; bounded top-k; structured rank/score/doc/page/offset results; similarity documented as not probability.
- [x] Twin-document fixtures (`msa_02` dev, `msa_03` held-out) tested for zero cross-document leakage; scope/provenance violations fail closed and append security events without document/query text in messages.
- [x] Deterministic lexical baseline using SQLite FTS5 BM25 under the same scopes, queries, qrels and top-k; no hybrid implementation (recorded as follow-up).

**Benchmark and metrics**
- [x] Versioned independently labelled synthetic dataset `retrieval_v1`: 80 queries (40 dev / 40 held-out), 136 qrels resolved from R1 clause-span labels (grade 2 = 82, grade 1 = 9, grade 0 = 45); styles cover exact term, paraphrase, defined term, similar cross-document clause, date/money/notice, negation/exception, multi-passage and unanswerable; labels reference page + page-relative character spans, never chunk boundaries.
- [x] Document-disjoint dev/held-out split separating the MSA twins; configuration frozen before the single final held-out run; methodology, coverage and limitations documented in `docs/EVALUATION.md` and the dataset manifest (single authored pass, no second reviewer).
- [x] Recall@1/3/5/10, MRR@10, nDCG@10, page-hit@5, cross-document leak count/rate, provenance failures, duplicate vectors, indexing duration, retrieval latency, index size and model identity/dimension recorded; answerable ranking and unanswerable counts reported separately; lexical and semantic measured under identical conditions; no superiority claim beyond the observed run.

**Mandatory gates (observed in the final run)**
- [x] 100% valid chunk provenance; 0 provenance failures for both methods.
- [x] Zero cross-document leakage: 0 leaks over 638 lexical and 708 semantic returned hits.
- [x] Zero duplicate vectors after repeated indexing: 187 expected/actual points, 0 duplicate point errors, identical counts on re-index.
- [x] Zero silently truncated embeddings: `truncate=false`, count/dimension/finite validation, 0 embedding errors; incompatible model/chunk configuration rejected (`index_config_mismatch`).
- [x] Persistent index recovery across restarts and lock conflicts tested; retrieval from incomplete/failed indexes fails closed; interrupted indexing reconciled to `failed` (`index_interrupted`).
- [x] Full offline suite green (**243 passed**); R1 ingestion regression tests and frozen R1 report/dataset checks remain green; no R1 code regressions.
- [x] Reproducible fingerprints: source fingerprint `fe9bc220...19a03` over 43 files, lock SHA-256 `37a1069c...967`, dataset/config hashes recorded; generated report excluded from its own fingerprint; report records base commit `d26a82f...`, `git_dirty=true`, `main`.
- [x] Truthful reporting: all requested checks passed; unmeasured items are `not_measured`; remote CI is **not executed**.

**CLI/service**
- [x] `lexground index <document-id>` and `lexground index-status <document-id>` emit `IndexStatus` JSON; `lexground retrieve <document-id> --query <query> --top-k 5` emits `RetrievalResponse` JSON; R1 stdout/stderr/exit conventions preserved (runtime errors exit 1 with single-line structured JSON; invalid configuration exit 2).
- [x] Optional documented flags (`--rebuild`, `--method lexical|semantic`) behave as documented; no unrelated admin commands.

**Security and isolation**
- [x] Local-first only: loopback Ollama endpoint, no external transmission, no paid APIs, no secrets, synthetic documents only; document/embedding payloads are not logged.
- [x] Runtime SQLite/Qdrant indexes and reports are untracked; index/SQLite permissions and path containment tested; explicit document isolation preserved end-to-end.
- [x] Approved OpenCode configuration unchanged; no global configuration changes; no R3/R4 code, LangGraph, frontend or model downloads.

**Evidence and review gate**
- [x] ADR-0010, `docs/EVALUATION.md` §2, `docs/ARCHITECTURE.md`, `docs/THREAT_MODEL.md`, `docs/IMPLEMENTATION_PLAN.md`, `README.md` and this checklist updated; script-generated report `evals/reports/retrieval/r2_retrieval.json` (SHA-256 `037b5f98...1728`) recorded.
- [x] Independent read-only `reviewer` review of the uncommitted R2 working tree completed: **ACCEPT WITH MINOR NOTES** — no blockers or material defects; minor documentation-consistency and test-hygiene notes addressed within R2 scope (PRD/AGENTS/ADR-0008 status and dependency wording, ADR-0010 crash-window/`ensure_chunks` notes, checked-in report fingerprint test; protected R0 reviewer prompt, unpinned `hatchling`/undeclared licence and documented operational limits remain recorded).
- [x] Final acceptance verification (2026-12-20): R1 ingestion regression against current R2 code with temporary output returned 17 documents / 123 pages / 0 discrepancies / 0 issues with measurements, database checks and datasets identical to the accepted baseline and checked-in `r1_ingest.json` unchanged (SHA-256 `dc19f175...45cd`); R2 report SHA-256, 43-file source fingerprint, dataset/lock/config hashes and metrics verified; full local verification suite green (243 passed); GitHub Actions CI remains **not executed**.
- [x] User conditional acceptance of R2 on 2026-12-20 after final verification; local R2 application commit authorized for creation (not pushed; GitHub CI not executed).

### R2 measured baseline (final run 2026-12-19)

| Slice | Method | R@1 | R@3 | R@5 | R@10 | MRR@10 | nDCG@10 | page-hit@5 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Combined (73 queries / 82 targets) | lexical | 0.8973 | 0.9932 | 0.9932 | 1.0000 | 0.9726 | 0.9699 | 0.9932 |
| Combined (73 / 82) | semantic | 0.9178 | 1.0000 | 1.0000 | 1.0000 | 0.9863 | 0.9840 | 1.0000 |
| Dev (37 / 40) | lexical | 0.8784 | 1.0000 | 1.0000 | 1.0000 | 0.9459 | 0.9524 | 1.0000 |
| Dev (37 / 40) | semantic | 0.9595 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9909 | 1.0000 |
| Held-out (36 / 42) | lexical | 0.9167 | 0.9861 | 0.9861 | 1.0000 | 1.0000 | 0.9878 | 0.9861 |
| Held-out (36 / 42) | semantic | 0.8750 | 1.0000 | 1.0000 | 1.0000 | 0.9722 | 0.9768 | 1.0000 |

- **Unanswerable (7 queries, no qrels):** lexical returned 39 hits (mean 5.57), semantic 50 (mean 7.14); descriptive only — R2 has no abstention mechanism.
- **Security:** 0 cross-doc leaks, 0 provenance failures, 0 duplicate hit chunks, 0 response-contract failures, 0 retrieval errors for both methods over all 80 queries.
- **Indexing:** 17/17 documents ready, 187 points, 768 dimensions, 0 duplicate point errors, 0 point-set mismatches; first build 4.528 s, repeat 5.105 s.
- **Latency/storage:** lexical mean 0.00285 s / p95 0.00335 s, SQLite 630,784 bytes; semantic mean 0.11948 s / p95 0.13408 s, SQLite 729,088 + Qdrant 1,561,178 bytes = 2,290,266 bytes. Single-machine measurements, not a tuned performance benchmark.

### R2 known limitations

- 80 synthetic queries with shared templates and a single authored annotation pass; no inter-annotator agreement, no real contracts, no OCR/layout variety.
- `nomic-embed-text:latest` is the only installed candidate measured; no embedding-model selection or production default is declared.
- Lexical and semantic scores are not calibrated probabilities and are not numerically comparable across methods; the observed differences are descriptive only.
- No hybrid retrieval, reranking, abstention, query expansion or latency optimisation in R2.
- Local macOS arm64 evidence only; GitHub CI remains **not executed** (no push authorization).
- Remaining technical debt: unpinned `hatchling` build backend; project licence undeclared at R2 (resolved by R7 MIT `LICENSE`); protected R0-worded reviewer prompt; local embedded Qdrant single-process/exact search with shared collection/rebuild semantics; R2 report live-fingerprint test must be converted to frozen-historical pinning or report regenerated when R3 changes shared source inputs; no production retrieval threshold.

---

## R3 — Source-grounded analysis

The user accepted R3 locally and authorized its local commit on 2026-12-21. Recorded evidence is in [PROJECT_STATE](PROJECT_STATE.md) and
the [analysis report](../evals/reports/analysis/r3_analysis.json).

- [x] Strict draft and status-specific result contracts tested offline. Accepted
  answers contain only claim text, and each claim carries verified references.
- [x] Contiguous source matches independently resolve within the visible
  passage with page/document offsets. Wrong document, wrong page, bad chunk,
  fabricated text, ambiguous matches and out-of-context references fail closed.
- [x] Deterministic no-evidence abstention, claim-free model abstention and
  separate technical failure responses are covered. No analysis tool or
  approval action is exposed to document or model content.
- [x] R1/R2 offline suites and byte-identical historical evidence are verified.
  R3 uses its own frozen dataset, policy and observed evaluation artifact.
- [x] Independent read-only review completed. Material findings were corrected
  and checked in a targeted follow-up.
- [x] Actual Ollama development comparisons and a frozen GPT-OSS held-out run
  completed. Held-out responses were 14/14 schema valid, with 10/10 resolving
  citations, zero accepted fabricated or cross-document citations and zero
  provenance failures. Correctness was 7/10 with three partial answers.
- [x] User acceptance and separate local commit authorization on 2026-12-21.

## R4 — Local review and approval

The R4 CLI workflow starts with a previously ingested synthetic document.
The user accepted R4 and authorized its local commit.

- [x] LangGraph uses a separate SQLite checkpoint database and synchronous
  checkpoint writes at the review pause.
- [x] A sealed answer can be loaded in a new process. Reviewing it does not
  repeat generation.
- [x] Approval binds the reviewer label, decision, time, run ID and fingerprint
  of the full analysis and evidence. The decision audit is append-only.
- [x] An unapproved, rejected, changed, failed, or abstained run cannot produce
  a final report. A model-generated approval field cannot open the review gate.
- [x] Exact review replay and repeated finalization are safe, including when
  review was recorded before the graph checkpoint was written.
- [x] Corrupt run and checkpoint data return content-free errors. A late
  analysis result does not open review after the deadline.
- [x] Independent read-only review and targeted verification addressed integrity
  and checkpoint error findings.
- [x] The local GPT-OSS CLI demo recovered the same draft across processes,
  blocked pre-approval finalization, and finalized after an explicit CLI approval.
- [x] User accepted R4 and authorized the local commit.

## R5 first hardening pass

This slice covers parser process containment and workflow recovery. Full
R5 release acceptance was decided separately on 2026-12-22 (see R5 release
candidate).

- [x] Controlled timeout, worker failure, invalid output and oversized output
  tests leave no partial document. Valid retry succeeds.
- [x] Separate processes test interruption during analysis, interruption after
  a durable approval, and competing review while the workflow lock is held.
  Recovery preserves one approval and its original fingerprint.
- [x] R1 ingestion and R2 retrieval regressions reproduce the frozen baseline.
  All four historical evaluation reports remain byte-identical.
- [x] Independent review findings on enforcing the worker deadline were
  addressed. The report records the commands, source and observed checks.
- [x] User accepted the first R5 pass and authorized its local commit on 2026-12-21.

## R5 release candidate

- [x] Default Docker isolation exercised on Apple Silicon with ARM64 and emulated AMD64 images. Both runs prove memory, swap, process, network and filesystem restrictions, deadlines, parser error handling, cleanup, and a successful retry.
- [x] Local locked Python dependency audit and offline threat-model regressions pass. Baseline ingestion and retrieval and the committed historical reports are verified in the [R5 evidence](../evals/reports/security/r5_release.json).
- [x] Reconcile the pinned Debian image against the upstream tracker and inventory both bundled PDFium binaries. Record the results in the [R5 advisory review](../evals/reports/security/r5_advisory_review.json).
- [x] Qualify pypdfium2 5.16.0 and verify the five previously tracked PDFium fixes in the source history of the binaries shipped for both worker architectures. Verify that a document ingested with 5.15.2 retains its source text and parser provenance after re-ingestion. [Current candidate evidence](../evals/reports/security/r5_acceptance_candidate.json)
- [x] Resolve or explicitly accept the remaining Debian findings. The
  refreshed image scan and Debian tracker show 98 open matches and one
  undetermined match. Explicit conditional acceptance was recorded on
  2026-12-22 for trusted synthetic PDFs only, with the local Docker sandbox
  required and a 30-day review interval (next due by 2027-01-21, earlier on
  upstream fixes). Recorded in the
  [candidate evidence](../evals/reports/security/r5_acceptance_candidate.json)
  as `accepted_with_conditions`; the reviewed findings are
  `evals/reports/security/r5_accepted_debian_baseline.json`.
- [x] Run `uv run --no-sync python -m tools.verify_r5_native_linux` on a trusted non-emulated Linux x86-64 runner and record its passing JSON. Observed in GitHub Actions run `51142826446` on temporary pre-acceptance commit `a7474050a9aa4fb85dc0b7013c25e07fcad5cf75` (`native-linux-verify` job, ubuntu-latest): JSON `status: passed`, host Linux x86_64, kernel `7.0.0-1024-azure`, Docker `29.4.2`, preflight `sandbox_ready: true`, image architecture `amd64`, image ID `sha256:6540caa9...6dd06`, lock SHA-256 `6f1aaa83...90f80` matching `uv.lock`, sandbox test `passed: 1`, `skipped: 0`, JUnit SHA-256 `0ea11c55...d7501`.
- [x] Add the protected automated audit/workflow after explicit approval on
  2026-12-22: the quality job pins `uv 0.14.0`; a separate `security-audit`
  job runs `tools.audit_dependencies` and builds the lock-labelled PDF worker
  before `tools.audit_pdf_base` with the reviewed Debian 99-entry baseline;
  the `native-linux-verify` job runs `tools.verify_r5_native_linux`. Accepted
  findings return `accepted_findings` (exit 0); new advisories or scanner
  failure fail the job. `actionlint` passed. GitHub Actions run `51142826446`
  on `a747405` completed success for all three jobs (`Quality gate (offline)`,
  `Security audit (OSV, network)`, `Native Linux x86-64 PDF sandbox
  verification`), including the live `--baseline` Docker/OSV audit. Baseline
  expiry is a manual governance obligation (next review due 2027-01-21), not
  mechanically enforced by the gate; offline tests and a direct evaluation of
  the recorded 99 advisories also verified the gate semantics locally.
- [x] User accepted R5 release locally on 2026-12-22 and separately authorized the final local evidence/documentation commit (excluding the user's uncommitted `opencode.jsonc` change).

## Local setup, package and release preparation (2026-12-22; included in R5 acceptance)

These changes prepare local setup and release review without starting R6 or
granting publication. They were included in temporary pre-acceptance commit
`a747405` (pushed to the private GitHub repository for CI verification); R5 was
accepted locally by the user on 2026-12-22 and the separate final local
evidence/documentation commit was authorized.

- [x] Single launcher `./lexground` syncs the locked environment on first use,
  builds and caches the local Docker PDF image, and dispatches CLI or demo
  commands. Observed: `./lexground config-check`, `pdf-sandbox-check`,
  `ingest` and `demo` passed locally on Apple Silicon arm64.
- [x] Bundled synthetic demo `./lexground demo --model gpt-oss:20b` exercised
  ingest, lexical analysis, pre-approval finalization block, explicit local
  approval and finalization in a temporary data directory.
- [x] Package-content verifier checks only intended files and confirms all 21
  checked-in PDFs, manifests and labels are byte-identical to regeneration
  from the synthetic fixture generators. Observed: 177 files, 3 datasets
  byte-identical, 0 findings.
- [x] Automated clean-install walkthrough copies only intended files to a fresh
  temporary directory and runs locked sync, configuration check, sandbox
  preflight, synthetic ingestion, optional demo and offline tests. Observed:
  all phases passed on arm64 with automatic offline-cache fallback, bundled
  demo finalized, and 367 offline tests passed.
- [x] Draft local release notes and proposed `v0.1.0` tag are prepared in
  [`docs/RELEASE_NOTES.md`](RELEASE_NOTES.md); no release tag or publication was
  created. Temporary pre-acceptance commit `a747405` and final local
  evidence/documentation commit `7132c9b` were pushed to the private GitHub
  repository. Public source release requires a separate licence decision and
  publication authorization.
- [x] Independent read-only review completed for the setup/release and prior
  CI-edit delta: first pass CHANGES REQUIRED (stale current-state/architecture
  documentation), remediation applied, follow-up ACCEPT WITH MINOR NOTES;
  minor wording notes addressed. A later follow-up on the risk-acceptance
  recording and CI edit returned CHANGES REQUIRED (CI baseline gate would fail
  on accepted Debian findings); remediation added the reviewed baseline gate
  and offline tests, and the re-review returned ACCEPT WITH MINOR NOTES with
  the material finding resolved. The final CI-evidence/documentation delta
  read-only review returned ACCEPT WITH MINOR NOTES; minor wording notes were
  addressed. The review is read-only; runtime evidence remains recorded, not
  independently reproduced by the reviewer.
- [x] Native Linux x86-64 verification passed in GitHub Actions run
  `51142826446` on temporary pre-acceptance commit `a747405`.
- [x] R5 release accepted locally by the user on 2026-12-22; separate final
  local evidence/documentation commit `7132c9b` created and pushed to private
  `origin/main`. At R5 acceptance R6 and R7 had not started (R6A/R6B and R7
  were later accepted locally; see their sections below). The user's
  `opencode.jsonc` change was excluded from that commit; it was later narrowed
  at the user's direction and recorded as a separate configuration commit
  (ADR-0007 addendum 2026-12-22).

## R5 post-acceptance security remediation (2026-12-22)

- [x] Observed GitHub Actions run `51150746026` on final R5 commit
  `7132c9b`: `Quality gate (offline)` success, `Native Linux x86-64 PDF sandbox
  verification` success, `Security audit (OSV, network)` failure at step
  `Audit locked Python dependencies`.
- [x] Cause recorded from the failed job log: OSV advisory
  `GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312` (pypdf excessive memory use through
  crafted CMap entries; published `2026-12-22T18:45:44Z`; fixed in `pypdf
  7.2.0`) affects dev-only `pypdf 6.21.4`. Runtime parser `pypdfium2 5.16.0` is
  unchanged and unaffected.
- [x] Updated dev dependency constraint to `pypdf>=7.2,<8` and regenerated
  `uv.lock` offline; only `pypdf` changed from `6.21.4` to `7.3.1` (BSD-3-Clause,
  already allowlisted). Observed locally: `uv lock --check` passed;
  `uv sync --locked --offline` installed `pypdf 7.3.1`; ruff check/format,
  mypy, package-content verifier (177 files, 21 PDFs), secret scan (0
  findings), license check (63 dependencies), `actionlint` and
  `git diff --check` passed; offline pytest **367 passed, 2 deselected in
  41.96s**.
- [x] Separate commit `49650a8` (`fix: patch dev pypdf for OSV advisory`) was
  created and pushed to private `origin/main`; GitHub Actions run
  `51154102184` on `49650a86a2b0df30be502bee5839209d45e05e13` completed with
  overall conclusion `success`. `Quality gate (offline)`, `Security audit (OSV,
  network)`, and `Native Linux x86-64 PDF sandbox verification` all completed
  `success`. Native verifier JSON reported `status: passed`,
  `sandbox_test.passed: 1`, `skipped: 0` on Linux `x86_64` with Docker `29.4.2`,
  ready sandbox preflight, image architecture `amd64`, and image lock SHA-256
  `fe2b0e7c10f6703bf87c1c510299ebb4b3f89e1775e13f4185ed8e0c6dee29ad` matching
  `uv.lock`.

## R6A — FastAPI service boundary (2026-12-25, accepted locally; local application commit `04f0a07` created; not pushed)

Scope split agreed with the user on 2026-12-25: R6A delivers only the FastAPI
service boundary over the existing service facade and workflow service. R6B
(Next.js/TypeScript/Tailwind UI, CSP, browser approval screens) follows only
after R6A acceptance. Design: [`docs/superpowers/specs/2026-12-25-r6a-api-service-boundary-design.md`](superpowers/specs/2026-12-25-r6a-api-service-boundary-design.md).
Implementation plan: [`docs/superpowers/plans/2026-12-25-r6a-api-service-boundary.md`](superpowers/plans/2026-12-25-r6a-api-service-boundary.md).
ADR: [`docs/adr/0015-fastapi-local-service-boundary.md`](adr/0015-fastapi-local-service-boundary.md).

- [x] FastAPI app factory in `src/lexground/api/` wraps one shared
  `LexGroundService` and one `WorkflowService` (single-process embedded Qdrant
  ownership preserved); no duplicated domain logic.
- [x] `/api/v1` endpoints provide full CLI parity: health/sandbox readiness,
  multipart PDF upload, document list/get, index/index-status, retrieve,
  analyze, workflow create/status/review/finalize.
- [x] Upload path uses bounded streaming, `max_pdf_bytes` enforcement, no
  client-controlled filesystem path, sanitized metadata filename only;
  service gains `ingest_bytes` and `list_documents` covered by tests.
- [x] Security controls: loopback bind only; Host allowlist; strict CORS
  allowlist (loopback origins); Origin/CSRF header enforcement on state-changing
  requests; no credentials/cookies; interactive docs disabled; no request or
  response body logging.
- [x] Content-free JSON error envelope matches CLI `{"error":{"code","message"}}`
  with deterministic status mapping for domain errors, validation errors and
  unexpected failures (no tracebacks, paths or document content).
- [x] `POST /api/v1/workflows` returns `202` with a queued `RunView`; analysis
  runs in a managed background task; `GET` polling reaches
  `needs_review`/terminal states; review/finalize remain synchronous and
  hash-bound; concurrent run returns `409 workflow_busy`; idempotent retry with
  the same `run_id` resumes/reports persisted state; shutdown leaves persisted
  state recoverable.
- [x] Runtime dependencies (`fastapi`, `uvicorn`, `python-multipart`) locked and
  license-checked; CLI `serve` rejects non-loopback hosts and defaults to
  `127.0.0.1`; OpenAPI schema covered.
- [x] Offline tests cover endpoint parity, upload failures, all error mappings,
  Host/Origin/CSRF/CORS rejection, background workflow lifecycle and recovery,
  and no-secret/no-traceback responses; existing 367 offline tests still pass.
- [x] Full local quality gate passes: `uv lock --check`, ruff check/format, mypy
  strict, offline pytest, secret scan, license check, package-content verifier,
  clean-install verification; ADR-0015, THREAT_MODEL, ARCHITECTURE, README,
  PROJECT_STATE and IMPLEMENTATION_PLAN updated truthfully.
- [x] Independent read-only `reviewer` review completed before R6A acceptance:
  verdict **ACCEPT WITH MINOR NOTES** (no blockers or material findings).
  Minor notes addressed: same-process concurrent Qdrant `409 index_locked`
  limitation and shutdown worker-thread tail documented (ADR-0015,
  THREAT_MODEL §11); escaped background-task exceptions now log only run ID and
  exception type with a content-free test; `create_app(workflow_service=...)`
  now shares that workflow's analysis service with a test. The stale
  `.opencode/agents/reviewer.md` prompt remains a separate protected
  configuration update requiring explicit approval.
- [x] User accepted R6A locally on 2026-12-25 and authorized the separate
  local application commit; commit `04f0a07` created on top of configuration
  commit `a3d2e12`; no push without explicit approval.

### R6A observed local verification evidence (2026-12-25)

Recorded before acceptance and commit; R6A has not been pushed and GitHub
Actions CI has not been executed for this working tree. The user accepted R6A
locally on 2026-12-25 after independent read-only review returned ACCEPT WITH
MINOR NOTES (notes addressed), and the separate local application commit was
created as a commit on top of `a3d2e12`.

- `uv lock --check` — passed (`Resolved 73 packages in 5ms`).
- `uv run --offline ruff check .` — `All checks passed!`
- `uv run --offline ruff format --check .` — `145 files already formatted`.
- `uv run --offline mypy` — `Success: no issues found in 117 source files`.
- `uv run --offline pytest -q -m "not llm and not e2e and not slow"` — **446
  passed, 2 deselected in 50.48s** (all 367 prior offline tests remain green;
  79 additional tests cover R6A API, workflow split, service extensions and
  configuration).
- `uv run --offline python tools/scan_secrets.py` — `secret scan passed: 0
  findings`.
- `uv run --offline python tools/check_licenses.py` — `license check passed: 70
  dependencies, all allowlisted` (includes `fastapi 0.168.4` MIT, `starlette
  1.11.2` BSD-3-Clause, `uvicorn 0.58.0` BSD-3-Clause, `python-multipart
  0.0.37` Apache-2.0).
- `uv run --offline python -m tools.verify_package_contents` — `package
  verification passed: 194 files, 21 synthetic PDFs`.
- `uv run --offline python -m tools.verify_clean_install --offline-sync
  --verbose` — `status: passed`; clean sync, config check, synthetic ingestion,
  local Docker PDF sandbox preflight (`sandbox_ready: true`, image `arm64`) and
  offline tests passed (`446 passed, 2 deselected in 55.26s`); demo `not_run`
  (`no_model`) because no model was requested.
- `actionlint .github/workflows/ci.yml` and `git diff --check` — passed (exit
  0).
- Independent read-only `reviewer` review (2026-12-25) returned **ACCEPT WITH
  MINOR NOTES** (no blockers or material findings). Minor notes addressed:
  concurrent same-process Qdrant `409 index_locked` and shutdown thread-tail
  limits documented; unexpected background-task exceptions log only run ID and
  exception type with a test asserting no message/body leakage;
  `create_app(workflow_service=...)` now preserves the injected workflow's
  analysis service with a test. Remaining notes are documented limits or
  separate configuration work: sync workflow lock/SQLite work on the event
  loop (short local operations), real uvicorn socket startup not exercised by
  offline tests, server-side tracebacks possible on unexpected 500s while
  response bodies stay content-free, plan checkboxes reconciled, and the stale
  protected `.opencode/agents/reviewer.md` prompt left for an explicitly
  approved configuration change.
- Known pre-existing local configuration issue (separate from R6A):
  `tools/verify_opencode.py` still reports 6 ineffective rules against the
  committed `opencode.jsonc` change `a3d2e12`; this needs a separate approved
  configuration or verifier decision.

## R6B — Local workflow UI (2026-12-25, accepted locally 2026-12-26; dependency/build/smoke evidence observed; final review ACCEPT WITH MINOR NOTES, minor notes addressed; local application commit `9690144` created; not pushed)

Scope agreed with the user on 2026-12-25: full local workflow UI over the
accepted R6A `/api/v1` contract (upload/list documents, provenance, index,
retrieve, direct analyze, workflow create/poll/review/finalize) with CSP and
plain-text rendering. Design:
[`docs/superpowers/specs/2026-12-25-r6b-local-workflow-ui-design.md`](superpowers/specs/2026-12-25-r6b-local-workflow-ui-design.md).
Implementation plan:
[`docs/superpowers/plans/2026-12-25-r6b-local-workflow-ui.md`](superpowers/plans/2026-12-25-r6b-local-workflow-ui.md).

Implementation began in a no-DNS environment where dependency installation was
deferred. Later on 2026-12-25 the locked web dependencies were installed from
the local pnpm store, `pnpm-lock.yaml` was generated, and typecheck, component
tests, production build, HTTP/security smoke checks and a local browser smoke
run were observed. The final independent read-only review on 2026-12-26
returned **ACCEPT WITH MINOR NOTES** (no blockers/material defects); all minor
notes were addressed. The user accepted R6B locally on 2026-12-26 and the
separate local application commit `9690144` was created on top of `04f0a07`
(not pushed). Docker PDF sandbox success, GitHub Actions CI, push, deployment
and publication have not been observed and are not claimed.

- [x] `web/` Next.js App Router app (TypeScript strict, Tailwind CSS, pnpm)
  serves only the UI on loopback (`127.0.0.1:3000`) and calls the R6A API
  directly at a loopback-validated base URL; no API changes and no Next-to-API
  proxy. *(Source, `pnpm-lock.yaml`, `pnpm-workspace.yaml`, typecheck, build and
  loopback HTTP smoke observed; `pnpm start` bound 127.0.0.1:3000 and responses
  carried `Cache-Control: no-store`, CSP and security headers. Browser smoke
  exercised API calls directly against loopback port 8001 because port 8000 was
  occupied by an unrelated local process; the final production build was
  rebuilt with the default `http://127.0.0.1:8000` base URL and HTTP-smoke
  checked.)*
- [x] Full workflow screens: health/sandbox, upload/list documents, page
  provenance, index build/status, retrieval, direct analysis, workflow create,
  polling, analysis display, review approve/reject and finalize; explicit R4
  gating with no auto-approval or auto-finalization. *(8 component tests across
  3 files and a local Chromium smoke run observed; browser smoke covered
  upload/list, provenance, lexical and semantic retrieval, index build, direct
  analysis, workflow create/poll to `needs_review`, explicit reviewer approval
  and explicit finalization.)*
- [x] Untrusted document/model/question/error text rendered only as plain text
  (no `dangerouslySetInnerHTML`, Markdown renderer, `innerHTML`, document links
  or images); content-free API/network error display. *(Source scans,
  unit/component tests and browser smoke observed.)*
- [x] CSP middleware with per-request nonce, no `unsafe-inline`, no production
  `unsafe-eval`, loopback-only `connect-src`, and static security headers;
  API client uses `credentials: "omit"`, `redirect: "error"` and
  `X-LexGround-CSRF: 1` on POSTs; no remote fonts/scripts/images/telemetry.
  *(Production build/HTTP smoke observed unique nonces per request, all rendered
  script tags nonced with 0 nonceless, strict production CSP with
  `connect-src 'self' http://127.0.0.1:8000`, no `x-powered-by`; invalid base
  URL returned a content-free `text/plain` HTTP 500 with
  `default-src 'none'`. Browser smoke recorded 0 scripts without nonce, no CSP
  violations and requests only to loopback origins.)*
- [x] Recent workflow runs stored only as bounded localStorage hints (IDs,
  question, timestamp, status; no document text) with manual run-ID lookup;
  authoritative state always fetched from the API. *(Unit/source tests and
  browser smoke observed; after finalization `localStorage` contained only the
  `lexground.recent-runs.v1` entry with run ID, document ID, question,
  timestamp and last status.)*
- [x] Immediate offline verification observed: Node built-in unit tests for
  security/API/polling/storage/formatting logic; Python source security tests;
  existing Python offline quality gate green. (See evidence below.)
- [x] Dependency verification observed on 2026-12-25: `pnpm install
  --frozen-lockfile --offline` with tracked-candidate `web/pnpm-lock.yaml`
  (lockfile v9, `next 15.5.31`, `react`/`react-dom 19.3.1`, overridden
  `postcss 8.5.35`, optional `sharp` ignored; pnpm 11 `allowBuilds: esbuild:
  true`), `pnpm typecheck`, `pnpm test` (41 Node unit + 8 Vitest/Testing
  Library component tests), `pnpm build`, and local loopback FastAPI + Next
  smoke run. JS license inventory recorded below (at R6B implementation time
  no JS license policy, NOTICE or project license was declared; R7 now declares
  them through MIT `LICENSE`, ADR-0017, `docs/THIRD_PARTY_NOTICES.md` and the
  checked-in `evals/reports/security/r7_js_licenses.json` report).
  `pnpm audit --prod` on the final lockfile was
  **observed by the user in an online terminal as 0 vulnerabilities** (agent
  shell has no DNS; the earlier pre-override audit had reported 4 advisories
  via `next -> postcss 8.4.31`). Docker PDF sandbox behaviour was **not**
  observed because Docker is unavailable locally; the browser runtime smoke
  used an opt-in `LEXGROUND_PDF_SANDBOX_MODE=process-only` API instance with
  trusted synthetic data only, and the default remains `required`.
- [x] Independent read-only `reviewer` final review completed on 2026-12-26:
  **ACCEPT WITH MINOR NOTES** (no blockers or material defects), after the
  initial review on 2026-12-25 returned **CHANGES REQUIRED** (no blocker;
  material finding: the CSP nonce from middleware was not consumed by
  statically rendered App Router output; remediation made the root layout async,
  read `headers()`, marked root layout/pages `dynamic = "force-dynamic"`,
  returned a content-free `text/plain` 500 configuration error for invalid base
  URL, aligned docs, added `@testing-library/dom`, and added a source test; a
  targeted re-review returned **ACCEPT** for the remediation delta). The
  final review's minor notes were addressed: stale R6A README heading corrected
  to accepted locally; home-workspace document links now validate `isDocumentId`
  with plain-text fallbacks and a new component test (8 component tests total);
  `NEXT_PUBLIC_LEXGROUND_API_BASE_URL` build-time inlining/rebuild requirement
  and fail-closed mismatch behavior documented in `web/README.md`, `README.md`,
  `.env.example` and `web/.env.example`. The reviewer was read-only and could
  not execute shell/tests, so execution evidence remains author/user-observed.
- [x] User accepted R6B locally on 2026-12-26 after final review ACCEPT WITH
  MINOR NOTES (minor notes addressed) and authorized a separate local
  application commit; commit `9690144` created on top of `04f0a07`; no push
  without explicit approval. Protected CI workflow edits require separate
  explicit approval. *(Docker sandbox runtime success and GitHub Actions CI
  remain unobserved; the read-only reviewer did not execute tests/builds.)*

### R6B observed local verification evidence (2026-12-25; final review and gate reruns 2026-12-26)

All checks below were executed in the working tree on macOS arm64 (Node
v26.13.1, pnpm 11.28.9, CPython 3.13.14). No R6B commit, push, GitHub Actions
CI run, tag or deployment had been executed at the time of these checks; the
separate local R6B commit `9690144` was created after acceptance on 2026-12-26.
Items not run are listed at the end and must not be recorded as passing.

**Web dependency, build and test gates**

- `pnpm install --frozen-lockfile --offline` — passed (`Already up to date`);
  `web/pnpm-lock.yaml` (`lockfileVersion: '9.0'`) resolves `next 15.5.31`,
  `react`/`react-dom 19.3.1`, `postcss 8.5.35` (override applies under
  `next`; no `8.4.31` remains), and ignores optional `sharp`/libvips.
  `web/pnpm-workspace.yaml` allows the `esbuild` install script and pins the
  reviewed `postcss: 8.5.35` override; pnpm 11 reported the lockfile passes
  supply-chain policies. `web/next.config.ts` sets `outputFileTracingRoot` to
  the web directory so the build has no multiple-lockfile warning.
- `pnpm typecheck` — passed (`tsc --noEmit`, no errors).
- `pnpm test` — passed: **41 Node unit tests** (`node --test
  tests/unit/*.test.ts`) and **8 Vitest/Testing Library component tests** across
  3 files (`tests/components/*.test.tsx`, with the jsdom setup using an explicit
  in-memory `Storage` and loopback URL). Covers security/API client/CSRF/errors,
  polling/abort/stop states, recent-run bounds/tolerance, review/finalize
  gating, hostile plain-text rendering, upload/list, malformed document-ID link
  fallback and error display.
- `NEXT_TELEMETRY_DISABLED=1 pnpm build` — passed with the default API base URL.
  Routes `/`, `/documents/[docId]`, `/workflows/[runId]` and `/_not-found` are
  dynamic (`ƒ`); middleware bundle 35 kB; no multiple-lockfile warning.
- HTTP loopback smoke (production build, `pnpm start` on `127.0.0.1:3000`):
  `/`, `/documents/<valid id>` and `/workflows/<valid id>` returned HTTP 200;
  each request had a unique CSP nonce; all 14–15 rendered script tags
  carried the matching nonce with 0 nonceless; production CSP was
  `default-src 'self'; script-src 'self' 'nonce-…' 'strict-dynamic'; style-src
  'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'
  http://127.0.0.1:8000; object-src 'none'; base-uri 'self'; form-action
  'self'; frame-ancestors 'none'` (no `unsafe-inline`/`unsafe-eval`);
  `nosniff`, `no-referrer`, `DENY` and permissions headers were present; no
  `x-powered-by`; `Cache-Control` included `no-store`.
- Invalid-config HTTP smoke (production server on `127.0.0.1:3001` with
  `NEXT_PUBLIC_LEXGROUND_API_BASE_URL=http://example.com`): HTTP 500,
  `text/plain; charset=utf-8`, `Cache-Control: no-store`, CSP
  `default-src 'none'; frame-ancestors 'none'`, static security headers, and a
  content-free configuration-error body; API health request to the UI port
  returned 404 (no proxy).
- Browser smoke in local Chromium (temporary production build with
  `NEXT_PUBLIC_LEXGROUND_API_BASE_URL=http://127.0.0.1:8001`; FastAPI
  `lexground serve` on `127.0.0.1:8001` with a temporary data directory,
  trusted synthetic `evals/datasets/corpus_v1/pdfs/nda_01.pdf` only,
  `LEXGROUND_ENVIRONMENT=development`,
  `LEXGROUND_PDF_SANDBOX_MODE=process-only`, embedding
  `nomic-embed-text:latest` with `search_document: `/`search_query: ` prefixes,
  generation `gpt-oss:20b`): health showed online/version `0.1.0`; default
  Docker sandbox returned 503 `pdf_sandbox_unavailable` (Docker engine
  unavailable) and is not claimed as passing; upload succeeded (6 pages,
  6.2 KB); metadata/provenance loaded; lexical retrieval returned 2 hits (top
  page 3, score 2.7426); index build reached `ready` (11 chunks/points,
  `nomic-embed-text:latest`, 768 dimensions); semantic retrieval returned 5
  hits (top page 5, score 0.8100); direct analysis answered with 1 verified
  citation (`normalized_match`, review required); workflow creation returned
  202 and navigated to `run_1393697b3b2f4194b587e90fadd9901e`; polling reached
  `needs_review`; explicit approval as `Synthetic Reviewer` moved to `approved`;
  explicit finalize moved to `finalized` at `2026-12-25 19:55:36 UTC`;
  `localStorage` held only `lexground.recent-runs.v1` with bounded hints; the
  page had 0 scripts without nonce; network requests targeted only
  `127.0.0.1:3000` and `127.0.0.1:8001`; no CSP violations or remote requests
  were observed; console errors were limited to favicon 404 and the earlier
  sandbox 503. The final default build was rebuilt afterwards and HTTP-smoke
  checked with `connect-src 'self' http://127.0.0.1:8000`.

**JS dependency licenses and audit**

- `pnpm licenses list --json` / `--prod` / `--dev` — **140 unique
  name@version packages** total (counts corrected in R7 against the fresh
  inventory, which confirms the same 140 packages: MIT 120, Apache-2.0 6, ISC
  4, BSD-2-Clause 2, BSD-3-Clause 2, MPL-2.0 2 dev-only `lightningcss` and
  `lightningcss-darwin-arm64`, 0BSD 1, BlueOak-1.0.0 1 dev-only `graceful-fs`,
  CC-BY-4.0 1 `caniuse-lite` data, MIT-0 1 dev-only
  `@csstools/color-helpers`). Production set after ignoring optional `sharp`:
  15 unique packages (MIT 10, 0BSD 1, Apache-2.0 1, BSD-3-Clause 1, ISC 1,
  CC-BY-4.0 1); no LGPL/MPL/GPL packages remain in production. At R6B
  acceptance no JS license policy, NOTICE or project license was declared yet;
  R7 resolved those items through MIT `LICENSE`, ADR-0017, the fail-closed
  `tools/check_js_licenses.py` policy, `docs/THIRD_PARTY_NOTICES.md` and the
  checked-in `evals/reports/security/r7_js_licenses.json` report. Optional
  `sharp`/libvips (LGPL-3.0-or-later) was removed from the resolved graph via
  `ignoredOptionalDependencies`.
- `pnpm audit --prod` — **user-observed in an online terminal on the final
  lockfile: 0 vulnerabilities**. The agent shell has no DNS and could not rerun
  the registry audit itself; the pre-override run had reported 4 advisories
  (2 high, 2 moderate, all via `next -> postcss 8.4.31`), addressed by the
  `postcss 8.5.35` override.

**Python and repository gates (final rerun after R6B fixes)**

- `node --test web/tests/unit/*.test.ts` — **41 passed, 0 failed** (also run
  through `pnpm test:unit`).
- `uv run --offline pytest -q tests/test_web_security.py` — **10 passed**
  (source scans for forbidden HTML/network patterns, CSP/security headers,
  middleware configuration error, dynamic nonce consumption, CSRF/credentials/
  redirect controls, localStorage confinement, loopback/telemetry scripts,
  dependency exclusions, lockfile/workspace policy and required screens);
  `tests/test_web_security.py` plus `tests/test_package_contents.py` — **17
  passed**.
- `uv lock --check` — passed.
- `uv run --offline ruff check .` — `All checks passed!`.
- `uv run --offline ruff format --check .` — **150 files already formatted**.
- `uv run --offline mypy` — `Success: no issues found in 118 source files`.
- `uv run --offline pytest -q -m "not llm and not e2e and not slow"` — **457
  passed, 2 deselected in 47.81s**.
- `uv run --offline python tools/scan_secrets.py` — `secret scan passed: 0
  findings`.
- `uv run --offline python tools/check_licenses.py` — `license check passed:
  70 dependencies, all allowlisted` (Python dependencies only; JS license
  inventory is above).
- `uv run --offline python -m tools.verify_package_contents` — `package
  verification passed: 243 files, 21 synthetic PDFs`; intended `web/` source,
  lockfile and workspace files admitted, web local env files/build artifacts
  rejected; synthetic datasets byte-identical.
- `git diff --check` — passed (exit 0).
- `uv run --offline python -m tools.verify_clean_install --offline-sync
  --skip-docker --verbose` — `status: passed`; 243 intended files copied,
  config check and synthetic ingestion passed, offline tests **457 passed, 2
  deselected in 51.82s**, demo `not_run` (`no_model`), Docker sandbox phase
  skipped. A
  full clean-install attempt without `--skip-docker` had stopped at the local
  Docker sandbox phase (`pdf_sandbox_unavailable` — Docker engine unavailable
  in this environment), not at a code failure; Python clean-install does not
  install web dependencies and web dependency checks are the separate pnpm
  evidence above.
- **Final review:** final full-delta independent read-only `reviewer` review on
  2026-12-26 returned **ACCEPT WITH MINOR NOTES** (no blockers/material
  defects; prior failed provider-limit attempt retried successfully); all minor
  notes were addressed and gates rerun. Post-note rerun observed: `pnpm install
  --frozen-lockfile --offline`, `pnpm typecheck`, `pnpm test` (41 Node unit + 8
  component tests), `pnpm build`; `tests/test_web_security.py` +
  `tests/test_package_contents.py` 17 passed; full offline pytest 457 passed/2
  deselected in 47.81s; ruff/format/mypy/secret/license/package verifier (243
  files, 21 PDFs) and `git diff --check` passed; clean-install `--skip-docker`
  457 passed/2 deselected in 51.82s (Docker phase skipped). The read-only
  reviewer could not execute tests/builds itself.
- **Not run / open / limits at R6B acceptance:** GitHub Actions CI
  for R6B (protected workflow unchanged; requires separate approval); Docker
  PDF sandbox runtime success (Docker unavailable locally; browser smoke used
  explicit trusted-synthetic `process-only` mode); `pnpm audit --prod` by the
  agent (user-observed 0 vulnerabilities on final lockfile, agent shell lacks
  DNS); R7 portfolio release (later implemented and accepted locally — see R7
  below); tag, push, publication or deployment; JS license policy/project
  license/NOTICE decision (later resolved by R7's MIT `LICENSE`, ADR-0017
  policy and `docs/THIRD_PARTY_NOTICES.md`); stale protected
  `.opencode/agents/reviewer.md` and `tools/verify_opencode.py` 6-rule
  configuration issue. No push, tag or publication is authorized.

## R7 — Portfolio release (implemented 2026-12-26; accepted locally 2026-12-26; final independent review returned ACCEPT WITH MINOR NOTES and notes addressed; local R7 commit and annotated local `v0.1.0` tag created; not pushed)

Scope approved by the user on 2026-12-26: close the final roadmap release on
top of locally accepted R6B commit `9690144` with the MIT project licence, a
fail-closed JavaScript dependency licence policy/NOTICE/inventory, a checked-in
reproducible live synthetic demo report, documentation polish and refreshed
`v0.1.0` release notes. Design:
[`docs/superpowers/specs/2026-12-26-r7-portfolio-release-design.md`](superpowers/specs/2026-12-26-r7-portfolio-release-design.md).
Implementation plan:
[`docs/superpowers/plans/2026-12-26-r7-portfolio-release.md`](superpowers/plans/2026-12-26-r7-portfolio-release.md).
ADR: [`docs/adr/0017-r7-portfolio-release.md`](adr/0017-r7-portfolio-release.md).

R7 was implemented on top of accepted R6B commit `9690144` and accepted locally
by the user on 2026-12-26 after final independent read-only review returned
ACCEPT WITH MINOR NOTES (no blockers or material defects) and all minor notes
were addressed. The separate local R7 application commit and annotated local
`v0.1.0` tag were created locally; nothing is pushed, published or deployed. R7
changes no runtime code, API/UI, dependency version, lockfile, CI workflow or
protected configuration.

- [x] Add MIT project `LICENSE` (`Copyright (c) 2026 LexGround contributors`)
  for original LexGround source code and documentation and PEP 639 metadata in
  `pyproject.toml` (`license = "MIT"`, `license-files = ["LICENSE"]`);
  `uv lock --check` passed. Declaring a licence is not publication
  authorization; `hatchling` remains intentionally unpinned as a documented
  public-release gate.
- [x] Add fail-closed JavaScript dependency licence policy/checker
  `tools/check_js_licenses.py` (ADR-0017) over live `pnpm licenses list --json`
  and `--prod`: production allows MIT, ISC, BSD-2-Clause, BSD-3-Clause,
  Apache-2.0 and 0BSD plus CC-BY-4.0 only for `caniuse-lite`; development-only
  additionally allows MIT-0, BlueOak-1.0.0 and MPL-2.0 only for
  `lightningcss`/`lightningcss-*`; GPL/AGPL/LGPL/SSPL/EUPL/BUSL, production use
  of dev-only licences, CC-BY-4.0 elsewhere, MPL-2.0 outside `lightningcss*`,
  unknown identifiers, `WITH` qualifiers, malformed/empty expressions and
  compound expressions containing any disallowed/unknown term fail closed;
  optional `sharp` remains excluded. Live check and `--verify-report` passed:
  **140 unique packages** (15 production, 125 development-only; MIT 120,
  Apache-2.0 6, ISC 4, BSD-2-Clause 2, BSD-3-Clause 2, MPL-2.0 2, 0BSD 1,
  BlueOak-1.0.0 1, CC-BY-4.0 1, MIT-0 1). Checked-in inventory
  `evals/reports/security/r7_js_licenses.json` SHA-256
  `34f59d43b5687a63410141f9af5e98e1f5dc8e060bec7d6d83e355d88a885c0c`.
- [x] Add `docs/THIRD_PARTY_NOTICES.md` covering the MIT scope, all 15
  production JS packages with versions/licences, `caniuse-lite` CC-BY-4.0
  attribution, the reviewed dev-only exception packages
  (`@csstools/color-helpers` MIT-0, `graceful-fs` BlueOak-1.0.0,
  `lightningcss`/`lightningcss-darwin-arm64` MPL-2.0) and Python dependency
  licensing notes; offline tests pin notice coverage and reject drift.
- [x] Add `tools/report_demo.py` reusing `tools/demo.py` with a recording runner
  in a temporary data directory and explicit local model, and check in the
  reproducible live synthetic demo report `evals/reports/demo/r7_demo.json`
  (SHA-256
  `b088414540a981545eb40cebdefb9b48385b6caac9d5b2e3ae4fe4480fcfc6d8`). Generated
  with local `gpt-oss:20b` on `nda_01.pdf` under explicit `process-only`
  sandbox mode: run `run_048e41cd43de4255a76a2600928f4174`, draft
  `2ccbad9759b3bcef3e6527f931424a504265809e6cff710b8af8bbe46eb8628f`, statuses
  `needs_review` → `approved` → `finalized`, pre-approval finalize
  `exit_code: 1` / `approval_required` (`Only an approved draft can be
  finalized.`), explicit `Local demo reviewer` approval, 1 answered claim, 0
  rejected claims, 1 deterministically verified citation (page 5,
  `normalized_match`, `verified: true`, `review_required: true`), model digest
  `f38aa0c53da5f8c49d08c43a99df24ff53167fe68e24664a7777288e7656fdfe`, Ollama
  `0.40.25`, prompt `r3-analysis-v1`, options `{temperature: 0.0, seed: 0,
  max_predict: 512, num_ctx: 8192, stream: false, think: false}`, dirty R7 tree
  over `9690144`, and `docker_sandbox_runtime_observed: false`. It is one
  non-deterministic synthetic demonstration, not a benchmark or legal advice.
  Offline tests pin the report SHA-256, current input/lock hashes, the current
  `source_fingerprint()`, invariants, tamper rejection and a hermetic
  fake-runner build. The report was regenerated after hardening sandbox
  validation in `tools/report_demo.py` (final-review minor note 2).
- [x] Allow top-level `LICENSE` and report kind `demo` in
  `tools/verify_package_contents.py`; tests assert the new R7 paths are allowed
  and disallowed artifacts remain rejected. Package verification passed: **254
  files, 21 synthetic PDFs**, all three datasets byte-identical.
- [x] Update README, PRD, ARCHITECTURE, THREAT_MODEL, EVALUATION, PROJECT_STATE,
  IMPLEMENTATION_PLAN, AGENTS.md, RELEASE_NOTES, `web/README.md`, ADR-0017 and
  the R7 plan/spec with R7 artefacts and truthful unexecuted/unobserved items.
- [x] Final independent read-only `reviewer` review completed: **ACCEPT WITH
  MINOR NOTES** (no blockers or material defects; reviewer could not execute
  shell/tests/builds). Minor notes addressed: added source-fingerprint
  currentness assertion, hardened sandbox mode/runtime/limitation validation
  symmetry and regenerated the live demo report, corrected third-party notice
  precision (`WITH`/compound fail-closed wording and exact `meteorjson 3.13.0`
  expression).
- [x] User accepted R7 locally on 2026-12-26; separate local R7 application
  commit created (not pushed).
- [x] Annotated local `v0.1.0` tag created after separate explicit approval;
  push, publication and deployment are not authorized and not performed.

### R7 observed local verification evidence (2026-12-26)

All checks below were executed in the working tree on macOS arm64 (CPython
3.13.14, uv 0.14.0, Node v26.13.1, pnpm 11.28.9, Ollama 0.40.25, local
`gpt-oss:20b` digest `f38aa0c5...6fdfe`; Docker daemon/socket unavailable).
The local R7 commit and annotated local `v0.1.0` tag were created after these
verification runs; no push, publication, deployment or GitHub Actions run for
R6A/R6B/R7 occurred. Items not run are listed below and must not be recorded as
passing.

**Python and repository gates**

- `uv lock --check` — passed (`Resolved 73 packages in 2ms`).
- `uv run --offline ruff check .` — `All checks passed!`;
  `uv run --offline ruff format --check .` — **158 files already formatted**.
- `uv run --offline mypy` — `Success: no issues found in 122 source files`.
- `uv run --offline pytest -q -m "not llm and not e2e and not slow"` — **477
  passed, 2 deselected in 44.01s** (post-remediation rerun).
- `uv run --offline python tools/scan_secrets.py` — `secret scan passed: 0
  findings`.
- `uv run --offline python tools/check_licenses.py` — `license check passed:
  70 dependencies, all allowlisted` (Python dependencies only; JS policy is
  separate).
- `uv run --offline python -m tools.verify_package_contents` — passed: **254
  files, 21 synthetic PDFs**; `analysis_v1` (5 files/4 PDFs), `corpus_v1` (13
  files/12 PDFs) and `golden` (6 files/5 PDFs) all byte-identical.
- `uv run --offline python tools/check_js_licenses.py --verify-report` — `js
  license report verified: 140 packages (15 production, 125 development-only)`;
  live `uv run --offline python tools/check_js_licenses.py` — `js license check
  passed: 140 packages (15 production, 125 development-only), all allowed`.
- `git diff --check` — passed (exit 0).
- `gitleaks` candidate-snapshot scan (tracked/untracked non-ignored files via
  `git ls-files -co --exclude-standard` copied to a temporary snapshot and
  scanned with `gitleaks dir . --config <repo>/.gitleaks.toml --no-banner
  --redact=100`) — `no leaks found`. `.gitleaks.toml` adds only the exact
  `tools/scan_secrets.py` source-manifest line allowlist for
  `evals/reports/demo/r7_demo.json` (alongside the existing R3 report entries).

**Web gates (unchanged R6B graph)**

- `pnpm install --frozen-lockfile --offline` — passed (`Already up to date`,
  45ms, pnpm 11.28.9); no lockfile changes.
- `pnpm typecheck` — passed (`tsc --noEmit`, no errors).
- `pnpm test` — passed: **41 Node unit tests** and **8 Vitest/Testing Library
  component tests** across 3 files.
- `NEXT_TELEMETRY_DISABLED=1 pnpm build` — passed (Next.js 15.5.31; dynamic
  routes `/`, `/documents/[docId]`, `/workflows/[runId]`, `/_not-found`;
  middleware 35 kB).

**Clean-install and launcher/demo smoke**

- `uv run --offline python -m tools.verify_clean_install --offline-sync
  --skip-docker --model gpt-oss:20b --verbose` — `status: passed`; 254 intended
  files/21 PDFs copied; offline locked sync passed (71 packages installed);
  config check passed; sandbox phase `skipped` (`--skip-docker` makes the copy
  use explicit `process-only` for trusted synthetic demo); synthetic
  `nda_01.pdf` ingest passed (`doc_1aa4349aeb4394fa6761f43fce091888ef0c50cbbf94fcc492c267e633041b06`,
  6 pages); demo passed
  (`run_e43735204dce44b88f0d136797bec4d9`, draft
  `3968122ddd19a584c52b318f779d448745749fa63c07371a65d23c5f96431642`, finalized,
  pre-approval finalize blocked); offline tests **477 passed, 2 deselected in
  47.56s** (post-remediation rerun).
- Explicit launcher/demo smoke `LEXGROUND_PDF_SANDBOX_MODE=process-only
  ./lexground demo --model gpt-oss:20b` — 5/5 steps printed; finalized;
  `run_fe6d7224c36f4dd9b0bdba115b08135b`, draft
  `d0fd4135d3950a5ac0a0df3854c936003276a3e0352481d97fafd195d3a241df`,
  `pre_approval_finalize_blocked: true`, `doc_1aa434...`, trusted synthetic
  input only. The release default remains `LEXGROUND_PDF_SANDBOX_MODE=required`.
- Note: an earlier clean-install rerun exposed a test-only assumption in
  `tests/test_report_demo.py` (the hermetic report-build test invoked Git
  metadata in a fresh copy without `.git`). The test injects deterministic Git
  state and adds `test_git_state_fails_closed_without_git_metadata`. After the
  final-review minor notes, `tools/report_demo.py` sandbox validation was
  hardened and the live report was regenerated; the full suite now asserts the
  checked-in report's stored `source_fingerprint` equals
  `tools.eval_analysis.source_fingerprint()` for the current tree (passed).

**Not run / open / limits at R7 acceptance checkpoint**

- Push, publication or deployment (not authorized; none performed). (Final
  independent read-only review returned ACCEPT WITH MINOR NOTES and notes were
  addressed; the reviewer was read-only and could not execute tests/builds.)
- Default Docker PDF sandbox runtime success (Docker unavailable locally; only
  explicit trusted-synthetic `process-only`/`--skip-docker` mode was observed);
  GitHub Actions CI for R6A/R6B/R7 (protected workflow unchanged); agent-run
  `pnpm audit --prod`/OSV registry checks (agent shell has no DNS; the final
  unchanged lockfile is **user-observed as 0 vulnerabilities**).
- `hatchling` remains unpinned (documented public-release gate); stale protected
  `.opencode/agents/reviewer.md` prompt and `tools/verify_opencode.py` 6-rule
  failure remain separate configuration decisions; OpenCode background service
  restart for the narrowed `opencode.jsonc` rules remains separate.

## v0.1.1 local candidate

**Criteria from the [completion plan](superpowers/plans/2026-12-27-project-completion.md)**
require a clean installation with the isolated PDF reader, explicit review
before finalization, repeatable packaging, offline and live checks,
independent review and a record of unresolved findings.

**27 December 2026 · Local handoff.** The working tree includes edits
on top of the local `v0.1.0` tag at `ce452d5`. The [demo report](../evals/reports/demo/v0_1_1.json)
records this state as dirty. Its source manifest covers the Python source,
tooling, project metadata and lockfile. Tests check the current files and
preserve the two R7 reports by their original hashes. The local demo uses
synthetic inputs and local models. A person must check the cited terms before
using an answer. Three of the ten held-out answers omitted terms in the
[earlier evaluation](EVALUATION.md#10-r3-held-out-results).

### Default Docker workflow before the image reduction

| Observed on macOS arm64 | Accepted baseline plus planning docs | Local candidate |
|---|---|---|
| Version shown in the browser | 0.1.0 | 0.1.1 |
| Docker image ID | `sha256:3567cd88825b5afea07009a9839fad67fe7ae170129901d004153868b77cd4b1` | `sha256:6d57e8f2ce9faa32d8001aee5eb5be0799bf5b9a0f14e3e6eda65a50ab772531` |
| Clean install demo | `run_3f27d51206ae4bc9ac9af6f3a6cf2965` | `run_17b2850ec48b4be2b684442c483c3bab` |
| Offline tests in clean copy | 477 passed, 2 deselected | 479 passed, 2 deselected |
| Browser rejection after reload | `run_269cd4c1f01f43f6a2a4946b5238e527` | `run_0cdcadf038c24d328c2244c2e21362bc` |
| Browser approval and finalization after reload | `run_b50bfd0008644e6898dfcf455f97ce03` | `run_1591da7c9d974a469d6bbd4a23343772` |

Both fresh copies passed locked offline installation, configuration, required
Docker isolation, six-page synthetic NDA import, demo and tests. The browser
used separate local data directories, the production web build and the local
service on loopback. On the candidate, Docker reported ready and semantic
indexing produced 11 points for 11 chunks. Both candidate drafts cited page 5.
The answer included the five-year term and survival of confidentiality for
information disclosed before expiry. The test reviewer rejected one draft.
The other required approval and a separate finalization action. Reloading
preserved both decisions. The new lexical demo recorded
`run_e705780ddc064b30927455b7077ddb1c`, one verified citation on page 5
and `approval_required` on early finalization. The scripted local reviewer
exercises the approval mechanism. Its decision is test data.

### Local verification

From the repository root, the following commands passed. The Docker and model
tests require the local worker image and installed model. The saved demo records the temporary output path used during testing. The
validated JSON was copied byte for byte to the release evidence directory. For a fresh run, follow the
[setup instructions](../README.md#reproduce-the-current-docker-demo).

```sh
uv lock --offline --check
uv sync --offline --locked
uv build --offline --out-dir .venv/finish-build/candidate
uv run --offline --locked lexground --version
uv run --offline --locked ruff check .
uv run --offline --locked ruff format --check .
uv run --offline --locked mypy
uv run --offline --locked pytest -q -m "not llm and not e2e and not slow"
RUN_LEXGROUND_LLM=1 TEST_LEXGROUND_MODEL=gpt-oss:20b uv run --offline --locked pytest -q -m llm
R5_PDF_TEST_IMAGE_ID="$LEXGROUND_PDF_SANDBOX_IMAGE_ID" uv run --offline --locked pytest -q -m e2e
uv run --offline --locked python -m tools.verify_clean_install --offline-sync --model gpt-oss:20b
uv run --offline --locked python -m tools.verify_package_contents
uv run --offline --locked python tools/scan_secrets.py
uv run --offline --locked python tools/check_licenses.py
uv run --offline --locked python tools/check_js_licenses.py --verify-report
uv run --offline --locked python tools/check_js_licenses.py
git diff --check
```

- Python 3.13 built the source archive and wheel with Hatchling 1.33.0.
  The candidate passed 480 offline tests plus one live model test and
  one Docker boundary and recovery test. Type checks covered 122 files.
- Package verification reproduced all 21 synthetic PDFs byte for byte.
  The project scanner and a redacted Gitleaks scan of a temporary
  `tools.verify_package_contents.copy_package` snapshot found zero leaks.
  The scanner exception matches only the exact public scanner file hash
  on its manifest line in the specified generated reports.
- Python licence checks passed for 70 dependencies. Both the installed
  web inventory and [saved report](../evals/reports/security/v0_1_1_js_licenses.json)
  passed for 140 packages including 15 production dependencies.
- In `web/`, `pnpm install --frozen-lockfile --offline`, `pnpm typecheck`,
  `pnpm test` (41 unit and 8 component tests) and `pnpm build` passed.
- Independent read-only review returned **ACCEPT WITH MINOR NOTES** for
  the local changes. The reviewer inspected the code and saved results.
  The README now explains how to set the image ID before running the report.
  The release checklist records the tested build tool version.

### OpenCode verification on 27 December 2026

- [x] The running OpenCode 2.5.1 service loaded 102 project permissions and
  70 policies before the refresh. Three shell rules and three corresponding
  tool policies differed from the project file. The isolated check passed.
- [x] Confirmed zero active sessions, pending permissions and forms before
  `opencode api location.reload`. Three subsequent checks against the running
  service passed with 105 project permissions, 73 policies and 113 effective
  build rules. All three sampled denials followed the global allow rule.
  The reviewer was loaded. The reload applied the existing project file.
- [x] Simulated eight Git commands against each ordered list of project
  permissions, tool policies and effective build permissions. All 24 pattern
  checks matched the [approved policy](adr/0007-opencode-workspace-security.md#L47).
  These were read-only pattern checks. A push still requires explicit approval.

### Vulnerability checks

**27 December 2026 · Passed locally with previously accepted findings.**
The owner ran the connected audits on the candidate after DNS resolution
failed in the agent shell. The second run began on 26 December at 23:22:22 UTC. Local
verification matched the six file hashes and image ID against the actual inputs
and checked all package versions inside the running reader. Replaying the
recorded findings with the original baseline reproduced the connected result.
[Saved audit results](../evals/reports/security/v0_1_1_audits.json)

| Scope | Observed result |
|---|---|
| Python project | 72 packages, zero vulnerabilities or adverse statuses |
| Python PDF worker | 6 packages, zero vulnerabilities or adverse statuses |
| Web production | Zero advisories at every severity |
| Docker reader on arm64 | 13 Debian sources, 26 exact accepted matches, zero new matches |

The first connected run found 20 new advisories in the original 61-source
runtime. One affected OpenSSL and 19 affected SQLite. The scratch image
omits both libraries and their Python bindings. The builder retains the
pinned base and locked wheels. The original 99-entry baseline is intact.
The 73 entries outside this inventory include packages omitted by design.
The remaining 26 matches cover bzip2 (1), dpkg (1), gcc-14 (7), glibc (11)
and util-linux (6). The existing scope covers trusted synthetic PDFs with
required local Docker isolation. Review by 21 January 2027 or earlier when
fixes arrive. [Risk decision](adr/0014-r5-docker-pdf-sandbox.md#residual-risk-decision-2026-12-22)

### Reduced Docker image verification

- The final Docker image was `sha256:aa0ec27ac1de85a25813dce5f0dda7d70f545bd6561136df84065506d41274b9`.
  The locked input and Docker recipe digests appear in the audit evidence.
  It passed the isolation test on macOS arm64 with the Linux Docker engine.
  The test checks the complete Debian source package set, verifies the
  absence of the affected shared libraries and exercises containment and recovery.
- A fresh install imported the six-page sample and completed the bundled
  approval workflow with `gpt-oss:20b` in run
  `run_45aef4539aad4a909fdb95a2a1b24a5c`. Its offline suite passed 479 tests.
  The [refreshed report](../evals/reports/demo/v0_1_1.json) records
  `run_3e56c96248de4b6799292d9d602b6d52`, one verified citation on
  page 5 and a blocked attempt before approval. The browser results above
  describe the earlier image.
- Independent read-only review accepted the runtime reduction with a minor
  note. The image test now checks all 13 expected sources and passed again.
  A subsequent independent review request for the entire final patch hit
  the reviewer usage limit. The earlier full candidate review and the
  runtime review cover the two implementation stages.
- A final clean install reproduced 21 synthetic PDFs across 258 files,
  finalized `run_88db17e99a184687ac8df47695d4a0b2` and passed all 480
  offline tests. The live model and isolated Docker tests each passed separately.
- The frozen audit test checks the report digest and input hashes, verifies
  that every cited package and version appears in the inventory and
  reevaluates the saved Debian result against the reviewed baseline.
  Run `uv run --offline --locked pytest -q tests/test_audit_pdf_base.py`.

To repeat the live checks on a connected machine, run these commands from
the repository root. Start Docker and use the complete `image_id` from
the first command in the export. A rebuild may yield a different image ID.

```sh
LEXGROUND_PDF_SANDBOX_MODE=required ./lexground pdf-sandbox-check
export LEXGROUND_PDF_SANDBOX_IMAGE_ID='sha256:REPLACE_WITH_THE_RETURNED_HASH'
uv run --offline --locked python -m tools.audit_dependencies
LEXGROUND_PDF_SANDBOX_MODE=required uv run --offline --locked python -m tools.audit_pdf_base --baseline evals/reports/security/r5_accepted_debian_baseline.json
pnpm --dir web audit --prod --fetch-retries=0
```

The Python launcher uses cached packages. The scanners require live access
to OSV and the npm registry. GitHub verification of this version on native
Linux x86-64 remains pending a separately authorized push.

## Later acceptance themes

- **R5:** adversarial PDF/injection/cross-document leakage tests; dependency vulnerability audit; expanded secret scanning; parser preflight and local endpoint checks; frozen eval sets; full `docs/THREAT_MODEL.md` §10 checklist verified; release acceptance report.
- **R7:** licence/notice integrity, fail-closed dependency-licence policy, checked-in reproducible demonstration evidence with truthful process-only/Docker limits, and release-documentation cleanliness before an explicitly authorized local commit/tag.
