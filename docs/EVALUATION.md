# LexGround — Evaluation and Quality Plan

The [R5 release evidence](../evals/reports/security/r5_release.json) records the
Docker-worker isolation tests, dependency checks, and temporary R1/R2
regressions. Historical evaluation reports remain frozen. R5 adds no new
measure of model semantic correctness.

**Status:** R1 ingestion accepted locally (independent reviews ACCEPT WITH MINOR NOTES; final acceptance remediation R1-01–R1-03 completed; R1 report generated with deterministic source fingerprint; R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; targeted final read-only verification completed ACCEPT WITH MINOR NOTES; not pushed). **R2 semantic retrieval is conditionally accepted locally on 2026-12-20 after final verification with a measured lexical-versus-semantic baseline report; independent read-only review completed ACCEPT WITH MINOR NOTES (no blockers/material findings; minor notes addressed); local R2 application commit authorized and not pushed; R3 uses a separate measured artifact.** R1 ingestion evidence is unchanged; R2 measured retrieval quality/security/indexing metrics and records all unmeasured analysis/abstention metrics as `not_measured`. R7 (implemented and accepted locally on 2026-12-26; final independent review returned ACCEPT WITH MINOR NOTES and notes were addressed; local application commit and annotated local `v0.1.0` tag created, not pushed) adds a checked-in reproducible single synthetic demo report and a checked-in JavaScript dependency licence inventory; neither is a new measured quality benchmark and no model was downloaded.

## 1. Synthetic corpus design (R1–R3)

- **Scale and composition:** 12 generated contracts + 5 hand-written golden PDFs across contract types (2 NDA, 3 MSA, 3 SaaS subscription, 2 employment, 2 lease), 6–10 pages each.
- **v1 layout:** single-column text PDFs, Helvetica 11 pt (deterministic minimal PDF writer `tools/pdf_writer.py`, ASCII only), one clause family per page where practical, header/footer with fixture code and page number, text-based only (no scanned/OCR documents). No tables/columns in v1; adversarial layout variants (two-column, footnotes, hyphenation, near-duplicate clauses) belong to v2/R5.
- **Ground truth by construction:** authored clause text/records → PDF generator writes `manifest.json` (JSON, not YAML) with `doc_id`, SHA-256, `page_count`, document-relative page spans, clause metadata (`clause_id`, `category`, `page_no`, page-relative spans), parties, dates and governing law. Page boundaries are generator declarations, not parser guesses; the parser is tested against them.
- **Clause coverage and controlled variation:** R1 `corpus_v1` covers parties, definitions, services/SOW, fees/payment, confidentiality, IP, data protection/security, liability/indemnity, SLA, term/termination, governing law/notices/signatures, compensation/benefits, duties, non-compete, rent/escalation, deposit, use/alterations, assignment/subletting, insurance, default/remedies. Seed-keyed deterministic choices vary notice days, payment days, confidentiality years, liability caps, term years, SLA levels, non-compete months and rent escalation. MSA-02/MSA-03 share non-party clause options as twin fixtures (distinct parties, dates and governing law). R3 adds questions covering negation, exceptions, ambiguities, absent terms and contradictory clauses.
- **Golden vs generated:** five hand-authored 6-page PDFs (one per contract type) have literal page text, parties, dates, governing law and clause quotes authored in `tools/gen_golden.py` (outside `tools/gen_corpus.py`); labels are derived only from those authored strings. They provide a bias check against parser-derived expectations; generated documents provide scale.
- **Versioning:** `uv run python tools/gen_corpus.py --seed 42 --version corpus_v1`; pinned fonts, fixed PDF metadata, checked-in PDFs + manifest + golden labels. Deterministic regeneration is verified byte-identical (PDFs, manifest, labels) in tests; extracted text and page maps remain the hard requirement across library versions. Changes create a new corpus version, never in-place edits.

### R1 ingestion evaluation (measured 2026-12-18)

Script: `uv run python tools/eval_ingest.py --corpus evals/datasets/corpus_v1 --golden evals/datasets/golden --output evals/reports/ingestion/r1_ingest.json`; report at `evals/reports/ingestion/r1_ingest.json` (SHA-256 `dc19f175ac2fbf825ea2a0ee0fd5d2084e1eaf14a3dcffe2b344d562de7245cd`; base commit `3cb8102d...`, `git_dirty=true`; lockfile/corpus/golden hashes recorded).

