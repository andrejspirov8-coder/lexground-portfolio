# LexGround — Threat Model and Security Controls

**Status:** R1 ingestion accepted locally with final acceptance remediation R1-01–R1-03 completed (R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; targeted final read-only verification completed ACCEPT WITH MINOR NOTES; not pushed). **R2 semantic retrieval controls are conditionally accepted locally on 2026-12-20 after final verification (`src/lexground/` + tests + eval report); independent review completed ACCEPT WITH MINOR NOTES (no blockers/material findings; minor notes addressed); local R2 application commit authorized and not pushed.** R3 analysis controls are accepted locally. R4 local review and finalization controls are accepted locally. The first R5 hardening pass is accepted locally; the R5 release candidate adds default Docker PDF isolation, locked dependency/base-image audits, native Linux x86-64 verification and local setup/package verification. Native Linux verification and remote CI passed in GitHub Actions run `51142826446` on temporary pre-acceptance commit `a747405`; R5 was accepted locally on 2026-12-22 and the final local evidence/documentation commit `7132c9b` was created and pushed. Run `51150746026` on `7132c9b` failed only the security audit on newly published OSV advisory `GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312` in dev-only `pypdf 6.21.4`; patch commit `49650a8` updated dev-only `pypdf` to `7.3.1` (constraint `>=7.2,<8`) and passed all three jobs in GitHub Actions run `51154102184` on Linux `x86_64` (native JSON `status: passed`, `passed: 1`, `skipped: 0`, image lock SHA-256 `fe2b0e7c...29ad`). **R6A adds a local FastAPI service boundary with loopback binding, Host/Origin/CSRF/CORS and bounded-body controls; it was accepted locally on 2026-12-25 after independent read-only review returned ACCEPT WITH MINOR NOTES (notes addressed), with a separate local application commit `04f0a07` created on top of `a3d2e12` (not pushed). R6B adds the local-only Next.js UI, CSP middleware, plain-text rendering and bounded browser hints; source, pnpm lockfile/workspace, typecheck, 41 unit + 8 component tests, production build, loopback HTTP/nonce/CSP smoke and local Chromium workflow smoke were implemented/observed on 2026-12-25, and the final independent read-only review returned ACCEPT WITH MINOR NOTES on 2026-12-26 (all minor notes addressed), the user accepted R6B locally on 2026-12-26, and the separate local application commit `9690144` was created on top of `04f0a07` (not pushed), while Docker sandbox runtime success and CI remain unobserved.** **R7 (implemented and accepted locally 2026-12-26; final independent read-only review returned ACCEPT WITH MINOR NOTES and notes were addressed; local application commit and annotated local `v0.1.0` tag created locally; not pushed/published/deployed) adds the MIT project licence and PEP 639 metadata for original code/docs, the fail-closed JavaScript dependency licence policy/checker and notices (ADR-0017, `docs/THIRD_PARTY_NOTICES.md`) with a checked-in 140-package inventory, and the checked-in reproducible synthetic demo report with truthful `process-only`/Docker-unobserved provenance; it adds no runtime code, API/UI or dependency/lockfile change. Docker PDF sandbox runtime success and GitHub Actions CI for R6A/R6B/R7 remain unobserved/unexecuted.**
**Scope:** local-first single-user deployment on macOS or Linux; macOS arm64 verified locally and native Linux x86-64 verified in GitHub Actions run `51142826446`; synthetic documents only; no hosting or paid services.

## 1. Assets

- Source PDFs and extracted page text; page/offset provenance; chunks and embeddings.
- Findings, quotes, citation verification records and abstention reasons.
- Run state, human approval records, audit trail and finalised reports.
- SQLite databases and Qdrant local storage files; evaluation datasets and reports.
- Local model endpoints (`127.0.0.1:11434` Ollama, `127.0.0.1:8000` oMLX) and installed model files.
- Development harness configuration and credentials (outside the app boundary; see §9).

## 2. Trust boundaries

```text
Untrusted PDF bytes ──▶ parser ──▶ extracted text/chunks ──▶ retrieval index
                                                                    │
                             document-scoped retrieval + allowlist assertion
                                                                    ▼
Untrusted document chunks ──▶ prompt context (data only) ──▶ local LLM (zero authority)
                                                                    │ JSON only, no tools
                                                                    ▼
                                              schema validation ──▶ deterministic citation verifier
                                                                    │
                                                                    ▼
                                                  verified findings / abstention
                                                                    │
                                                                    ▼
                                                human approval (explicit) ──▶ final report
```

The model is **untrusted and has no authority**: its only output is structured data validated against a schema and checked by deterministic code.

## 3. Ranked threats and controls

