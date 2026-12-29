import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AnalysisResultView } from "@/components/analysis-result";
import type { AnalysisResult } from "@/lib/types";

function makeResult(overrides: Partial<AnalysisResult> = {}): AnalysisResult {
  return {
    schema_version: "lexground.analysis.v1",
    doc_id: `doc_${"a".repeat(64)}`,
    question_sha256: "b".repeat(64),
    status: "answered",
    abstained: false,
    abstention_reason: null,
    answer: "The agreement requires thirty days of written notice.",
    claims: [
      {
        claim_id: "claim_1",
        text: "The agreement requires thirty days of written notice.",
        supported_by_verified_citations: true,
        citations: [
          {
            citation_id: "C1",
            status: "exact_match",
            verified: true,
            review_required: false,
            doc_id: `doc_${"a".repeat(64)}`,
            chunk_id: `chunk_${"c".repeat(64)}`,
            page_no: 1,
            quote: "thirty days of written notice",
            verified_doc_id: `doc_${"a".repeat(64)}`,
            match_method: "exact",
            page_char_start: 10,
            page_char_end: 38,
            char_start: 10,
            char_end: 38,
            matched_text: "thirty days of written notice",
            normalized_quote_sha256: "d".repeat(64),
            detail_code: "exact_match",
            found_pages: [1],
            candidate_spans: [],
          },
        ],
      },
    ],
    verified_citations: [],
    verification_results: [],
    rejected_claims: [],
    error_code: null,
    error_message: null,
    generation: {
      status: "succeeded",
      model: "fake-model",
      model_digest: null,
      server_version: null,
      model_digest_kind: null,
      descriptor_sha256: null,
      context_length: null,
      capabilities: [],
      options: {
        temperature: 0,
        seed: 0,
        max_predict: 512,
        num_ctx: 8192,
        stream: false,
        think: false,
      },
      prompt_version: "v1",
      prompt_sha256: "e".repeat(64),
      schema_sha256: "f".repeat(64),
      attempts: [],
      parsing_failures: 0,
      generation_seconds: 0.1,
      eval_count: null,
      prompt_eval_count: null,
      done_reason: null,
      failure_stage: null,
      failure_code: null,
    },
    retrieval: {
      method: "lexical",
      top_k: 5,
      query_sha256: "1".repeat(64),
      score_kind: "bm25_negated",
      returned_hits: 1,
      evidence_included: 1,
      evidence_omitted: 0,
      budget_chars: 8000,
      used_chars: 30,
      remaining_chars: 7970,
      evidence: [],
      omitted: [],
    },
    verification: {
      total_citations: 1,
      verified_citations: 1,
      review_required: 0,
      status_counts: { exact_match: 1 },
    },
    timing: {
      retrieval_seconds: 0.01,
      generation_seconds: 0.1,
      verification_seconds: 0.01,
      total_seconds: 0.12,
    },
    analyzed_at: "2026-12-25T12:00:00Z",
    ...overrides,
  };
}

describe("AnalysisResultView", () => {
  it("renders document and model text as plain text, never as HTML", () => {
    const hostile = '<img src="x" onerror="alert(1)"><script>alert(2)</script>';
    const result = makeResult({
      answer: hostile,
      claims: [
        {
          claim_id: "claim_1",
          text: hostile,
          supported_by_verified_citations: true,
          citations: [
            {
              ...makeResult().claims[0].citations[0],
              quote: hostile,
              matched_text: hostile,
            },
          ],
        },
      ],
    });
    const { container } = render(<AnalysisResultView result={result} />);
    expect(container.textContent).toContain(hostile);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });

  it("shows abstention and technical failure states distinctly", () => {
    const { container, rerender } = render(
      <AnalysisResultView
        result={makeResult({
          status: "abstained",
          abstained: true,
          abstention_reason: "insufficient_evidence",
          answer: "The document does not contain enough evidence.",
          claims: [],
        })}
      />,
    );
    expect(container.textContent).toContain("Abstained");
    expect(container.textContent).toContain("insufficient_evidence");

    rerender(
      <AnalysisResultView
        result={makeResult({
          status: "generation_failed",
          abstained: false,
          answer: null,
          claims: [],
          error_code: "generation_timeout",
          error_message: "Generation timed out.",
        })}
      />,
    );
    expect(container.textContent).toContain("Generation failed");
    expect(container.textContent).toContain("generation_timeout");
  });
});
