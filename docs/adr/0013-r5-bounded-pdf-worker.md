# ADR-0013 — Bounded PDF parsing in a child process

**Status** · Accepted locally as part of the first R5 hardening pass.

## Decisions

- The ingestion service still validates the local file and reads a bounded PDF
  byte stream. It passes those bytes to a trusted Python entry point over
  stdin. The child receives the page limit, a private temporary directory,
  and a minimal environment. The parent passes no document or database paths.
- PDFium still performs text-only extraction with the existing normalization
  and parser provenance. The parent accepts a validated JSON result before
  it builds the document or calls SQLite. Existing parser error codes remain
  stable. The parent uses fixed messages for worker-reported errors.
- The worker deadline is measured with a monotonic clock and defaults to
  10 seconds. `LEXGROUND_PDF_PARSE_TIMEOUT_SECONDS` allows positive values
  up to 60 seconds. The parent accepts at most 8 MiB of stdout and discards stderr.
  Timeout, oversized output and worker failure return separate structured
  errors. The parent terminates incomplete work and reaps the child.
- The worker runs under the same operating system account. The output cap
  bounds what the parent consumes. It does not impose a separate memory
  ceiling on PDFium or provide operating-system access controls. The parent
  still imports the parser package. PDF processing of input bytes happens in
  the worker during ingestion.

## Evidence

Subprocess tests cover timeout with an open or closed pipe, worker failure,
invalid or oversized output, environment isolation and successful retry.
Workflow tests use separate processes to stop a run during analysis and after
a durable review decision. A competing command is blocked while the review
lock is held. The same approval is recovered and the ledger contains one
entry. Existing R4 approval behavior is unchanged.

This pass leaves OS-enforced sandboxing, automated CI dependency auditing
and the rest of the R5 threat-model checklist open.
