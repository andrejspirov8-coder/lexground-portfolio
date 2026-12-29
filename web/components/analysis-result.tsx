import { AnalysisStatusBadge, StatusBadge } from "@/components/status-badge";
import { formatOptionalNumber, formatTimestamp } from "@/lib/format";
import type {
  AnalysisResult,
  VerifiedCitation,
  VerifiedClaim,
} from "@/lib/types";

function CitationCard({ citation }: { citation: VerifiedCitation }) {
  const tone = citation.verified ? "good" : citation.review_required ? "warn" : "bad";
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs font-semibold">{citation.citation_id}</span>
        <StatusBadge label={citation.status.replaceAll("_", " ")} tone={tone} />
        {citation.review_required ? <StatusBadge label="review required" tone="warn" /> : null}
      </div>
      <dl className="mt-2 grid gap-x-4 gap-y-1 text-xs text-slate-700 sm:grid-cols-2">
        <div>
          <dt className="inline text-slate-500">Page: </dt>
          <dd className="inline">{citation.page_no}</dd>
        </div>
        <div>
          <dt className="inline text-slate-500">Detail code: </dt>
          <dd className="inline font-mono">{citation.detail_code}</dd>
        </div>
        {citation.match_method ? (
          <div>
            <dt className="inline text-slate-500">Match method: </dt>
            <dd className="inline">{citation.match_method}</dd>
          </div>
        ) : null}
        {citation.page_char_start !== null && citation.page_char_end !== null ? (
          <div>
            <dt className="inline text-slate-500">Page span: </dt>
            <dd className="inline font-mono">
              {citation.page_char_start}–{citation.page_char_end}
            </dd>
          </div>
        ) : null}
        {citation.found_pages.length > 0 ? (
          <div>
            <dt className="inline text-slate-500">Found pages: </dt>
            <dd className="inline">{citation.found_pages.join(", ")}</dd>
          </div>
        ) : null}
      </dl>
      <div className="mt-2">
        <p className="text-xs font-medium text-slate-500">Proposed quote</p>
        <pre className="mt-1 whitespace-pre-wrap break-words rounded border border-slate-200 bg-white p-2 text-xs text-slate-800">
          {citation.quote}
        </pre>
      </div>
      {citation.matched_text !== null ? (
        <div className="mt-2">
          <p className="text-xs font-medium text-slate-500">Matched source text</p>
          <pre className="mt-1 whitespace-pre-wrap break-words rounded border border-slate-200 bg-white p-2 text-xs text-slate-800">
            {citation.matched_text}
          </pre>
        </div>
      ) : null}
    </div>
  );
}

function ClaimCard({
  claim,
  rejected = false,
}: {
  claim: VerifiedClaim;
  rejected?: boolean;
}) {
  return (
    <article className="rounded-lg border border-slate-200 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs font-semibold">{claim.claim_id}</span>
        <StatusBadge
          label={rejected ? "rejected claim" : claim.supported_by_verified_citations ? "supported" : "unsupported"}
          tone={rejected ? "bad" : claim.supported_by_verified_citations ? "good" : "bad"}
        />
      </div>
      <pre className="mt-2 whitespace-pre-wrap break-words text-sm text-slate-900">
        {claim.text}
      </pre>
      <div className="mt-3 space-y-2">
        {claim.citations.map((citation) => (
          <CitationCard key={citation.citation_id} citation={citation} />
        ))}
      </div>
    </article>
  );
}