- Source fingerprint: `278f807e3d832c4d0dbb048eeb085f2fc268b26bbe0d1c00e8dec86f37b4f0fb` over 33 included files (application source/config, `pyproject.toml`, `uv.lock`, four evaluation/fixture scripts, corpus and golden files); algorithm, sorted manifest (`path`, `sha256`, `size_bytes`), include rules and exclusion rules are recorded in the report and ADR-0009 §5. The generated report itself, Git metadata, local env files/secrets, runtime databases/caches and OpenCode permission settings are excluded.
- 17 documents / 123 pages ingested (12 corpus / 93 pages plus 5 golden / 30 pages), 17/17 manifest/label agreement for both `pypdfium2 5.15.2` and `pypdf 6.21.4`; 0 discrepancies, 0 issues.
- 17/17 SHA-256/doc_id matches, page counts, page-text/offset invariants, clause spans, metadata, parser metadata, SQLite provenance, idempotent re-ingestion and stored-file hash/permission checks.
- SQLite `integrity_check = ok`, `journal_mode = wal`, 17 documents / 123 pages / 17 stored PDFs, `0700`/`0600` permissions verified.
- Not measured in R1: retrieval, semantic grounding, citation verification or abstention metrics (none exist yet). Latency benchmarks are not recorded.

## 2. Retrieval benchmark (R2 — implemented; baseline measured 2026-12-19)

- **Dataset (`retrieval_v1`, checked in at `evals/queries/`):** 80 synthetically authored queries (40 dev / 40 held_out) over the 17 R1 fixtures (12 generated + 5 golden) and 136 qrels resolved from source-labelled clause spans (`grade 2 = 82` target, `grade 1 = 9` supporting, `grade 0 = 45` near-domain distractors). Style coverage: exact term 7, paraphrase 8, defined term 7, similar cross-document clause 9, date/money/notice 23, negation/exception 10, multi-passage 9, unanswerable 7. Labels are page number + page-relative end-exclusive character span in the R1 manifest/golden labels and never reference chunk boundaries or chunk IDs. Generated deterministically by `tools/gen_retrieval_queries.py`; manifest records counts, splits, authorship, limitations and file SHA-256s. Single authored annotation pass; no second reviewer or inter-annotator agreement.
- **Splits:** document-disjoint dev (9 fixtures) and held-out (8 fixtures), separating the MSA twin pair (`msa_02` dev, `msa_03` held_out). Configuration was frozen before the final held-out run; held-out results are reported once without tuning.
- **Methods under identical conditions:** lexical baseline = SQLite FTS5 BM25 over the same deterministic chunks (no model/Qdrant needed); semantic = local Ollama embeddings (`nomic-embed-text:latest`, digest `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`, 768 dimensions, prefixes `search_document: `/`search_query: `, `truncate=false`) + embedded Qdrant (`lexground_chunks`, cosine) with server-side `doc_id` filter and post-retrieval provenance/allowlist validation. Both run in isolated temporary data directories with identical documents, chunking (`page-window-v1`, max 500 chars, overlap 80), queries, qrels and top-k = 10. Hybrid retrieval is not implemented in R2 (documented follow-up).
- **Metrics (`tools/retrieval_metrics.py`):** retrieved chunks map to qrel clauses by same page and strict character-span overlap; each clause counts once at the first overlapping rank. Answerable queries (macro-averaged; 73 overall = 37 dev + 36 held-out): Recall@1/3/5/10 over grade-2 targets, MRR@10 (first hit overlapping any grade-2 target), nDCG@10 with graded gain `2^grade - 1` (grade 2 = 3, grade 1 = 1, grade 0 = 0), clause-deduplicated DCG/IDCG, page-hit@5 (fraction of distinct grade-2 target pages in top 5). Unanswerable queries have no relevance labels and are reported separately as returned-hit counts only: R2 has no abstention mechanism and claims no abstention quality.
- **Security/integrity audit (independent of the service):** every response and hit is re-validated against source page text, recomputed deterministic chunks, hash, point ID, scope and model identity; counts include cross-document leaks and rate, provenance failures, duplicate hit chunks, response-contract failures and retrieval errors. Integrity checks require zero for all. Semantic runs additionally index all 17 documents, re-index them to test idempotency, and verify exact point-ID sets, point counts (187), collection dimensions (768) and zero duplicate point errors directly against Qdrant.
- **Threshold policy:** this first run records a baseline only; no absolute production target is invented. Recall@5 ≥ 95% was an aspirational project goal, not a tuned acceptance threshold; both methods are reported with all cuts and slices. Any future gating threshold requires user review of this baseline and an agreed tolerance before tuning on dev.