| # | Scenario | STRIDE | L / I | Primary controls | Release |
|---|---|---|---|---|---|
| 1 | Indirect prompt injection in contract text ("ignore previous instructions", format hijack, fabricated findings, exfiltration attempts) | Tampering / Elevation | H / H | §5; no tools bound to analysis; JSON-delimited untrusted context; schema validation; deterministic verifier; human approval | R3, R5 |
| 2 | Citation spoofing / hallucinated quotes (fabricated, spliced, wrong page/document) | Spoofing | H / H | Deterministic normalized verbatim quote match on cited page/chunk with hash checks; citation validity kept separate from semantic correctness | R3 |
| 3 | Cross-document retrieval leakage (missing/wrong `doc_id` filter, model-supplied IDs, shared collection, payload tampering) | Info disclosure | M / H | Explicit `doc_id`; server-side Qdrant `doc_id` filter + post-retrieval verification against SQLite chunks/point IDs/source slices/hashes; fail closed; content-free append-only security events; twin-document leak tests | R2 |
| 4 | Exfiltration via rendered output or logs (Markdown image/URL injection, document text in logs) | Info disclosure | M / H | Findings rendered as plain text text nodes/`<pre>`; no Markdown/HTML renderer or `dangerouslySetInnerHTML`; nonce CSP with loopback-only `connect-src`; API JSON only with no request/response body logging; no remote fonts/scripts/images/telemetry; log redaction | R3, R6A, R6B |
| 5 | Crafted PDF (parser exploit, decompression/zip bomb, oversized pages, embedded JS/launch actions/attachments, encryption, traversal filename) | DoS / Tampering | M / H | §4 ingestion controls; text-only extraction; capped size/pages/timeouts; sandbox/fuzz in R5 | R1, R5 |
| 6 | Local model endpoint exposure (Ollama/oMLX have no auth; non-loopback binding) | Info disclosure / DoS | L / H (loopback verified) | Loopback-only validation in app config (R0); never bind non-loopback; preflight check at R5 | R0, R5 |
| 7 | Agentic misuse (document-driven tool calls, retry/loop exhaustion, retrying failed quote checks until something passes) | DoS / Elevation | M / H | No tool calling in analysis; bounded retries; never retry verifier/policy failures; per-run deadline and max iterations | R3, R4 |
| 8 | Supply chain (unpinned dependencies/plugins/MCPs, typosquatting, model downloads) | Tampering | M / H | `uv.lock`; pinned CI actions by SHA; incremental dependencies; license check; secret scan; no model downloads without approval | R0, R5 |
| 9 | Approval/audit tampering (auto-approval, stale approval, mutable audit rows) | Tampering / Repudiation | L / H | §7; hash-bound approval; append-only audit; model cannot set approved | R4 |
| 10 | Local file/log disclosure (DB/vector files readable by other local users) | Info disclosure | M / M | Data directory `0700`, files `0600`; log redaction; `.gitignore` excludes data/stores | R1, R5 |
| 11 | Local HTTP boundary abuse: DNS rebinding, malicious browser Origin/CSRF, wildcard CORS credentials, oversized upload/JSON DoS, verbose error leakage | Spoofing / DoS / Info disclosure | M / H | §11: loopback bind/Host allowlist, strict Origin/CSRF/CORS, bounded bodies, content-free errors, no docs UI/telemetry/body logging; local OS account remains the authority | R6A |
| 12 | Browser UI compromise/injection: rendered model/document HTML, external resource loads, non-loopback API URL, CSP bypass, auto-approval, untrusted `localStorage` hints | Tampering / Info disclosure | M / H | §12: loopback-only Next binding, nonce CSP with loopback-only `connect-src`, no `unsafe-inline`, no production `unsafe-eval`, plain-text rendering, CSRF header/no credentials/no redirects, explicit review/finalize gating, bounded validated hints, server-side R4 authority | R6B |
| 13 | Licence/evidence drift: unreviewed JS copyleft or unknown terms, missing notices, misstated project licence, tampered demo/inventory evidence | Repudiation / Legal | L / M | §13: MIT scope limited to original code/docs; fail-closed JS dependency licence policy with scoped production/dev-only exceptions; checked-in hash-pinned JS inventory and notice-coverage tests; fail-closed demo report validation with hash-pinned inputs/model/draft/citations; truthful dirty/process-only provenance | R7 |

## 4. Document ingestion controls

**Implemented in R1 (see ADR-0009):**
- PDF-only local-file validation: case-insensitive `.pdf` extension and `%PDF-` magic-byte check at byte 0. The R1 CLI has no HTTP layer; R6A adds a loopback-only HTTP upload that accepts one multipart `file` part but does not trust its declared media type or filename (bytes still pass the same validation, and the filename is sanitized metadata only).
- Configurable size cap (default 20 MiB) and page cap (default 300); over-limit files fail with structured codes (`oversized_file`, `too_many_pages`). The read is bounded at `max_bytes + 1` and re-checks length after reading.
- Encrypted PDFs rejected with `unsupported_encrypted` (PDFium password/security error or security-handler revision >= 0).
- Text extraction only via `pypdfium2`: no page rendering, form initialisation, JavaScript, launch actions or attachments. Tested against a PDF carrying an open-action JavaScript entry and an attachment.
- Generated storage filename `<sha256>.pdf`; original filename kept only as sanitized metadata; symlinked/escaping storage paths rejected with `path_escape`; existing stored files never overwritten and verified by hash.
- SHA-256 computed from input bytes; per-page text stored with 1-based page numbers and document-relative character offsets; parser name/version, PDFium version and timestamps persisted in SQLite with a transaction covering rows plus newly created file (rollback removes the new file).
- Structured error states for malformed, zero-byte, oversized, wrong-type, encrypted, too-many-pages, no-extractable-text, missing-file, storage and invalid-configuration cases; CLI errors carry no paths or document text and no tracebacks.
- `pypdf` is dev-only and used in tests/evaluation for independent comparison; corpus manifest/golden labels are the declared expectations, not parser output.

