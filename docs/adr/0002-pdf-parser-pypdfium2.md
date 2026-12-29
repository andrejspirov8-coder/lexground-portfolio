# ADR-0002: pypdfium2 as primary PDF parser, pypdf as independent comparison

- **Status:** Accepted (R0)
- **Date:** 2026-12-17

## Context

LexGround must extract page-anchored text from synthetic text-based PDF contracts while keeping licensing compatible with a permissively licensed portfolio. The brief allowed "PyMuPDF or an appropriate licensing-compatible PDF parser".

## Decision

1. **Primary parser:** `pypdfium2` (bindings Apache-2.0 / BSD-3-Clause; bundled PDFium BSD-3-Clause) for page-by-page text extraction. It provides a fast C++ engine and page-level text access suitable for provenance.
2. **Independent comparison in tests:** `pypdf` (BSD-3-Clause) runs on the same fixtures to surface extraction differences (whitespace, ligatures, hyphenation, ordering). **Neither parser is treated as an unquestionable ground-truth oracle**: the synthetic corpus manifest declares expected page text and clause spans, and differences are investigated and documented.
3. **Reject PyMuPDF** for this repository: AGPL-3.0 or Artifex commercial licence imposes source-disclosure obligations incompatible with the intended permissive portfolio distribution unless the whole service were AGPL or a commercial licence purchased.
4. **Defer `pdfplumber`** (MIT; `pdfminer.six` MIT) until table/layout extraction is required.
5. Add both dependencies incrementally in R1 (with `pypdf` in the test/dev scope) after verifying arm64 macOS installation and licences.

## Alternatives considered

| Alternative | Assessment |
|---|---|
| PyMuPDF | High quality, but AGPL-3.0/commercial — rejected on licensing grounds |
| pypdf only | Pure Python, permissive, but slower and limited extraction quality on some PDFs; retained as comparison/oracle-challenger |
| pdfplumber | Permissive, strong geometry/table support; unnecessary for text-only v1 contracts; deferred |
| pdfminer.six | Low-level, slower; transitive of pdfplumber; not needed directly |

## Consequences

- **Positive:** permissive licensing, fast extraction, explicit cross-parser comparison tests reduce single-parser bias.
- **Trade-offs:** PDFium adds a native binary wheel; platform support must be verified on arm64 macOS in R1 (`uv lock`/install and smoke test).
- **Limitations:** neither parser promises perfect reading-order reconstruction for multi-column or scanned PDFs; those are out of scope for v1 (text-based synthetic contracts, adversarial layout at R5).