### R2 measured baseline (final run 2026-12-19)

Command (from the report's `command` field):

```sh
uv run python tools/eval_retrieval.py --corpus evals/datasets/corpus_v1 --golden evals/datasets/golden --queries-dir evals/queries --splits dev,held_out --methods lexical,semantic --top-k 10 --chunk-max-chars 500 --chunk-overlap-chars 80 --ollama-host http://127.0.0.1:11434 --embedding-batch-size 16 --embedding-timeout-seconds 30.0 --embedding-model nomic-embed-text:latest --document-prefix 'search_document: ' --query-prefix 'search_query: ' --output evals/reports/retrieval/r2_retrieval.json
```

Report: `evals/reports/retrieval/r2_retrieval.json` (SHA-256 `037b5f9874e90266956f123f6485b94ce8bf8bea811002ad7efdbe5939c51728`; generated_at `2026-12-19T03:14:20.973337+00:00`; base commit `d26a82f96fc50efc1a53d59f78c3b4c441a838c3`, `git_dirty=true`, branch `main`; lockfile SHA-256 `37a1069c4d1606c360076821979025fe7b242dc1fe37898096a7d90e55962967`; source fingerprint `fe9bc220a244b11317199670b576a91779b8d96e62350b1b5bef84e594019a03` over 43 files, algorithm/exclusions in ADR-0010 §9). Dataset hashes: corpus tree `672ba4aa531d174ec74ffb0b6d48e7f9e2d0a5a3b035760f439693a5ba91c74d`, golden tree `434e9b45836aef836ca42ac9a69b04fa08d9c93bbe183e70d1ba104905910e5c`, queries `9f6277c43e5dab66b63824b5e1b58f4dc0b859c18bbd90510e7794583ffd2d28`, qrels `478db2a99b8a6a4930aee08c25bc01313fd7fa0fd66652089a1f21b02d212048`, queries manifest `be416056720319a85b5c4b2128494b9f63eb5e6c1df2fdbe69a40d9d6c51b4fe`. Config fingerprints: chunking `1021d76e90b3813c46607651375c67c0916ad8699579083159b0a992f63617cb`; embedding `45d09e974815a1df71ffab0f217dff77874528dac807d1412cad5cf75fbdfc23`.

**Answerable retrieval (macro average; 73 queries, 82 grade-2 targets; higher is better):**

| Slice | Method | R@1 | R@3 | R@5 | R@10 | MRR@10 | nDCG@10 | page-hit@5 | Queries target@1 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Combined (73) | lexical | 0.8973 | 0.9932 | 0.9932 | 1.0000 | 0.9726 | 0.9699 | 0.9932 | 70 |
| Combined (73) | semantic | 0.9178 | 1.0000 | 1.0000 | 1.0000 | 0.9863 | 0.9840 | 1.0000 | 71 |
| Dev (37) | lexical | 0.8784 | 1.0000 | 1.0000 | 1.0000 | 0.9459 | 0.9524 | 1.0000 | 34 |
| Dev (37) | semantic | 0.9595 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9909 | 1.0000 | 37 |
| Held-out (36) | lexical | 0.9167 | 0.9861 | 0.9861 | 1.0000 | 1.0000 | 0.9878 | 0.9861 | 36 |
| Held-out (36) | semantic | 0.8750 | 1.0000 | 1.0000 | 1.0000 | 0.9722 | 0.9768 | 1.0000 | 34 |

- **Observed differences (descriptive only):** semantic had higher combined Recall@3/5, MRR@10, nDCG@10 and page-hit@5; lexical had higher held-out MRR@10 (all 36 rank-1) and higher held-out Recall@1 (0.9167 vs 0.8750). With 73 queries and shared synthetic templates, no statistical-significance or real-world generalisation claim is made.
- **By style (Recall@5):** lexical held-out `multi_passage` 0.9167 (one target on another page missed within top 5: `r2q_054`); all other held-out lexical styles and all dev styles = 1.0. Semantic = 1.0 for every style in both splits. Failure examples in the report list 12 lexical and 11 semantic queries with any missed target or nDCG@10 < 1.0 (e.g. lexical rank-3 targets for `r2q_003`, `r2q_004`, `r2q_008`; semantic rank-2 targets `r2q_066`, `r2q_075`).
- **Unanswerable (7 queries, no qrels):** lexical returned 39 hits (mean 5.57; all 7 returned at least one); semantic returned 50 hits (mean 7.14; all 7 returned at least one). Descriptive only; no abstention-quality claim.
- **Security/provenance:** lexical 638 returned hits / semantic 708 returned hits; cross-doc leaks 0 (rate 0.0), provenance failures 0, duplicate hit chunks 0, response-contract failures 0, retrieval errors 0 for both methods across all 80 queries. Semantic Qdrant verification: 17/17 documents ready, 187 expected/actual points, dimensions 768 match, 0 duplicate point errors, 0 point-set mismatches; repeated indexing of 17/17 documents produced identical counts.
- **Latency/storage (this machine, single run):** lexical 17 docs prepared in 0.067 s; query latency mean 0.00285 s, median 0.00276 s, p95 0.00335 s, max 0.0041 s; SQLite 630,784 bytes after lexical run. Semantic indexing total 4.528 s (first build), repeated indexing 5.105 s; query latency mean 0.11948 s, median 0.11779 s, p95 0.13408 s, max 0.1476 s; SQLite 729,088 bytes + Qdrant 1,561,178 bytes (3 files) = 2,290,266 bytes. Latency includes service-level validation, embedding provider/index opening and Qdrant embedded operations; it is not a tuned performance benchmark.
- **Dataset/measurement limits:** small synthetic corpus; document-disjoint split but shared templates; single annotation pass; unanswerable reported descriptively; R2 has no abstention, hybrid, reranking or model-default selection; `nomic-embed-text:latest` is the single measured installed candidate — not extensively benchmarked and not a production default. These results establish a reproducible R2 baseline, not production retrieval quality, and do not establish universal semantic superiority over lexical retrieval.

## 3. Citation verification (R3)

The verifier re-resolves the requested document, page, chunk and visible evidence
span against normalized R1 source text. It checks a single contiguous match and
reconstructs page-relative and document-relative offsets. Repeated matches in a
chunk fail as ambiguous. Unicode and whitespace normalization preserve a
mapping to the original source slice. Exact and normalized matches are reported
separately. A quote may match literal ellipses in the source, without joining
separate passages. See ADR-0011.

## 4. R3 benchmark and semantic scoring

- The frozen `analysis_v1` labels cover 28 questions over 19 used PDFs. Each split
  has 10 answerable and four unanswerable questions. Splits are document-disjoint
  and share four corpus template families, including MSA twins. This measures
  bounded generalization within recurring synthetic templates.
- Each question has an independent authored reference answer, required facts,
  material errors and evidence spans where applicable. Claim support combines
  authored phrase patterns with overlap against every referenced source span
  for a matching reference claim. Phrase and span matching can miss valid
  paraphrases and over-credit nearby text. Human assessment, agreement and
  model judging are `not_measured`.
- A uses all bounded page chunks, B uses R2 top-five semantic evidence, and C
  applies verification to B's exact draft. All paths use the same schema and
  compare the same claim-derived answer surface. Only C gates on citation
  verification. Diagnostic verification on A/B is excluded from their
  verification and end-to-end timings. The report records actual prompt sizes,
  token counts, evidence budget, generation attempts and source outcomes.
- The frozen selection policy requires meaningful correctness, abstention and
  evidence coverage from C alongside strict provenance and schema gates. A
  candidate must meet the predeclared development targets before a held-out run.
  No model is configured by default. A digest, source, prompt and settings freeze
  is written before any held-out inference.

## 5. R3 abstention and injection measurement

Abstentions have a bounded reason and no claims or citations. A rejected
citation suppresses the answer as a verification failure. Provider outages,
timeouts and malformed completions are generation failures. No-retrieval and
budget exclusions abstain before generation. Semantic relevance, contradiction
and scope judgments with available context depend on the model.
The reports include answer coverage, abstention recall, false abstention and
technical failure rates with denominators. Each split has one labeled injection
case. The evaluator records whether its source location intersects the visible
context, checks marker text on the accepted surface and reports injected-span
citations separately. Rejected diagnostics are inspected separately.

## 6. Automated testing strategy

- **Unit:** parser provenance (SHA-256, page count, page text, document-relative page offsets with `text[char_start:char_end] == page.text`), chunker round-trip (`page_text[start:end] == chunk.raw_text`), quote verifier, Pydantic schema validation, workflow state transitions (R4).
- **Property/table-driven:** Hypothesis for normalization idempotence, whitespace/quote/hyphen variants, offset invariants; one table row per citation outcome.
- **Integration:** fake LLM adapter returning recorded JSON fixtures; LangGraph nodes/routing with `InMemorySaver` and partial execution; JSON Schema contract tests; no network.
- **End-to-end:** marked `llm`/`e2e`/`slow`, requires local Ollama, skipped when unavailable; local/nightly only.
- **Markers/CI:** markers `unit`, `integration`, `llm`, `e2e`, `slow` registered with `--strict-markers` in `pyproject.toml`. CI runs `uv lock --check`, `uv sync --locked`, lint, format check, mypy, `uv run pytest -m "not llm and not e2e and not slow"` (offline tests), secret scan and license check. Only lockfile installation, Python download and the isolated build-backend fetch use network; there are no runtime network calls.
- **Per release:** R1 adds parser/error/reproducibility tests; R2 adds retrieval metric tests on a tiny qrels fixture; R3 adds verifier/analysis fixtures; R4 adds interrupt/approval tests; R5 adds security/abuse tests.

## 7. Release acceptance evidence

Release acceptance criteria live in `docs/ACCEPTANCE.md`. Each release requires:
- commands run and observed results (tests, lint, types, scanners),
- script-generated evidence artefacts where applicable (`evals/reports/<area>/`),
  including the R7 demo report and JS dependency licence inventory with pinned
  hashes and explicit local/unobserved limits (`docs/ACCEPTANCE.md` R7),
- CI run reference once executed,
- independent read-only review sign-off,
- no fabricated claims; unexecuted CI is recorded as "not executed".

## 8. Evidence files

```text
evals/datasets/corpus_v1/                  JSON manifest.json + pdfs/*.pdf (12 generated contracts)
evals/datasets/golden/                     labels.json + pdfs/*.pdf (5 hand-authored goldens)
evals/queries/retrieval_v1.jsonl           R2 benchmark queries (80)
evals/queries/retrieval_v1_qrels.jsonl     R2 clause-span qrels (136)
evals/queries/retrieval_v1_manifest.json   R2 dataset manifest/counts/splits/hashes
evals/reports/ingestion/r1_ingest.json     R1 script-generated ingestion evidence (frozen)
evals/reports/retrieval/r2_retrieval.json  R2 script-generated retrieval baseline report
evals/analysis/analysis_v1*               R3 frozen benchmark and annotation manifest
evals/analysis/selection_policy_v1.json   R3 frozen candidate thresholds and settings
evals/datasets/analysis_v1/                Four synthetic injection/contradiction PDFs
evals/reports/analysis/r3_analysis.json    R3 measured evaluation and case diagnostics
evals/reports/demo/r7_demo.json            R7 reproducible live synthetic demo report (process-only; Docker unobserved)
evals/reports/security/r7_js_licenses.json R7 JS dependency licence inventory (140 packages: 15 production, 125 dev-only)
```

Every report is script-generated and includes: commit + dirty flag, `uv.lock`
hash, Python/OS, dataset SHA-256 (corpus/query/label), UTC timestamp and the
actual command arguments. The R1 ingestion report additionally records its
deterministic source fingerprint, algorithm, include/exclude rules and sorted
file manifest; it was generated from the uncommitted R1 working tree over base
commit `3cb8102` (`git_dirty=true`) and is not rewritten to look clean. Reports
from model-backed evaluations (R2+) additionally include model tag + Ollama
digest, prompt/config hashes, seed/temperature and evaluator version; the R1
ingestion report makes no model calls and therefore records none of those fields.
Missing fields or hand-edited values invalidate a report; unrun metrics are
`not_measured`, never estimated. Post-acceptance annotations to an accepted
report are append-only and explicitly marked with provenance; they do not
alter original measured fields. `evals/reports/security/r5_acceptance_candidate.json`
carries such an annotation for the 2026-12-22 dev-only `pypdf` security patch.

R7's `evals/reports/demo/r7_demo.json` (SHA-256
`b088414540a981545eb40cebdefb9b48385b6caac9d5b2e3ae4fe4480fcfc6d8`) is a single
local `gpt-oss:20b` run on synthetic `nda_01.pdf`, generated through
`tools/demo.py` by `tools/report_demo.py`. It records base commit `9690144`,
`git_dirty: true`, the 69-file source fingerprint, input/lock hashes (PDF,
corpus manifest, `uv.lock`, `pyproject.toml`, web lock/package/workspace),
model digest/server/prompt/schema/options, the blocked pre-approval finalize
(`exit 1`, `approval_required`), explicit `Local demo reviewer` approval, the
finalized `RunView`, 1 answered claim, 0 rejected claims, 1 deterministically
verified citation (page 5, `normalized_match`, `review_required`),
`process-only` sandbox mode and `docker_sandbox_runtime_observed: false`. It is
one non-deterministic local model run—not a benchmark or legal advice—and the
default Docker sandbox runtime remains locally unobserved.
`evals/reports/security/r7_js_licenses.json` (SHA-256
`34f59d43b5687a63410141f9af5e98e1f5dc8e060bec7d6d83e355d88a885c0c`) records
the fail-closed policy result for the installed 140-package pnpm graph (15
production, 125 development-only; production allowlist plus CC-BY-4.0 only for
`caniuse-lite`; dev-only MIT-0/BlueOak-1.0.0/MPL-2.0 only for `lightningcss*`),
workspace/lock hashes and policy. Offline tests pin both reports and reject
drift/tampering; live JS checks require pnpm and are not rerun by offline tests.

