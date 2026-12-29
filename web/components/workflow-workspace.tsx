"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { AnalysisResultView } from "@/components/analysis-result";
import { ErrorBanner, Notice } from "@/components/error-banner";
import { RunStatusBadge } from "@/components/status-badge";
import { describeError, isAbortError } from "@/lib/errors";
import { formatTimestamp, isDocumentId, isRunId } from "@/lib/format";
import { getBrowserStorage, updateRecentRunStatus } from "@/lib/recent-runs";
import type { ReviewRequest, RunView } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { pollWorkflowRun } from "@/lib/workflow-poll";
import {
  buildReviewRequest,
  canFinalizeRun,
  canReviewRun,
  type ReviewDecision,
} from "@/lib/workflow-state";

function recordStatusHint(run: RunView): void {
  updateRecentRunStatus(getBrowserStorage(), run.run_id, run.status);
}

export function WorkflowWorkspace({ runId }: { runId: string }) {
  const { client, configurationError } = useApi();
  const [run, setRun] = useState<RunView | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [reviewer, setReviewer] = useState("");
  const [decision, setDecision] = useState<ReviewDecision>("approve");
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [finalizeBusy, setFinalizeBusy] = useState(false);
  const [finalizeError, setFinalizeError] = useState<string | null>(null);
  const validRunId = isRunId(runId);

  useEffect(() => {
    if (!client || !validRunId) {
      setLoading(false);
      return;
    }
    const api = client;
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setLoadError(null);
    pollWorkflowRun(api.getWorkflow, runId, {
      signal: controller.signal,
      intervalMs: 1000,
      onUpdate: (updated) => {
        if (!active) {
          return;
        }
        setRun(updated);
        setLoading(false);
        recordStatusHint(updated);
      },
    })
      .catch((caught: unknown) => {
        if (!active || isAbortError(caught)) {
          return;
        }
        setLoadError(describeError(caught));
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [client, runId, validRunId, refreshVersion]);

  async function handleReview(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!client || !run) {
      return;
    }
    let payload: ReviewRequest;
    try {
      payload = buildReviewRequest(run, reviewer, decision);
    } catch (caught) {
      setReviewError(caught instanceof Error ? caught.message : "Review input is invalid.");
      return;
    }
    setReviewBusy(true);
    setReviewError(null);
    try {
      const updated = await client.reviewWorkflow(run.run_id, payload);
      setRun(updated);
      recordStatusHint(updated);
      setReviewer("");
    } catch (caught) {
      setReviewError(describeError(caught));
    } finally {
      setReviewBusy(false);
    }
  }

  async function handleFinalize(): Promise<void> {
    if (!client || !run || !canFinalizeRun(run)) {
      return;
    }
    setFinalizeBusy(true);
    setFinalizeError(null);
    try {
      const updated = await client.finalizeWorkflow(run.run_id);
      setRun(updated);
      recordStatusHint(updated);
    } catch (caught) {
      setFinalizeError(describeError(caught));
    } finally {
      setFinalizeBusy(false);
    }
  }

  if (!validRunId) {
    return (
      <div className="space-y-4">
        <ErrorBanner message="Workflow run identifier is invalid." />
        <Link href="/" className="text-sm text-sky-700 underline">
          Back to home
        </Link>
      </div>
    );
  }

  if (configurationError) {
    return (
      <div className="space-y-4">
        <ErrorBanner message={configurationError} />
        <Link href="/" className="text-sm text-sky-700 underline">
          Back to home
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link href="/" className="text-sm text-sky-700 underline">
          ← Back to documents
        </Link>
        <button
          type="button"
          onClick={() => setRefreshVersion((version) => version + 1)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
        >
          Refresh run
        </button>
      </div>

      {loading && !run ? <p className="text-sm text-slate-600">Loading workflow run…</p> : null}
      {loadError ? (
        <ErrorBanner
          message={`${loadError} Use Refresh run to try again; persisted state is unchanged.`}
        />
      ) : null}

      {run ? (
        <>
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <h1 className="text-2xl font-semibold tracking-tight">Workflow run</h1>
                <p className="mt-1 break-all font-mono text-xs text-slate-500">
                  {run.run_id}
                </p>
              </div>
              <RunStatusBadge status={run.status} />
            </div>

            <dl className="mt-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-slate-500">Method</dt>
                <dd>{run.method}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Created</dt>
                <dd>{formatTimestamp(run.created_at)}</dd>
              </div>
              <div className="break-all sm:col-span-2">
                <dt className="text-slate-500">Document</dt>
                <dd>
                  {isDocumentId(run.doc_id) ? (
                    <Link
                      href={`/documents/${run.doc_id}`}
                      className="font-mono text-xs text-sky-700 underline"
                    >
                      {run.doc_id}
                    </Link>
                  ) : (
                    <span className="font-mono text-xs">{run.doc_id}</span>
                  )}
                </dd>
              </div>
              <div className="break-all sm:col-span-2">
                <dt className="text-slate-500">Question SHA-256</dt>
                <dd className="font-mono text-xs">{run.question_sha256}</dd>
              </div>
              {run.draft_sha256 ? (
                <div className="break-all sm:col-span-2">
                  <dt className="text-slate-500">Draft SHA-256</dt>
                  <dd className="font-mono text-xs">{run.draft_sha256}</dd>
                </div>
              ) : null}
              {run.error_code ? (
                <div>
                  <dt className="text-slate-500">Error code</dt>
                  <dd className="font-mono text-xs">{run.error_code}</dd>
                </div>
              ) : null}
              {run.finalized_at ? (
                <div>
                  <dt className="text-slate-500">Finalized</dt>
                  <dd>{formatTimestamp(run.finalized_at)}</dd>
                </div>
              ) : null}
            </dl>

            {run.status === "queued" || run.status === "analyzing" ? (
              <p className="mt-3 text-sm text-slate-600" role="status">
                Analysis is {run.status} in the local API process. This page polls until
                review or a terminal state.
              </p>
            ) : null}
            {run.status === "abstained" ? (
              <div className="mt-3">
                <Notice message="This run abstained. No approval or finalization is available." />
              </div>
            ) : null}
            {run.status === "failed" ? (
              <div className="mt-3">
                <Notice message="This run failed and cannot be approved or finalized." />
              </div>
            ) : null}
            {run.status === "rejected" ? (
              <div className="mt-3">
                <Notice message="This run was rejected. No finalization is possible." />
              </div>
            ) : null}
            {run.status === "finalized" && run.finalized_at ? (
              <div className="mt-3">
                <Notice
                  message={`This run was finalized at ${formatTimestamp(run.finalized_at)}.`}
                />
              </div>
            ) : null}
          </section>

          {run.status === "needs_review" ? (
            <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-5 shadow-sm">
              <h2 className="font-semibold">Human review required</h2>
              <p className="mt-1 text-sm text-slate-700">
                Review the analysis and citations below, then approve or reject the exact
                draft fingerprint. Approval does not finalize the report automatically.
              </p>
              {canReviewRun(run) ? (
                <form onSubmit={handleReview} className="mt-4 space-y-3">
                  <div>
                    <label htmlFor="reviewer" className="block text-sm font-medium">
                      Reviewer name (1–100 characters)
                    </label>
                    <input
                      id="reviewer"
                      value={reviewer}
                      onChange={(event) => setReviewer(event.target.value)}
                      maxLength={100}
                      className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                    />
                  </div>
                  <fieldset>
                    <legend className="text-sm font-medium">Decision</legend>
                    <div className="mt-2 flex gap-4 text-sm">
                      <label className="flex items-center gap-2">
                        <input
                          type="radio"
                          name="decision"
                          value="approve"
                          checked={decision === "approve"}
                          onChange={() => setDecision("approve")}
                        />
                        Approve
                      </label>
                      <label className="flex items-center gap-2">
                        <input
                          type="radio"
                          name="decision"
                          value="reject"
                          checked={decision === "reject"}
                          onChange={() => setDecision("reject")}
                        />
                        Reject
                      </label>
                    </div>
                  </fieldset>
                  <div>
                    <p className="text-sm font-medium">Bound draft SHA-256</p>
                    <code className="mt-1 block break-all rounded bg-white p-2 text-xs">
                      {run.draft_sha256}
                    </code>
                    <p className="mt-1 text-xs text-slate-600">
                      This fingerprint is read-only in the browser and is sent unchanged
                      with your decision.
                    </p>
                  </div>
                  {reviewError ? <ErrorBanner message={reviewError} /> : null}
                  <button
                    type="submit"
                    disabled={!client || reviewBusy}
                    className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {reviewBusy
                      ? "Recording decision…"
                      : decision === "approve"
                        ? "Record approval"
                        : "Record rejection"}
                  </button>
                </form>
              ) : (
                <div className="mt-3">
                  <ErrorBanner message="This run is marked needs_review but has no valid draft fingerprint; review is unavailable. Refresh the run." />
                </div>
              )}
            </section>
          ) : null}

          {run.status === "approved" ? (
            <section className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-5 shadow-sm">
              <h2 className="font-semibold">Finalize approved report</h2>
              <p className="mt-1 text-sm text-slate-700">
                The draft is approved. Finalize only when you are ready to mark this run
                final; this action is explicit and not automatic.
              </p>
              {finalizeError ? (
                <div className="mt-3">
                  <ErrorBanner message={finalizeError} />
                </div>
              ) : null}
              <button
                type="button"
                disabled={!client || finalizeBusy}
                onClick={() => void handleFinalize()}
                className="mt-4 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                {finalizeBusy ? "Finalizing…" : "Finalize report"}
              </button>
            </section>
          ) : null}

          {run.review ? (
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="font-semibold">Recorded review decision</h2>
              <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
                <div>
                  <dt className="text-slate-500">Reviewer</dt>
                  <dd>{run.review.reviewer}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Decision</dt>
                  <dd>{run.review.decision}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Decided</dt>
                  <dd>{formatTimestamp(run.review.decided_at)}</dd>
                </div>
                <div className="break-all sm:col-span-2">
                  <dt className="text-slate-500">Draft SHA-256</dt>
                  <dd className="font-mono text-xs">{run.review.draft_sha256}</dd>
                </div>
              </dl>
            </section>
          ) : null}

          {run.analysis ? (
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="font-semibold">Analysis and citations</h2>
              <div className="mt-3">
                <AnalysisResultView result={run.analysis} />
              </div>
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