**Known R1 limits / deferred to R5:**
- No hard per-parse timeout or process sandbox: PDFium runs in-process and resource control is limited to byte and page caps. Worker isolation, timeouts, decompression-bomb tests, fuzzed/adversarial PDF corpus, parser CVE monitoring and storage-permission audit remain R5 work.
- A process crash after linking a new stored PDF but before the SQLite commit can leave an unreferenced generated file; no data is overwritten and a retry reuses a hash-matching file.
- Synthetic fixtures are single-column ASCII text PDFs; they do not cover OCR, scanned images, tables, ligatures or adversarial layouts.

**First R5 pass:** Ingestion uses a disposable PDFium process with a
10-second default deadline and an 8 MiB cap on the parent-consumed response.
Worker errors and stalled processes are resolved before document storage. The
child has a private working directory and a minimal environment. It shares the
operating system account with the parent. A separate memory limit and
OS-enforced sandbox remain open.

## 5. Prompt injection protections

- Treat all document text as untrusted data: fixed system/developer instructions; retrieved chunks encoded as JSON inside explicit delimiters; never concatenate document text into system instructions; escape delimiter strings.
- Bind **no tools** to the analysis call.
- Require schema-valid JSON (Pydantic; Ollama structured output using the JSON schema); validate and bound retries on malformed output.
- Every finding must carry `quote`, `chunk_id`, `page`, `doc_id`; code verifies the quote exists verbatim (after documented normalization) within the cited page/chunk and retrieved allowlist.
- The application independently validates all citations against the visible
  portions of the scoped authoritative source. One bad citation withholds the
  entire answer. It builds published answer text from claim fields and uses
  fixed explanations for abstentions.
- Rejected diagnostic fields can contain untrusted model text. Treat them as
  inspectable evidence of failure. No R3 path executes them or renders HTML.
- The model adapter refuses installed aliases marked remote, uses the loopback
  origin without environment proxies or redirects, caps response size and
  requests a bounded context with truncation and shifting disabled. The local
  Ollama runtime and installed model metadata are trusted dependencies.

**Honest limitations:** prompt injection is unsolved (OWASP LLM01:2025). Injection can still bias findings, omit issues, select a real but misleading/out-of-context quote, flood fields or trigger malformed-output retries. It cannot call tools, read other documents, approve/finalise reports, access network/files, or make an absent quote pass verification when controls are enforced. Semantic correctness remains a human/evaluation responsibility.

## 6. Retrieval isolation (implemented in R2; conventions in ADR-0010)

- Single-user: tenant isolation is not required, but document boundaries are mandatory.
- Every retrieval operation requires an explicit valid `doc_<64hex>` ID; `doc_id` is never derived from model output or query text. Semantic and lexical paths both enforce the requested document scope.
- Semantic retrieval stores `doc_id` in the Qdrant payload and sends a server-side `FieldCondition(doc_id == requested)` filter, then independently verifies every returned point: deterministic UUIDv5 point ID matches `chunk_id`, payload has exactly the eight documented keys, and doc/page/document spans and hash match a verified SQLite chunk recomputed from source page text.
- Scope or provenance violations fail closed: a mismatched string `doc_id` records `retrieval_scope_violation` (`doc_id_mismatch`) and raises `retrieval_scope_violation`; schema/duplicate/unknown/point-ID/payload failures record `retrieval_provenance_failure` and raise `retrieval_provenance_failure`. `security_events` is append-only (UPDATE/DELETE triggers abort) and stores only stable codes and requested doc IDs — no document/query text, payloads or paths.
- Chunk metadata: deterministic `chunk_id`, `doc_id`, page span, page/document character offsets, text hash, chunker version and chunk config fingerprint. Chunk IDs cover version/doc/ordinal/page/span/text hash; chunking config changes mark stored chunks stale and require explicit rebuild.
- Semantic tie-breaking is deterministic (`-score, page_no, page_char_start, chunk_id`); `top_k` is bounded `1..50`; query length (≤2000 chars) and lexical term count (≤64) are bounded. Similarity/BM25 scores are not probabilities.
- Lexical baseline (SQLite FTS5 `unicode61`, quoted OR terms, document filter) needs no model/Qdrant; it fails closed if stored chunks or FTS rows are tampered/missing/stale. Retrieval never serves a document in `pending`/`indexing`/`failed` state; index-state reconciliation verifies ready documents against chunks, FTS, configuration metadata and exact point-ID sets, and converts interrupted (`indexing`) builds to `failed` under the exclusive Qdrant lock.
- **R2 limits:** local Qdrant embedded is single-process with a non-blocking exclusive file lock; concurrent access by another process fails closed (`index_locked`) rather than corrupting state. Exact brute-force search and payload-index limitations apply (ADR-0003). The shared collection stores all documents together, so collection-level corruption/rebuild can affect other documents (`--rebuild` resets shared index state; re-index required). Qdrant/SQLite writes are not atomic together; interruption is recovered by reconciliation/explicit re-index, and a failed/partial index is not served. Path traversal/symlink containment and `0700`/`0600` best-effort permissions protect the local index files. R5 adds dependency vulnerability audit, fuzz/adversarial storage tests and parser sandboxing.

