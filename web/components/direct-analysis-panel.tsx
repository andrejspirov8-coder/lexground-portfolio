"use client";

import { useState, type FormEvent } from "react";

import { AnalysisResultView } from "@/components/analysis-result";
import { ErrorBanner } from "@/components/error-banner";
import type { ApiClient } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import type { AnalysisResult, AnalyzeRequest, RetrievalMethod } from "@/lib/types";

interface OptionalNumber {
  value?: number;
  error?: string;
}

function parseOptionalNumber(
  label: string,
  raw: string,
  bounds: { integer?: boolean; min?: number; max?: number } = {},
): OptionalNumber {
  const trimmed = raw.trim();
  if (trimmed.length === 0) {
    return {};
  }
  const value = Number(trimmed);
  if (!Number.isFinite(value)) {
    return { error: `${label} must be a number.` };
  }
  if (bounds.integer === true && !Number.isInteger(value)) {
    return { error: `${label} must be an integer.` };
  }
  if (bounds.min !== undefined && value < bounds.min) {
    return { error: `${label} must be at least ${bounds.min}.` };
  }
  if (bounds.max !== undefined && value > bounds.max) {
    return { error: `${label} must be at most ${bounds.max}.` };
  }
  return { value };
}

export function DirectAnalysisPanel({
  docId,
  client,
}: {
  docId: string;
  client: ApiClient | null;
}) {
  const [question, setQuestion] = useState("");
  const [method, setMethod] = useState<"default" | RetrievalMethod>("default");
  const [topK, setTopK] = useState("");
  const [maxContextChars, setMaxContextChars] = useState("");
  const [maxPromptChars, setMaxPromptChars] = useState("");
  const [temperature, setTemperature] = useState("");
  const [seed, setSeed] = useState("");
  const [maxPredict, setMaxPredict] = useState("");
  const [numCtx, setNumCtx] = useState("");
  const [maxRetries, setMaxRetries] = useState("");
  const [timeoutSeconds, setTimeoutSeconds] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnalysisResult | null>(null);

  function buildPayload(): AnalyzeRequest | string {
    const normalizedQuestion = question.trim();
    if (normalizedQuestion.length === 0 || normalizedQuestion.length > 2000) {
      return "Question must be non-empty and at most 2000 characters.";
    }
    const payload: AnalyzeRequest = { question: normalizedQuestion };
    if (method !== "default") {
      payload.method = method;
    }
    const parsedTopK = parseOptionalNumber("top-k", topK, {
      integer: true,
      min: 1,
      max: 50,
    });
    const parsedContext = parseOptionalNumber("max context chars", maxContextChars, {
      integer: true,
      min: 100,
      max: 100000,
    });
    const parsedPrompt = parseOptionalNumber("max prompt chars", maxPromptChars, {
      integer: true,
      min: 1000,
      max: 100000,
    });
    const parsedTemperature = parseOptionalNumber("temperature", temperature, {
      min: 0,
      max: 2,
    });
    const parsedSeed = parseOptionalNumber("seed", seed, {
      integer: true,
      min: 0,
      max: 2147483647,
    });
    const parsedMaxPredict = parseOptionalNumber("max predict", maxPredict, {
      integer: true,
      min: 1,
      max: 4096,
    });
    const parsedNumCtx = parseOptionalNumber("num ctx", numCtx, {
      integer: true,
      min: 512,
      max: 131072,
    });
    const parsedRetries = parseOptionalNumber("max retries", maxRetries, {
      integer: true,
      min: 0,
      max: 3,
    });
    const parsedTimeout = parseOptionalNumber("timeout seconds", timeoutSeconds, {
      min: 0.001,
      max: 300,
    });
    const parsedFields: OptionalNumber[] = [
      parsedTopK,
      parsedContext,
      parsedPrompt,
      parsedTemperature,
      parsedSeed,
      parsedMaxPredict,
      parsedNumCtx,
      parsedRetries,
      parsedTimeout,
    ];
    for (const parsed of parsedFields) {
      if (parsed.error) {
        return parsed.error;
      }
    }
    if (parsedTopK.value !== undefined) payload.top_k = parsedTopK.value;
    if (parsedContext.value !== undefined) payload.max_context_chars = parsedContext.value;
    if (parsedPrompt.value !== undefined) payload.max_prompt_chars = parsedPrompt.value;
    if (parsedTemperature.value !== undefined) payload.temperature = parsedTemperature.value;
    if (parsedSeed.value !== undefined) payload.seed = parsedSeed.value;
    if (parsedMaxPredict.value !== undefined) payload.max_predict = parsedMaxPredict.value;
    if (parsedNumCtx.value !== undefined) payload.num_ctx = parsedNumCtx.value;
    if (parsedRetries.value !== undefined) payload.max_retries = parsedRetries.value;
    if (parsedTimeout.value !== undefined) payload.timeout_seconds = parsedTimeout.value;
    return payload;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!client) {
      return;
    }
    const payload = buildPayload();
    if (typeof payload === "string") {
      setError(payload);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const response = await client.analyze(docId, payload);
      setResult(response);
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <h2 className="font-semibold">Direct analysis (one-off)</h2>
      <p className="mt-1 text-sm text-slate-600">
        Runs bounded, source-grounded analysis once. It is not persisted as a workflow run
        and cannot be reviewed or finalized here; use a workflow run for approval-gated
        work below. Structured outcomes (including abstention and failures) return from
        the API and are shown as their status.
      </p>
      <form onSubmit={handleSubmit} className="mt-4 space-y-3">
        <div>
          <label htmlFor="direct-question" className="block text-sm font-medium">
            Question
          </label>
          <textarea
            id="direct-question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            rows={2}
            maxLength={2000}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="direct-method" className="block text-sm font-medium">
              Retrieval method
            </label>
            <select
              id="direct-method"
              value={method}
              onChange={(event) =>
                setMethod(event.target.value as "default" | RetrievalMethod)
              }
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="default">server default</option>
              <option value="lexical">lexical</option>
              <option value="semantic">semantic</option>
            </select>
          </div>
          <div>
            <label htmlFor="direct-top-k" className="block text-sm font-medium">
              Top-k (optional, 1–50)
            </label>
            <input
              id="direct-top-k"
              type="number"
              min={1}
              max={50}
              value={topK}
              onChange={(event) => setTopK(event.target.value)}
              placeholder="server default"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>

        <details className="rounded-lg border border-slate-200 p-3">
          <summary className="cursor-pointer text-sm font-medium">Advanced options</summary>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="direct-max-context" className="block text-xs font-medium">
                Max context chars
              </label>
              <input
                id="direct-max-context"
                type="number"
                value={maxContextChars}
                onChange={(event) => setMaxContextChars(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="direct-max-prompt" className="block text-xs font-medium">
                Max prompt chars
              </label>
              <input
                id="direct-max-prompt"
                type="number"
                value={maxPromptChars}
                onChange={(event) => setMaxPromptChars(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="direct-temperature" className="block text-xs font-medium">
                Temperature
              </label>
              <input
                id="direct-temperature"
                type="number"
                step="0.1"
                value={temperature}
                onChange={(event) => setTemperature(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="direct-seed" className="block text-xs font-medium">
                Seed
              </label>
              <input
                id="direct-seed"
                type="number"
                value={seed}
                onChange={(event) => setSeed(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="direct-max-predict" className="block text-xs font-medium">
                Max predict
              </label>
              <input
                id="direct-max-predict"
                type="number"
                value={maxPredict}
                onChange={(event) => setMaxPredict(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="direct-num-ctx" className="block text-xs font-medium">
                Context window
              </label>
              <input
                id="direct-num-ctx"
                type="number"
                value={numCtx}
                onChange={(event) => setNumCtx(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="direct-max-retries" className="block text-xs font-medium">
                Max retries
              </label>
              <input
                id="direct-max-retries"
                type="number"
                min={0}
                max={3}
                value={maxRetries}
                onChange={(event) => setMaxRetries(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="direct-timeout" className="block text-xs font-medium">
                Timeout seconds
              </label>
              <input
                id="direct-timeout"
                type="number"
                step="0.1"
                value={timeoutSeconds}
                onChange={(event) => setTimeoutSeconds(event.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
          </div>
        </details>

        {error ? <ErrorBanner message={error} /> : null}
        <button
          type="submit"
          disabled={!client || busy}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Analysing…" : "Run one-off analysis"}
        </button>
      </form>

      {result ? (
        <div className="mt-5">
          <AnalysisResultView result={result} />
        </div>
      ) : null}
    </section>
  );
}