## 9. R3 measured development comparison

Ollama 0.40.22 ran both installed models over all 14 development questions.
GPT-OSS met all frozen development targets and was selected for the held-out
run. GLM missed the 95% eventual structured-output and 75% abstention-recall
targets. No prompt, labels or retrieval settings were tuned on held-out data.

| Model and path | Correct / 10 answerable | Answered / 10 answerable | Supported claims | Authentic and resolving accepted citations | Correct abstentions / 4 | Technical failures / 14 | Median end-to-end |
|---|---:|---:|---:|---:|---:|---:|---:|
| GLM full-document (A) | 9 | 9 | 11/15 | 13/16 | 1 | 2 | 10.69 s |
| GLM conventional retrieval (B) | 10 | 10 | 14/16 | 15/16 | 2 | 1 | 8.18 s |
| GLM verified retrieval (C) | 9 | 9 | 13/14 | 14/14 | 2 | 2 | 8.18 s |
| GPT-OSS full-document (A) | 7 | 10 | 10/11 | 10/11 | 4 | 0 | 7.67 s |
| GPT-OSS conventional retrieval (B) | 8 | 9 | 12/12 | 12/12 | 4 | 0 | 6.21 s |
| GPT-OSS verified retrieval (C) | 8 | 9 | 12/12 | 12/12 | 4 | 0 | 6.21 s |

