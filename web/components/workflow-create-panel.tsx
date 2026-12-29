"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { ErrorBanner } from "@/components/error-banner";
import type { ApiClient } from "@/lib/api-client";
import { describeError } from "@/lib/errors";
import { getBrowserStorage, rememberRecentRun } from "@/lib/recent-runs";
import type { RetrievalMethod, WorkflowCreateRequest } from "@/lib/types";

export function WorkflowCreatePanel({
  docId,
  client,
}: {
  docId: string;
  client: ApiClient | null;
}) {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [method, setMethod] = useState<"default" | RetrievalMethod>("default");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!client) {
      return;
    }
    const normalizedQuestion = question.trim();
    if (normalizedQuestion.length === 0 || normalizedQuestion.length > 2000) {
      setError("Question must be non-empty and at most 2000 characters.");
      return;
    }
    const payload: WorkflowCreateRequest = {
      doc_id: docId,
      question: normalizedQuestion,
    };
    if (method !== "default") {
      payload.method = method;
    }
    setBusy(true);
    setError(null);
    try {
      const created = await client.createWorkflow(payload);
      rememberRecentRun(getBrowserStorage(), {
        runId: created.run_id,
        docId,
        question: normalizedQuestion,
        createdAt: created.created_at,
        lastStatus: created.status,
      });
      router.push(`/workflows/${created.run_id}`);
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <h2 className="font-semibold">Create reviewed workflow run</h2>
      <p className="mt-1 text-sm text-slate-600">
        The API persists a queued run, starts one managed background analysis task and
        returns <span className="font-mono">202</span>. Polling continues on the run page;
        review approval and finalization are separate explicit actions. One active run is
        allowed per local API process.
      </p>
      <form onSubmit={handleSubmit} className="mt-4 space-y-3">
        <div>
          <label htmlFor="workflow-question" className="block text-sm font-medium">
            Question
          </label>
          <textarea
            id="workflow-question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            rows={2}
            maxLength={2000}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label htmlFor="workflow-method" className="block text-sm font-medium">
            Retrieval method
          </label>
          <select
            id="workflow-method"
            value={method}
            onChange={(event) =>
              setMethod(event.target.value as "default" | RetrievalMethod)
            }
            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm sm:w-1/2"
          >
            <option value="default">server default</option>
            <option value="lexical">lexical</option>
            <option value="semantic">semantic</option>
          </select>
        </div>
        {error ? <ErrorBanner message={error} /> : null}
        <button
          type="submit"
          disabled={!client || busy}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Starting run…" : "Create workflow run"}
        </button>
      </form>
    </section>
  );
}