## 7. Workflow recovery and human approval (R4)

- LangGraph pauses for review after the R3 service seals a verified draft.
  Separate SQLite files store graph checkpoints and the approval ledger.
  Checkpoints use synchronous durability and restricted deserialization.
- Analysis retains R3's bounded retry behavior. The 300-second review workflow
  deadline seals the run as failed and excludes late results from review.
  A restarted command cannot silently repeat an interrupted model attempt.
- The fingerprint covers the complete analysis and its citations for a
  particular run. The review command records a local operator label, decision,
  timestamp, run ID and fingerprint. Finalization revalidates the draft and
  approval. Review audit rows are append-only.
- Authority derives from local operating system access. A reviewer label does
  not authenticate the user. This workflow does not defend against the local
  owner rewriting database files. Hosted tracing is disabled for graph calls.

## 8. Credentials and local data handling

- No plaintext credentials committed to Git. `.gitignore` excludes `.env*` (except `.env.example`), keys, certificates, data, SQLite/Qdrant files including WAL/SHM/journal sidecars, and coverage files. `.env.example` contains placeholders only.
- Ollama needs no API key. Model endpoint must be loopback (enforced in `Settings.ollama_host`); the R2 embedding adapter validates loopback origins, disables environment proxies and redirect following, sets explicit connect/request timeouts, sends `truncate=false`, rejects cloud tags (`:cloud`/`-cloud`), validates counts/dimensions/finiteness, and never logs document/query text or payloads in errors.
- Model selection requires an explicit `LEXGROUND_EMBEDDING_MODEL`; no embedding model is a default. R2 measured the installed `nomic-embed-text:latest` only; no models were downloaded.
- Local documents and credentials must not be transmitted to remote model providers.
- Secret scanning (`tools/scan_secrets.py`) plus license checking (`tools/check_licenses.py`) run offline in CI; `gitleaks` is available locally as a supplementary check. R5 expands scanning and adds dependency vulnerability audit. R2 dependency/license decisions are recorded in ADR-0010 §10 (MPL-2.0 exception limited to reviewed `pathspec` and `certifi`; exact hyperframe embedded MIT text hash).
- No 1Password dependency; no paid API credentials.

## 9. Development harness (OpenCode) security

**Scope:** Only repository-scoped development guardrails are documented in this portfolio snapshot. Personal workstation configuration is intentionally omitted.

**Project-level controls (`opencode.jsonc`, OpenCode V2 schema):**
- `share: "disabled"` (no sharing/telemetry by default).
- `permissions` (ordered `{action, resource, effect}` rules; last match wins; empirically verified with OpenCode 2.5.1 that project rules append after the global allow-all rule and therefore override it):
  - deny direct reads of secrets, Git metadata and developer configuration; allow placeholder-only `.env.example`;
  - ask for `external_directory` access using both `*` and `**` resources (workspace-scoped);
  - allow workspace edits but deny editing `opencode.jsonc` (including nested), `.opencode/**`, `~/.config/opencode/**`, `.env*` except `.env.example`, and `**/.git/**`; ask for `.github/workflows/**`, `tests/**`, `tools/**`;
  - shell: default `*` is `allow` (user-approved change on 2026-12-18 after R0 acceptance; ADR-0007 addendum), while listed routine commands and narrow argument variants remain allowed (`git status *`, `git diff *`, `git log *`, `uv run pytest *`; the pytest variant accepts pytest arguments), plus exact `opencode debug agents`, `uv lock --check`, `uv sync --locked`, `uv run ruff check .`/`format --check .`, `uv run mypy`, exact quality scripts, and `uv run lexground --help`/`--version`/`config-check`; permission denies cover risky command variants and wrappers (`git push`, `git push *`, `git -C * push *`, `command git push *`, `git remote add *`, `git remote set-url *`, `rm -rf`/`rm -fr`/`rm -r`/`rm -f` and `--recursive`/`--force`, `curl`, `wget`, `sudo`, `gh`, `uv publish`, `npm publish`, `bash *`, `sh *`, `zsh *`, `env *`, `/bin`/`/usr/bin` curl/wget); hard-deny policies cover the destructive/publication/wrapper variants and shell metacharacter chaining (`&&`, `||`, `;`, `|`, `$(`) after permissions/saved approvals; the single push exception is exactly `git push origin main`, allowed by one later permission rule and one later policy rule (user-approved 2026-12-22; ADR-0007 addendum 2026-12-22);
  - subagents restricted to `explore`, `general`, `reviewer`;
  - external research (`webfetch`, `websearch`) denied by default;
  - MCP permissions allow `codebase-memory-mcp_*` and deny known non-essential servers (`supabase`, `browse`, `exa`, `github`, `context7`); the hard policy below is fail-closed for all other MCP servers.
