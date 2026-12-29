# ADR-0009: R1 ingestion conventions, storage transactions and deterministic fixtures

- **Status:** Accepted (R1; user accepted R1 with final acceptance remediation R1-01–R1-03 on 2026-12-18; R1 application commit and separate approved OpenCode configuration commit created locally on 2026-12-19; targeted final read-only verification completed ACCEPT WITH MINOR NOTES; not pushed)
- **Date:** 2026-12-18

## Context

R1 introduces the first untrusted-input boundary: synthetic PDF bytes are read,
validated, parsed with `pypdfium2`, persisted in SQLite together with a stored copy
and emitted as structured JSON by `lexground ingest`. Later releases (chunking,
citation verification, retrieval) depend on stable page numbering and character
offsets. The release also requires a deterministic synthetic corpus, five
hand-authored golden PDFs and a script-generated evidence report without treating
either PDF parser as ground truth.

## Decision

### 1. Validation and error contract

Validation runs in this order in `src/lexground/pdf.py`:

1. Local path must exist (`file_not_found`).
2. Path must be a regular file and have a case-insensitive `.pdf` extension
   (`unsupported_type`).
3. Empty input (`zero_byte`).
4. Configured size cap `LEXGROUND_MAX_PDF_BYTES` (default `20 * 1024 * 1024`)
   (`oversized_file`); the read is capped at `max_bytes + 1`.
5. Content must begin at byte 0 with `%PDF-` (`unsupported_type`).
6. PDFium open/syntax failures and parse failures map to `malformed_pdf`.
7. Encrypted documents (PDFium password/security error or
   `FPDF_GetSecurityHandlerRevision >= 0`) map to `unsupported_encrypted`.
8. Zero pages or more than `LEXGROUND_MAX_PDF_PAGES` (default `300`) map to
   `malformed_pdf` or `too_many_pages`.
9. A document whose normalized page texts are all empty maps to
   `no_extractable_text`.

Storage failures map to `storage_error`; generated storage paths that fail
containment map to `path_escape`; invalid `LEXGROUND_*` configuration is reported
as `invalid_configuration` by CLI `ingest`. The CLI contract is:

| Situation | Exit | stdout | stderr |
|---|---|---|---|
| `--help`, `--version`, no command (prints help), valid `config-check` | 0 | help/version/configuration summary or ingested JSON | empty |
| `ingest` all inputs succeed | 0 | one JSON object per input | empty |
| `ingest` one or more inputs fail | 1 | one JSON object per successful input | one `{"error":{"code":"...","message":"..."}}` line per failed input |
| `ingest` invalid configuration | 2 | empty | one JSON error line with code `invalid_configuration` (no Pydantic details) |
| `config-check` invalid configuration | 2 | empty | plain-text `invalid configuration: ...` diagnostic (R0 behavior preserved) |
| argparse command/usage error (missing/unknown arguments or subcommand) | 2 | empty | argparse usage error |

`ingest` errors are single-line JSON with no traceback, absolute path, raw
configuration input or document text. `config-check` remains a developer-facing
plain-text diagnostic and may echo rejected configuration input. `file_not_found`,
`storage_error`, `no_extractable_text` and `invalid_configuration` extend the
required code list and are documented here.

Content-Type headers are not used: R1 has no HTTP surface (deferred to R6) and
local-file callers supply only bytes and an extension.

### 2. Normalization and offsets

`normalize_text` applies deterministic rules: CRLF/CR become LF; Unicode NFC;
Unicode control characters (`Cc`) other than LF become spaces; runs of other
whitespace (including tabs, NBSP and line/paragraph separators U+2028/U+2029)
collapse to one space; each line is stripped of leading and trailing horizontal
whitespace; leading and trailing blank lines are removed; only LF line breaks
inside text are preserved. Whitespace-only input becomes `""`.

- Pages are numbered from 1 and preserve PDF page order, including partially
  empty pages. An all-empty document is rejected (`no_extractable_text`).
- `IngestedDocument.text == "\n".join(page.text for page in pages)`.
- `Page.char_start` is inclusive and `Page.char_end` exclusive, both relative to
  `IngestedDocument.text`, so `text[char_start:char_end] == page.text` with
  `0 <= char_start <= char_end <= len(text)`. An empty retained page has
  `char_start == char_end`. The model validator enforces these bounds on
  construction and when loading a record from SQLite.
- Corpus manifest page spans use the same document-relative convention; manifest
  clause spans (`char_start`, `char_end`) are page-relative into the page text at
  `page_no` and end-exclusive.
- PDF metadata fields are whitespace-collapsed optional strings; `original_filename`
  is a sanitized basename used only as metadata; `file_size_bytes` is the PDF byte
  length; `parser` records `pypdfium2`, its distribution version and PDFium version.

### 3. Parsing and active content

`pypdfium2` is the only runtime PDF parser. `parse_pdf_bytes` opens the document
and reads page text via a text page; it never renders pages, initialises forms,
executes JavaScript, follows launch actions or extracts attachments. Text
extraction is tested against a PDF containing an open-action JavaScript entry and
an embedded attachment. `pypdf` is a dev-only dependency used in tests and
evaluation for independent comparison against authored expectations.

Limitations documented for R5: PDFium is native in-process code with no hard
per-parse timeout or process sandbox in R1; resource control is limited to byte
and page caps. Decompression bombs, fuzzed PDFs and parser CVE monitoring remain
R5 work.

### 4. Storage and transactional provenance

- Stored files live under `<data_dir>/documents/<sha256>.pdf`; the original
  filename is never used to build a storage path.
- `SQLiteStore` rejects a symlinked `documents` directory, resolves generated
  paths and requires them to stay under the resolved data directory
  (`path_escape`). Existing target paths are never overwritten: a matching file is
  hash-verified, a mismatching or non-regular file fails with `storage_error`.