export function AnalysisResultView({ result }: { result: AnalysisResult }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <AnalysisStatusBadge status={result.status} />
        <span className="text-xs text-slate-500">
          analysed {formatTimestamp(result.analyzed_at)}
        </span>
      </div>

      {result.status === "answered" ? (
        <>
          <section>
            <h3 className="text-sm font-semibold">Answer</h3>
            <pre className="mt-1 whitespace-pre-wrap break-words rounded-lg border border-slate-200 bg-white p-3 text-sm">
              {result.answer ?? ""}
            </pre>
          </section>
          <section className="space-y-3">
            <h3 className="text-sm font-semibold">Claims and citations</h3>
            {result.claims.map((claim) => (
              <ClaimCard key={claim.claim_id} claim={claim} />
            ))}
          </section>
        </>
      ) : null}

      {result.status === "abstained" ? (
        <section className="rounded-lg border border-amber-200 bg-amber-50 p-4">
          <h3 className="text-sm font-semibold text-amber-900">Abstained</h3>
          <p className="mt-1 text-xs text-amber-900">
            Reason: <span className="font-mono">{result.abstention_reason ?? "unspecified"}</span>
          </p>
          <pre className="mt-2 whitespace-pre-wrap break-words text-sm text-amber-950">
            {result.answer ?? ""}
          </pre>
          <p className="mt-2 text-xs text-amber-900">
            No supported answer was produced. Do not treat abstention as a finding.
          </p>
        </section>
      ) : null}

      {result.status === "generation_failed" ? (
        <section className="rounded-lg border border-red-200 bg-red-50 p-4">
          <h3 className="text-sm font-semibold text-red-900">Generation failed</h3>
          <p className="mt-1 text-xs text-red-800">
            {result.error_code ?? "unknown_error"} — {result.error_message ?? "No message."}
          </p>
        </section>
      ) : null}

      {result.status === "verification_failed" ? (
        <section className="space-y-3 rounded-lg border border-red-200 bg-red-50 p-4">
          <div>
            <h3 className="text-sm font-semibold text-red-900">Citation verification failed</h3>
            <p className="mt-1 text-xs text-red-800">
              No answer was released because not all proposed citations passed deterministic
              verification.
            </p>
          </div>
          {result.rejected_claims.map((claim) => (
            <ClaimCard key={claim.claim_id} claim={claim} rejected />
          ))}
          {result.rejected_claims.length === 0 && result.verification_results.length > 0 ? (
            <div className="space-y-2">
              {result.verification_results.map((citation) => (
                <CitationCard key={`verification-${citation.citation_id}`} citation={citation} />
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      <section className="rounded-lg border border-slate-200 bg-slate-50 p-3">
        <h3 className="text-sm font-semibold">Verification summary</h3>
        <p className="mt-1 text-xs text-slate-700">
          Total citations: {result.verification.total_citations} · verified:{" "}
          {result.verification.verified_citations} · review required:{" "}
          {result.verification.review_required}
        </p>
        {Object.keys(result.verification.status_counts).length > 0 ? (
          <p className="mt-1 text-xs text-slate-600">
            {Object.entries(result.verification.status_counts)
              .map(([status, count]) => `${status}: ${count}`)
              .join(" · ")}
          </p>
        ) : null}
      </section>

      <details className="rounded-lg border border-slate-200 bg-white p-3 text-xs text-slate-700">
        <summary className="cursor-pointer font-medium text-slate-800">Run metadata</summary>
        <dl className="mt-2 grid gap-x-4 gap-y-1 sm:grid-cols-2">
          <div className="break-all">
            <dt className="text-slate-500">Document ID</dt>
            <dd className="font-mono">{result.doc_id}</dd>
          </div>
          <div className="break-all">
            <dt className="text-slate-500">Question SHA-256</dt>
            <dd className="font-mono">{result.question_sha256}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Retrieval</dt>
            <dd>
              {result.retrieval.method} · top_k {result.retrieval.top_k} · evidence{" "}
              {result.retrieval.evidence_included} included / {result.retrieval.evidence_omitted} omitted
            </dd>
          </div>
          <div>
            <dt className="text-slate-500">Generation</dt>
            <dd>
              {result.generation.status} · {result.generation.model ?? "no model"}
              {result.generation.failure_code ? ` · ${result.generation.failure_code}` : ""}
            </dd>
          </div>
          <div>
            <dt className="text-slate-500">Timing</dt>
            <dd>
              total {formatOptionalNumber(result.timing.total_seconds)}s · retrieval{" "}
              {formatOptionalNumber(result.timing.retrieval_seconds)}s · generation{" "}
              {formatOptionalNumber(result.timing.generation_seconds)}s · verification{" "}
              {formatOptionalNumber(result.timing.verification_seconds)}s
            </dd>
          </div>
        </dl>
      </details>
    </div>
  );
}