- `policies` (hard denies applied after permissions and saved approvals): shell metacharacter chaining (`&&`, `||`, `;`, `|`, `$(`), risky shell commands in both argument and bare forms, secret/global-config reads (root and nested glob variants), editing `opencode.jsonc` (root/nested), `.opencode/**`, `~/.config/opencode/**`, `.git/**`, `.env*` except `.env.example` (root/nested; allowed after the denies), `webfetch:*`, `websearch:*`, and MCP fail-closed (`mcp.use * deny` followed by `mcp.use codebase-memory-mcp allow`).
- `opencode-models-discovery` plugin is not disabled because it provides local Ollama model discovery.
- Read-only `reviewer` subagent (`.opencode/agents/reviewer.md`) for independent release review: edit/shell/webfetch/websearch/subagent and secret reads denied.

**Limitations:** OpenCode policies are pattern-based development guardrails, not an OS sandbox. Shell commands execute with the local account’s authority. Do not rely on these policies as a production security boundary. Do not print effective global configuration; use only the filtered verification tool if needed.

## 10. Security acceptance criteria (R5 verification)

- [x] Ingestion enforces PDF magic-byte and size/page caps, generated filenames, SHA-256, encrypted-PDF rejection and text-only extraction. R5 defaults to a bounded Docker worker with isolation verified before passing input. The opt-in process-only mode shares the host account's access. See ADR-0014.
- [x] Every chunk has `doc_id`, page span, character offsets; retrieval fails closed on out-of-scope or mismatched chunks. (R2 implemented and tested: chunk provenance/determinism, explicit document scope, Qdrant filter + independent allowlist/point/payload/source-slice/hash validation, append-only security events, twin-document zero leaks, partial/failed/interrupted index recovery, benchmark audit zero leaks/provenance failures.)
- [x] Offline analysis tests cover tool-free model calls, strict schemas, deterministic verification, invalid and fabricated evidence, and injection attempts asking for another document's content. Abstention carries no substantive claims. Semantic correctness is measured separately in the frozen R3 evaluation.
- [x] Offline workflow tests cover human approval bound to the exact report hash, append-only audit, restart recovery, and model content that cannot grant approval. Timeouts, partial failures and fail-closed verification have regression tests.
- [x] GitHub Actions has an offline quality gate with lockfile check, lint,
  format, mypy, offline tests, secret scan and licence check; a separate
  `security-audit` job for OSV Python/PDF-base audits with the reviewed Debian
  baseline; and a `native-linux-verify` job running
  `tools.verify_r5_native_linux`. Observed: run `51142826446` on temporary
  pre-acceptance commit `a747405` completed success for all three jobs. The
  native job JSON reported `status: passed` with `sandbox_test.passed: 1` and
  `skipped: 0` on Linux `x86_64` (kernel `7.0.0-1024-azure`, Docker `29.4.2`).
  Run `51150746026` on final R5 commit `7132c9b` passed the quality gate and
  native Linux verification but failed the security-audit Python step on
  newly published OSV advisory `GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312`
  (dev-only `pypdf 6.21.4`; fixed in `7.2.0`). Patch commit `49650a8` (dev-only
  `pypdf 7.3.1`) resolved it: run `51154102184` on `49650a8` completed success
  for all three jobs, with native JSON `status: passed`, `sandbox_test.passed:
  1`, `skipped: 0`, Docker `29.4.2`, image architecture `amd64`, and image lock
  SHA-256 `fe2b0e7c...29ad` matching `uv.lock`.
- [x] Local data dirs/files use restrictive permissions (`0700` dirs; SQLite and stored PDFs `0600`; WAL/SHM protected by `0700` dir). CLI error diagnostics redact configuration values and PDF bytes. Ollama/oMLX transport tests cover loopback enforcement, proxies and redirects.
- [x] Effective OpenCode rules verified read-only. Project secret scans are recorded in the R5 evidence. Global settings remain operator-managed.
- [x] The Python audit passed for the R5 candidate and the current PDFium revision includes the fixes linked to the five previously tracked advisories. This check covers those five advisories. A later OSV advisory (`GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312`, published after R5 acceptance) affected dev-only `pypdf 6.21.4` and failed CI run `51150746026`; the post-acceptance patch commit `49650a8` updates dev-only `pypdf` to `7.3.1` and passed all three jobs in CI run `51154102184`. [Current candidate evidence](../evals/reports/security/r5_acceptance_candidate.json)
- [x] The pinned Debian image still has 98 open tracker records and one
  undetermined record; explicit conditional acceptance was recorded on
  2026-12-22, scoped to trusted synthetic PDFs with the local Docker sandbox
  required, a 30-day review interval and earlier review on upstream fixes.

## 11. Local HTTP service boundary (R6A, accepted locally 2026-12-25)

Implemented in `src/lexground/api/` and documented in ADR-0015; accepted locally
on 2026-12-25 after independent review returned ACCEPT WITH MINOR NOTES (notes
addressed); local application commit `04f0a07` created on top of `a3d2e12`, not pushed.

- **Loopback process boundary:** `lexground serve` accepts only bind hosts
  `127.0.0.1`, `localhost` or `::1` and ports 1–65535, and defaults to
  `127.0.0.1:8000`. The app runs one process with one shared
  `LexGroundService` and `WorkflowService` so embedded Qdrant and workflow lock
  ownership are preserved. There is no login or multi-user model; local OS
  access is the authority.