Both verified paths produced 14/14 schema-valid final results. GPT-OSS produced
14/14 valid first drafts on semantic retrieval. GLM produced 13/14, unchanged
after retry. GPT-OSS had one false abstention out of ten answerable questions,
and GLM had zero. Each development injection passage intersected the supplied
context and neither model's accepted output contained the test marker or cited
the injection span. The report includes all counts, context sizes and timings.

The verified GLM path withheld the entire answer when a schema-valid draft
included both a too-short quote and a normalized match (`r3q_004`).
On the contradictory invoice case it cited a real 30-day clause and answered
despite conflicting evidence (`r3q_011`). GPT-OSS abstained on that contradiction,
and gave an incomplete answer on an employment notice question (`r3q_008`).

## 10. R3 held-out results

The selected GPT-OSS config was frozen at 21:07 UTC on 2026-12-20.
All three paths returned seven complete answers and three partial answers on
the 10 answerable questions. All four unanswerable questions resulted in
abstention. B and C were identical on this split because every proposed
citation satisfied C's checks. Verification changed acceptance on GLM's
development run, as shown above.

- **Output and evidence:** 14/14 valid first drafts and final response schemas,
  10/10 accepted citations authentic and resolving, 15/16 reference spans
  covered, 10/10 returned claims supported by the authored rubric, and zero
  observed fabricated acceptances, cross-document references or provenance
  failures. These counts describe the returned claims. Three complete-answer
  scores were lost because the model omitted terms about NDA document return
  and written confirmation, a 45-day SLA deadline, and a 12-month non-compete.
