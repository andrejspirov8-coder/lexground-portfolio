# ADR-0004: Deterministic citation verification and explicit abstention

- **Status:** Accepted (R0; implementation in R3)
- **Date:** 2026-12-17

## Context

LLM-generated legal findings can cite non-existent text, cite the wrong page, or quote real text while drawing a wrong conclusion. Users and reviewers need to distinguish "this quotation exists on this page of this document" from "this finding correctly characterises the passage".

## Decision

1. **The model has zero authority.** It outputs structured JSON drafts only; no tools are bound to analysis calls; document text is untrusted data.
2. **Citation validity is deterministic:** normalize quote and cited page text using documented rules (Unicode NFKC, typographic quote/dash folding, whitespace collapse, soft-hyphen removal, line-break hyphenation join; punctuation preserved), then require a contiguous match of the normalized quote on the normalized cited page/chunk. Enforce minimum length (8 words / 40 chars, configurable), forbid ellipsis stitching, flag multiple matches as `ambiguous`, and compute offsets verifier-side. Do not trust model-supplied offsets.
3. **Outcome categories:** `valid`, `page_mismatch`, `quote_not_found`, `normalization_mismatch`, `ambiguous`, `too_short`, `invalid_ref`. Same input yields same output; table-driven tests; no LLM in the verifier.
4. **Citation validity is stored and reported separately from semantic correctness.** A valid citation never raises semantic accuracy.
5. **Abstention is a first-class structured outcome:** `{abstained: true, reason_code: no_evidence | insufficient_evidence | contradictory_evidence | out_of_scope | low_confidence, answer: str, evidence: [], citations: []}`. Schema rejects citations when abstained; `answer` states what is missing. Fabricated-citation rate on abstentions is a hard gate of zero; abstention recall and false-abstention rate are measured.

## Alternatives considered

| Alternative | Assessment |
|---|---|
| LLM-as-judge for citations | Non-deterministic, cannot prove a quote exists; unsuitable as primary control |
| Fuzzy string matching for citations | Can accept paraphrases/hallucinations; rejected for validity (normalization is documented and exact; semantic evaluation handles paraphrase correctness) |
| Trust model-supplied page/offsets | Vulnerable to spoofing; verifier must locate and compute |
| Free-text "I don't know" answers | Unstructured, harder to test/report; rejected in favour of typed abstention contract |

## Consequences

- **Positive:** testable, reproducible grounding; honest failure/abstention states; clear separation of engineering vs semantic evaluation.
- **Trade-offs:** conservative matching may reject legitimate paraphrases as invalid citations (by design); normalization edge cases require careful tests.
- **Limitations:** validity says nothing about whether the finding is legally correct or complete; that remains an evaluation/human-review concern (see `docs/EVALUATION.md`).