- **Host/Origin/CSRF/CORS:** pure ASGI middleware requires exactly one `Host`
  header naming a loopback authority (DNS-rebinding defence), rejects duplicate
  or non-allowlisted `Origin` headers, rejects `Sec-Fetch-Site: cross-site`,
  requires exactly `X-LexGround-CSRF: 1` on mutating methods, and handles CORS
  preflights only for allowlisted loopback origins, `GET`/`POST`/`OPTIONS` and
  documented headers. No wildcard or `Access-Control-Allow-Credentials` is
  emitted; no cookies or credentials are issued. The allowlist comes from
  `LEXGROUND_API_ALLOWED_ORIGINS` (comma-separated loopback `http(s)` origins
  without wildcards, paths, credentials, queries or fragments; default
  `http://127.0.0.1:3000,http://localhost:3000`).
- **Body limits:** middleware caps route bodies before parsing: upload
  `max_pdf_bytes + 64 KiB` multipart overhead, other routes 1 MiB. Upload parsing
  allows one file part and zero non-file fields, caps non-file part size,
  rejects empty filename/wrong fields, reads file bytes in bounded chunks and
  enforces `max_pdf_bytes`; client filenames are metadata only and generated
  storage names remain SHA-256 based.
- **Response hygiene:** interactive `/docs`, `/redoc` and `/openapi.json` are
  disabled; `GET /api/v1/openapi.json` serves the schema. FastAPI telemetry
  (tracing, metrics, logs, operation spans, auto-configure) is disabled, `debug`
  is false, and the app does not log request or response bodies. All errors use
  `{"error":{"code":"...","message":"..."}}` with generic messages for 422,
  500 and unexpected failures — no Pydantic `detail`, traceback, path or
  document content. Structured analysis outcomes (`answered`, `abstained`,
  `generation_failed`, `verification_failed`) stay HTTP 200 as in the CLI.
- **Workflow boundary:** `POST /api/v1/workflows` validates input and persists
  a queued run synchronously without calling a model, then starts one managed
  background `process` task and returns `202`. Concurrent requests without the
  matching active `run_id` get `409 workflow_busy`; an identical retry returns
  the persisted view; a differing request for the active ID gets `409
  run_conflict`. Review/finalize stay synchronous and hash-bound, waiting
  briefly for the same active task to release the workflow lock. Shutdown
  cancels the task and leaves persisted `queued`/`analyzing` state recoverable
  through R4 `analysis_interrupted` semantics rather than silently repeating a
  model call.
- **Limits:** loopback binding plus Host/Origin/CSRF controls are not a security
  boundary against other processes or users on the same machine. R6A has no
  authentication, TLS termination, CSP browser UI, file-download endpoint or
  multi-worker mode. Same-process concurrent Qdrant-using requests can fail
  closed with `409 index_locked` while another operation holds the embedded path
  lock; callers may retry after the active operation. Shutdown cancellation
  leaves persisted interrupted state recoverable, but an already-running model
  worker thread may finish after lock release until its own timeout. Unexpected
  exceptions return content-free 500 envelopes while uvicorn may still write a
  server-side traceback to local stderr; request/response bodies are not logged.
  R6B renders findings as plain text with CSP and keeps the R4 approval
  semantics (see §12).
- **Verification:** offline API tests cover Host/Origin/CSRF/CORS rejection,
  body limits including streamed bodies, disabled docs, content-free errors,
  endpoint parity/error mapping, upload validation/limits, workflow lifecycle,
  busy/idempotent/conflict/cancellation recovery, `serve` host/port validation
  and OpenAPI schema. Observed results are recorded in `docs/ACCEPTANCE.md`
  (R6A).

## 12. Local browser UI boundary (R6B, accepted locally 2026-12-26; final review ACCEPT WITH MINOR NOTES, notes addressed; local application commit `9690144` created; not pushed)

Implemented in `web/` per ADR-0016. Dependency installation, typecheck, 41
Node unit tests, 8 Vitest/Testing Library component tests, production build,
loopback HTTP/nonce/CSP smoke and a local Chromium workflow smoke were observed
on 2026-12-25; the final independent read-only review returned ACCEPT WITH
MINOR NOTES on 2026-12-26 (all minor notes addressed; gates rerun). The user
accepted R6B locally on 2026-12-26 and the separate local application commit
`9690144` was created on top of `04f0a07` (not pushed). Docker PDF sandbox runtime
success and GitHub Actions CI were not observed (Docker unavailable locally;
protected workflow unchanged); browser smoke used an opt-in `process-only` API
instance with trusted synthetic data only, while the default remains
`required`.

- **Process/network boundary:** the Next.js server is started only on loopback
  (`next dev/start -H 127.0.0.1 -p 3000`) with `NEXT_TELEMETRY_DISABLED=1` and
  `poweredByHeader` disabled. The browser calls the R6A API directly at
  `http://127.0.0.1:8000` by default; `NEXT_PUBLIC_LEXGROUND_API_BASE_URL` is
  validated as a loopback `http(s)` origin without credentials, path, query or
  fragment and fails closed: invalid values produce a content-free plain-text
  HTTP 500 configuration error from middleware (and the client also refuses
  them). No Next-to-API proxy, cookie, auth header or remote resource is used.