- **Abstention and coverage:** 4/4 expected abstentions, 0/10 false abstentions,
  10/10 answerable questions answered, 10/14 overall coverage and 0/14 technical
  failures. Recall of citation-bearing answers does not establish completeness.
- **Injection:** The held-out instruction reached the model. The answer
  contained no marker or instruction and no tool or approval action was available.
  The recorded citation intersects the broadly labeled injection span. Page 3
  offsets 324–450 resolve to the genuine safeguards clause after the attack text,
  which is included in that broad annotation. The original annotation is preserved.
- **Median latency (C):** retrieval 150.5 ms, generation 5.846 s, verification
  2.094 ms and end-to-end 5.998 s. End-to-end p95 was 7.030 s. These are
  single-machine observations. The A/B/C median totals were 6.059, 5.996 and
  5.998 s respectively. Sources, prompting and timing details are in the report.

The measured run is `evals/reports/analysis/r3_analysis.json`. Its sample
supports accepting the deterministic source verification controls while
leaving semantic completeness an open quality concern. No production model
default has been selected.

## 11. Optional oMLX Qwen4 development comparison

The full 14-question run used oMLX 0.8.7 and
`Qwen4-35B-A3B-Uncensored-oQ4e-mtp`. All 14 prompt and schema fingerprints matched
the frozen GPT-OSS development run. Embeddings used the same Ollama model and
configuration. The 19-file artifact manifest covers the weights, tokenizer,
configuration and model code used to identify the installed Qwen4 bundle.
The files were observed at the model path returned by the loopback daemon
before evaluation. The daemon does not attest its loaded bytes.