- New files are written to a same-directory temporary file, `fsync`ed, given
  `0600` permissions and linked into place with `os.link` (no clobber). The
  temporary file is removed afterwards.
- SQLite database `<data_dir>/lexground.sqlite3` uses WAL, `foreign_keys = ON`
  per connection, `synchronous = NORMAL`, `busy_timeout = 5000`, and schema
  `user_version = 1`. `documents` and `pages` have primary keys, foreign keys
  (`ON DELETE CASCADE`), uniqueness and CHECK constraints (64-hex hash, generated
  stored filename, `doc_id = 'doc_' || sha256`, sequential page count >= 1,
  `char_end - char_start = length(text)`).
- One `BEGIN IMMEDIATE` transaction inserts the `documents` row and all `pages`
  rows. If it fails, the transaction is rolled back and a file created by this
  ingestion is removed; pre-existing files are left untouched.
- Re-ingesting identical bytes returns the stored record without inserting
  duplicate rows or replacing the stored file. A fresh store reproduces the same
  `doc_id`, hash, metadata, pages and text; `ingested_at` is generated at first
  ingestion and persisted.
- Data directory and `documents/` use `0700`; the SQLite database and stored PDFs
  use `0600`. SQLite `-wal`/`-shm` sidecars inherit directory protection.
- Cross-table invariants (for example `page_count` matching the page rows) and
  persisted `parser_name` are re-validated by the Pydantic model on load and fail
  closed with `storage_error`.

Known limitation: a process crash after the PDF link succeeds but before SQLite
commits can leave an unreferenced generated PDF in `documents/`; no data is
overwritten and a later ingest of the same bytes reuses the matching file. A
crash-recovery sweep is deferred.

### 5. Deterministic fixtures and evaluation

- `tools/pdf_writer.py` is a small deterministic ASCII single-column PDF 1.4
  writer (Type1 Helvetica, fixed geometry and metadata dates, deterministic `/ID`).
  It has no runtime dependency outside the standard library.
- `tools/gen_corpus.py --seed 42 --version corpus_v1` generates 12 PDFs
  (NDA 2, MSA 3, SaaS 3, employment 2, lease 2; 93 pages) and `manifest.json`
  under `evals/datasets/corpus_v1/`. Text, page spans and clause spans are derived
  from authored generator strings, not parser output. Seed-keyed deterministic
  choices vary parties, dates, governing law and clause options; MSA-02/MSA-03
  share non-party clause variants as twin fixtures. The `--version` value labels
  the corpus version and is recorded in the manifest. Regeneration is byte-identical.
- `tools/gen_golden.py` hand-authors five 6-page PDFs (one per contract type) with
  literal page text and clause quotes in a module separate from the corpus
  generator and writes `evals/datasets/golden/labels.json`. Labels are computed
  only from the authored strings.
- `tools/eval_ingest.py` ingests all 17 fixtures through `LexGroundService` into
  a temporary data directory, verifies manifest/label agreement, page offsets,
  clauses, metadata, SQLite provenance, idempotent re-ingestion, WAL/integrity/
  permissions and compares both `pypdfium2` and `pypdf` page text with declared
  expectations. It writes `evals/reports/ingestion/r1_ingest.json` with commit,
  dirty flag, lockfile hash, dataset hashes, parser versions, the actual
  `--corpus`/`--golden`/`--output` command, measured counts and discrepancies.
- The report's `source_fingerprint` records a deterministic SHA-256 fingerprint,
  the algorithm, sorted include/exclude rules and the complete file manifest
  (`path`, `sha256`, `size_bytes`) of evaluated R1 inputs: all
  `src/lexground/**/*.py` application/config sources, `pyproject.toml`,
  `uv.lock`, the four evaluation/fixture scripts (`tools/eval_ingest.py`,
  `tools/gen_corpus.py`, `tools/gen_golden.py`, `tools/pdf_writer.py`), and all
  files under the evaluated corpus and golden dataset directories (PDF fixtures,
  manifests and labels). Files are sorted by ascending relative POSIX path
  (repository-relative when inside the repo, otherwise absolute POSIX) and the
  fingerprint is the SHA-256 of the concatenation of
  `path.encode("utf-8") + b"\x00" + sha256(file_bytes).hexdigest().encode("ascii") + b"\n"`.
  Excluded: the generated report under `evals/reports/**`, `.git/**`, `.env`/
  `.env.*` (including `.env.example`; runtime defaults live in `config.py`),
  runtime data/caches/databases, `opencode.jsonc`/`.opencode/**`, docs, tests,
  CI workflows and other quality scripts. The report retains the truthful base
  `git_commit` HEAD and `git_dirty` status at evaluation time: the R1 report is
  generated from the uncommitted R1 working tree on top of R0 commit
  `3cb8102d0e9c1d87978cf31ecb9487ec7f02c7ee` (`git_dirty: true`). The checked-in
  report for the default run has SHA-256
  `dc19f175ac2fbf825ea2a0ee0fd5d2084e1eaf14a3dcffe2b344d562de7245cd` and source
  fingerprint `278f807e3d832c4d0dbb048eeb085f2fc268b26bbe0d1c00e8dec86f37b4f0fb`
  over 33 included files.

## Consequences

- Positive: page offsets and file/hash provenance are stable inputs for R2
  chunking; failures are structured and content-free; fixtures and goldens are
  reproducible offline; SQLite constraints catch inconsistent rows.
- Trade-offs: PDFium remains trusted native code in-process until R5 hardens the
  boundary; generated fixtures use simple single-column ASCII text and do not
  exercise ligatures, hyphenation, tables, OCR or adversarial layouts; byte-identical
  PDF output is verified only for the deterministic writer in this repository.
