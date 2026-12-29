"use client";

import { useState, type FormEvent } from "react";

import { ErrorBanner } from "@/components/error-banner";
import type { ApiClient } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { formatScore } from "@/lib/format";
import type { RetrievalMethod, RetrievalResponse } from "@/lib/types";

export function RetrievalPanel({
  docId,
  client,
}: {
  docId: string;
  client: ApiClient | null;
}) {
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState("5");
  const [method, setMethod] = useState<RetrievalMethod>("semantic");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RetrievalResponse | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!client) {
      return;
    }
    const normalizedQuery = query.trim();
    if (normalizedQuery.length === 0 || normalizedQuery.length > 2000) {
      setError("Query must be non-empty and at most 2000 characters.");
      return;
    }
    const parsedTopK = Number(topK);
    if (!Number.isInteger(parsedTopK) || parsedTopK < 1 || parsedTopK > 50) {
      setError("top-k must be an integer between 1 and 50.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const response = await client.retrieve(docId, {
        query: normalizedQuery,
        top_k: parsedTopK,
        method,
      });
      setResult(response);
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <h2 className="font-semibold">Retrieve passages</h2>
      <p className="mt-1 text-sm text-slate-600">
        Retrieve ranked, document-scoped chunks. Scores are similarities or bm25-negated
        values, not probabilities.
      </p>
      <form onSubmit={handleSubmit} className="mt-4 space-y-3">
        <div>
          <label htmlFor="retrieve-query" className="block text-sm font-medium">
            Query
          </label>
          <input
            id="retrieve-query"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            maxLength={2000}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="retrieve-top-k" className="block text-sm font-medium">
              Top-k (1–50)
            </label>
            <input
              id="retrieve-top-k"
              type="number"
              min={1}
              max={50}
              step={1}
              value={topK}
              onChange={(event) => setTopK(event.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="retrieve-method" className="block text-sm font-medium">
              Method
            </label>
            <select
              id="retrieve-method"
              value={method}
              onChange={(event) => setMethod(event.target.value as RetrievalMethod)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="semantic">semantic (local embedding model required)</option>
              <option value="lexical">lexical (BM25)</option>
            </select>
          </div>
        </div>
        {error ? <ErrorBanner message={error} /> : null}
        <button
          type="submit"
          disabled={!client || busy}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Retrieving…" : "Retrieve"}
        </button>
      </form>

      {result ? (
        <div className="mt-5 space-y-3">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
            <p>
              Method: {result.method} · top-k: {result.top_k} · score kind: {result.score_kind}
              {result.embedding_model ? ` · embedding model: ${result.embedding_model}` : ""}
            </p>
            <p className="mt-1 break-all font-mono">query sha256: {result.query_sha256}</p>
            <p className="mt-1">{result.hits.length} hit(s) returned.</p>
          </div>
          {result.hits.length === 0 ? (
            <p className="text-sm text-slate-600">No passages were returned for this query.</p>
          ) : (
            <ol className="space-y-3">
              {result.hits.map((hit) => (
                <li
                  key={hit.chunk_id}
                  className="rounded-lg border border-slate-200 p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                    <span>
                      Rank {hit.rank} · page {hit.page_no} · score {formatScore(hit.score)}
                    </span>
                    <span className="font-mono break-all">{hit.chunk_id}</span>
                  </div>
                  <p className="mt-1 font-mono text-xs text-slate-500">
                    page span {hit.page_char_start}–{hit.page_char_end} · document span{" "}
                    {hit.char_start}–{hit.char_end}
                  </p>
                  <pre className="mt-2 whitespace-pre-wrap break-words rounded border border-slate-100 bg-slate-50 p-2 text-sm text-slate-900">
                    {hit.text}
                  </pre>
                </li>
              ))}
            </ol>
          )}
        </div>
      ) : null}
    </section>
  );
}