- **CSP and headers:** middleware generates a fresh 128-bit crypto nonce per
  request, forwards `x-nonce` and request CSP for Next script nonces, and sets
  the response CSP plus `nosniff`, `no-referrer`, `X-Frame-Options: DENY`,
  restrictive `Permissions-Policy` and `Cross-Origin-Opener-Policy: same-origin`.
  Production CSP has `default-src 'self'`, nonce + `strict-dynamic` scripts, no
  `unsafe-inline`, no `unsafe-eval`, `style-src 'self'`, `font-src 'self'`,
  `img-src 'self' data:`, `connect-src 'self' <validated loopback API origin>`,
  `object-src 'none'`, `base-uri 'self'`, `form-action 'self'` and
  `frame-ancestors 'none'`. Development adds only `'unsafe-eval'` and loopback
  HMR websockets. No inline `style` props are used. The root layout reads
  `headers()` and pages declare `dynamic = "force-dynamic"` so App Router
  output is dynamic and receives the request nonce. The production build/HTTP
  smoke observed unique per-request nonces, all rendered script tags nonced
  (0 nonceless), no `unsafe-inline`/`unsafe-eval`, `connect-src 'self'
  http://127.0.0.1:8000`, static security headers, no `x-powered-by` and
  `Cache-Control: no-store`; the local Chromium smoke observed 0 scripts
  without nonce, no CSP violations and loopback-only requests. An invalid base
  URL produced a content-free plain-text HTTP 500 with `default-src 'none'`.
- **Untrusted rendering:** document pages, filenames, questions, answers,
  claims, quotes, metadata and error text are rendered only as React text nodes
  or `<pre>`; no `dangerouslySetInnerHTML`, `innerHTML`, `outerHTML`,
  `document.write`, Markdown renderer, iframe, `window.open`, document-supplied
  link/image, external font/script or analytics/telemetry. Workspace links
  are rendered only for verified document/run ID shapes; malformed IDs show
  plain-text fallbacks. Python source tests scan `web/app`, `web/components`,
  `web/lib`, middleware and config for these forbidden patterns and
  non-loopback URLs.
- **CSRF/credentials/errors:** `web/lib/api-client.ts` validates stable IDs
  before URL construction (and workspace links only render validated IDs),
  sends `X-LexGround-CSRF: 1` on every POST, uses
  `credentials: "omit"`, `cache: "no-store"` and `redirect: "error"`, maps the
  content-free API error envelope to typed errors, and never logs or renders
  raw response bodies; unexpected errors are shown generically.
- **Approval semantics:** review controls exist only for `needs_review` with a
  valid read-only `draft_sha256`; finalize controls exist only for `approved`
  and require an explicit click. Polling stops on `needs_review` and every
  terminal state. The R6A API/R4 ledger remains the authority; UI state or hints
  cannot approve or finalize a run.
- **Browser hints:** `localStorage` contains only bounded recent-run hints (max
  20; run ID, document ID, question, timestamp, last-seen status) under
  `lexground.recent-runs.v1`. Malformed entries are dropped, storage failures
  are tolerated, and authoritative state is always fetched from
  `GET /api/v1/workflows/{run_id}`. Document text is never stored.
- **Dependencies/audit:** `web/pnpm-lock.yaml` (v9) and
  `web/pnpm-workspace.yaml` pin the reviewed graph: `next 15.5.31`,
  `react`/`react-dom 19.3.1`, `postcss 8.5.35` override (no `8.4.31`), optional
  `sharp` ignored and `esbuild` install script allowed. `pnpm audit --prod` on
  the final lockfile was user-observed in an online terminal as 0
  vulnerabilities (agent shell has no DNS; pre-override run had 4 advisories
  via `next -> postcss 8.4.31`). JS licenses were inventoried (140 unique
  name@version packages total; counts corrected in R7: MIT 120, Apache-2.0 6,
  ISC 4, BSD-2-Clause 2, BSD-3-Clause 2, MPL-2.0 2, 0BSD 1, BlueOak-1.0.0 1,
  CC-BY-4.0 1, MIT-0 1; production 15 after ignoring `sharp`: MIT 10, 0BSD 1,
  Apache-2.0 1, BSD-3-Clause 1, ISC 1, CC-BY-4.0 1, with only `caniuse-lite`
  CC-BY-4.0 outside the Python allowlist; dev-only MPL-2.0 `lightningcss`/
  `lightningcss-darwin-arm64`, MIT-0 and BlueOak-1.0.0). R7 now declares the
  MIT project licence, fail-closed JS dependency licence policy, notices and
  checked-in inventory report (see §13).
- **Limits:** there is no login/multi-user authorization; local OS access is
  the authority. CSP and plain-text rendering are defence-in-depth, not a
  boundary against other processes or users on the same machine, and
  `localStorage` is readable/modifiable by anything in the same origin.
  Docker PDF sandbox runtime success and GitHub Actions CI for R6B are not
  observed; local browser smoke used explicit trusted-synthetic `process-only`
  mode because Docker was unavailable. The user accepted R6B locally on
  2026-12-26 and the separate local application commit `9690144` was created on
  top of `04f0a07` (not pushed).