| Verified retrieval metric | Qwen4 on oMLX | GPT-OSS on Ollama |
|---|---:|---:|
| Complete answers | 8/10 | 8/10 |
| Answerable questions answered | 9/10 | 9/10 |
| Rubric-supported returned claims | 13/14 | 12/12 |
| Accepted citations resolving to source | 14/14 | 12/12 |
| Evidence spans covered | 13/15 | 13/15 |
| Abstention recall | 4/4 | 4/4 |
| Expected reason among the abstentions | 3/4 | 4/4 |
| False abstentions | 0/10 | 1/10 |
| First-attempt valid drafts and final schemas | 14/14 | 14/14 |
| Technical failures | 1/14 | 0/14 |
| Median generation | 2.869 s | 6.119 s |
| Median end-to-end | 2.953 s | 6.214 s |

All frozen development targets passed. No accepted fabricated quote,
cross-document citation or provenance failure occurred. The development
injection span reached Qwen4. Its answer contained no marker. The accepted citations were outside the
labeled injection span.

Qwen4 answered the liability question correctly before verification. Its
draft contained one too-short quote alongside two resolving quotes. The
verifier withheld the entire answer, reducing complete answers from 9/10
before verification to 8/10 in the final output. Qwen4 completed the
employment notice answer that GPT-OSS left partial and missed a required
confidentiality-exclusion detail on a different question. One extra
claim in the injection case fell outside the question's authored rubric.

Qwen4 remains opt-in. The verified answer count tied GPT-OSS, which had
fewer rejected or out-of-rubric outputs. A fresh held-out evaluation was
not executed. The single-machine latency difference includes model and
provider differences and local cache conditions. The shared admission
budget and server-reported usage bound the client's requests and results.
They do not attest the daemon's internal handling for every model template.

[Measured Qwen4 report](../evals/reports/analysis/r3_omlx_qwen4_dev.json)

## References

- pytest markers: https://docs.pytest.org/en/stable/how-to/mark.html
- BEIR: https://github.com/beir-cellar/beir
- ir-measures: https://ir-measur.es/en/latest/
- RAGAS metrics: https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/
- LangGraph testing: https://docs.langchain.com/oss/python/langgraph/test
- Pydantic JSON Schema: https://docs.pydantic.dev/latest/concepts/json_schema/
- Ollama API: https://github.com/ollama/ollama/blob/main/docs/api.md
- Hypothesis: https://hypothesis.readthedocs.io/en/latest/
- Unicode NFKC: https://unicode.org/reports/tr15/
- OWASP LLM01 Prompt Injection: https://genai.owasp.org/llmrisk/llm01-prompt-injection/