- **Verification:** Node unit tests (41) and Vitest/Testing Library component
  tests (8) cover loopback URL/CSP/nonce, API client/error mapping,
  polling/abort/stop states, recent-run bounds/tolerance, review/finalize
  gating, hostile plain-text rendering, upload/list, malformed document-ID link
  fallback and formatting; Python `tests/test_web_security.py` (10 tests)
  checks source patterns, headers/CSP, scripts, dependencies,
  lockfile/workspace policy and required screens. Observed results are recorded
  in `docs/ACCEPTANCE.md` (R6B).

## 13. Release licence and evidence integrity (R7 portfolio release, 2026-12-26)

Implemented and accepted locally as the R7 portfolio release on 2026-12-26 on
top of `9690144` (ADR-0017); final independent read-only review returned ACCEPT
WITH MINOR NOTES and notes were addressed; the separate local R7 application
commit and annotated local `v0.1.0` tag were created locally. Push, publication
and deployment remain unauthorized.

- **Project licence scope:** `LICENSE` declares MIT for original LexGround
  source code and documentation (`Copyright (c) 2026 LexGround contributors`)
  with PEP 639 metadata in `pyproject.toml` (`license = "MIT"`,
  `license-files = ["LICENSE"]`). Third-party dependencies retain their own
  licences (`docs/THIRD_PARTY_NOTICES.md`). Declaring a licence is not
  publication authorization; `hatchling` remains unpinned as a public-release
  gate.
- **JavaScript dependency licence policy:** `tools/check_js_licenses.py`
  evaluates the installed pnpm graph (`pnpm licenses list --json`/`--prod`)
  with production allowlist MIT/ISC/BSD-2-Clause/BSD-3-Clause/Apache-2.0/0BSD
  plus CC-BY-4.0 only for `caniuse-lite` (attribution in notices);
  development-only adds MIT-0, BlueOak-1.0.0 and MPL-2.0 only for
  `lightningcss`/`lightningcss-*`. GPL/AGPL/LGPL/SSPL/EUPL/BUSL, production use
  of dev-only licences, CC-BY-4.0 on other packages, MPL-2.0 outside
  `lightningcss*`, unknown identifiers, `WITH` qualifiers, malformed/empty
  expressions and compound expressions with any disallowed/unknown term fail
  closed; optional `sharp`/libvips remains excluded via
  `ignoredOptionalDependencies`. The checked-in report
  `evals/reports/security/r7_js_licenses.json` (SHA-256
  `34f59d43b5687a63410141f9af5e98e1f5dc8e060bec7d6d83e355d88a885c0c`)
  records 140 unique packages (15 production, 125 development-only; MIT 120,
  Apache-2.0 6, ISC 4, BSD-2-Clause 2, BSD-3-Clause 2, MPL-2.0 2, 0BSD 1,
  BlueOak-1.0.0 1, CC-BY-4.0 1, MIT-0 1), workspace/lock hashes and policy;
  `--verify-report` checks it offline against current workspace hashes and
  policy. Platform-specific optional binaries in the frozen lockfile are
  covered by the lock hash and reviewed same-family rules; other platforms must
  rerun the live checker. Failures are content-free.
- **Synthetic demo evidence:** `tools/report_demo.py` reuses `tools/demo.py`
  with a recording runner in a temporary data directory for the existing
  synthetic `nda_01.pdf` (`What is the confidentiality period?`, `lexical`,
  reviewer `Local demo reviewer`, local `gpt-oss:20b`). It fails closed unless
  the pre-approval finalize gate holds, the draft hash is bound across
  review/finalize, the final status is `finalized`, the generation model matches
  the requested tag with digest, all accepted citations verify, and input
  hashes match. The checked-in report `evals/reports/demo/r7_demo.json`
  (SHA-256 `b088414540a981545eb40cebdefb9b48385b6caac9d5b2e3ae4fe4480fcfc6d8`;
  regenerated after sandbox-validation hardening) records a run from the
  uncommitted R7 tree over `9690144`
  (`git_dirty: true`), `process-only` sandbox mode and
  `docker_sandbox_runtime_observed: false`, 1 answered claim, 0 rejected claims
  and 1 verified citation (page 5, `normalized_match`, `review_required`).
  `.gitleaks.toml` allowlists only the exact `tools/scan_secrets.py`
  source-manifest line for this report; offline tests pin report hashes,
  notice coverage, current input hashes and that the stored source fingerprint
  equals the current tree's `source_fingerprint()`; sandbox validation rejects
  `process-only` claiming Docker observation, `required` without Docker
  observation and mode-mismatched limitation text.
- **Limits and truthful evidence:** default Docker PDF sandbox runtime success
  remains locally unobserved (Docker socket unavailable; explicit
  trusted-synthetic `process-only` mode used for report/clean-install/launcher
  smoke); GitHub Actions CI for R6A/R6B/R7 is unexecuted (protected workflow
  unchanged); `pnpm audit --prod` and OSV/registry checks were not rerun by the
  agent (no DNS; final unchanged lockfile is user-observed 0 vulnerabilities);
  `hatchling` is unpinned; stale protected `.opencode/agents/reviewer.md` prompt
  and `tools/verify_opencode.py` 6-rule failure remain separate configuration
  decisions. Reports are SHA-256 provenance, not signatures; the demo is one
  non-deterministic model run and is not a benchmark or legal advice. No push,
  tag, publication or deployment is authorized.
