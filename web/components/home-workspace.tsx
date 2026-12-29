"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { ErrorBanner, Notice } from "@/components/error-banner";
import { RunStatusBadge, StatusBadge } from "@/components/status-badge";
import { describeError, isAbortError } from "@/lib/errors";
import { formatBytes, formatTimestamp, isDocumentId, isRunId } from "@/lib/format";
import {
  clearRecentRuns,
  getBrowserStorage,
  loadRecentRuns,
  type RecentRun,
} from "@/lib/recent-runs";
import type { DocumentSummary, HealthResponse, SandboxStatus } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export function HomeWorkspace() {
  const router = useRouter();
  const { client, configurationError } = useApi();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [sandbox, setSandbox] = useState<SandboxStatus | null>(null);
  const [sandboxLoading, setSandboxLoading] = useState(true);
  const [sandboxError, setSandboxError] = useState<string | null>(null);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [documentsLoading, setDocumentsLoading] = useState(true);
  const [documentsError, setDocumentsError] = useState<string | null>(null);
  const [documentsVersion, setDocumentsVersion] = useState(0);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploaded, setUploaded] = useState<DocumentSummary | null>(null);
  const [recentRuns, setRecentRuns] = useState<RecentRun[]>([]);
  const [runIdInput, setRunIdInput] = useState("");
  const [runInputError, setRunInputError] = useState<string | null>(null);
  const uploadFormRef = useRef<HTMLFormElement>(null);

  useEffect(() => {
    if (!client) {
      setHealthLoading(false);
      setSandboxLoading(false);
      return;
    }
    const api = client;
    const controller = new AbortController();
    let active = true;

    async function loadHealth(): Promise<void> {
      setHealthLoading(true);
      setHealthError(null);
      try {
        const result = await api.health({ signal: controller.signal });
        if (active) {
          setHealth(result);
        }
      } catch (error) {
        if (active && !isAbortError(error)) {
          setHealthError(describeError(error));
        }
      } finally {
        if (active) {
          setHealthLoading(false);
        }
      }
    }

    async function loadSandbox(): Promise<void> {
      setSandboxLoading(true);
      setSandboxError(null);
      try {
        const result = await api.sandbox({ signal: controller.signal });
        if (active) {
          setSandbox(result);
        }
      } catch (error) {
        if (active && !isAbortError(error)) {
          setSandboxError(describeError(error));
        }
      } finally {
        if (active) {
          setSandboxLoading(false);
        }
      }
    }

    void loadHealth();
    void loadSandbox();
    return () => {
      active = false;
      controller.abort();
    };
  }, [client]);

  useEffect(() => {
    if (!client) {
      setDocumentsLoading(false);
      return;
    }
    const api = client;
    const controller = new AbortController();
    let active = true;
    setDocumentsLoading(true);
    setDocumentsError(null);
    api
      .listDocuments({ signal: controller.signal })
      .then((result) => {
        if (active) {
          setDocuments(result);
        }
      })
      .catch((error: unknown) => {
        if (active && !isAbortError(error)) {
          setDocumentsError(describeError(error));
        }
      })
      .finally(() => {
        if (active) {
          setDocumentsLoading(false);
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [client, documentsVersion]);

  useEffect(() => {
    setRecentRuns(loadRecentRuns(getBrowserStorage()));
  }, []);

  async function handleUpload(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!client) {
      return;
    }
    if (!selectedFile) {
      setUploadError("Choose a PDF file first.");
      return;
    }
    setUploadBusy(true);
    setUploadError(null);
    setUploaded(null);
    try {
      const result = await client.uploadDocument(selectedFile, selectedFile.name);
      setUploaded(result);
      setSelectedFile(null);
      uploadFormRef.current?.reset();
      setDocumentsVersion((version) => version + 1);
    } catch (error) {
      setUploadError(describeError(error));
    } finally {
      setUploadBusy(false);
    }
  }

  function handleOpenRun(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const value = runIdInput.trim();
    if (!isRunId(value)) {
      setRunInputError("Enter a run ID shaped like run_ followed by 32 lowercase hex digits.");
      return;
    }
    setRunInputError(null);
    router.push(`/workflows/${value}`);
  }

  function handleClearRecent(): void {
    clearRecentRuns(getBrowserStorage());
    setRecentRuns([]);
  }

  return (
    <div className="space-y-8">
      <section>
        <h1 className="text-2xl font-semibold tracking-tight">Local review workspace</h1>
        <p className="mt-2 max-w-3xl text-sm text-slate-600">
          Upload synthetic legal PDFs, inspect source provenance, retrieve and analyse
          passages, and complete review-gated workflow runs. All processing stays on this
          machine.
        </p>
      </section>

      {configurationError ? <ErrorBanner message={configurationError} /> : null}

      <div className="grid gap-4 md:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">Local API</h2>
            {health ? <StatusBadge label="online" tone="good" /> : null}
          </div>
          {healthLoading ? <p className="mt-2 text-sm text-slate-600">Checking API…</p> : null}
          {healthError ? <div className="mt-2"><ErrorBanner message={healthError} /></div> : null}
          {health ? (
            <dl className="mt-3 space-y-1 text-sm">
              <div className="flex gap-2">
                <dt className="text-slate-500">Version</dt>
                <dd className="font-mono">{health.version}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="text-slate-500">Status</dt>
                <dd>{health.status}</dd>
              </div>
            </dl>
          ) : null}
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">PDF sandbox</h2>
            {sandbox ? (
              <StatusBadge
                label={sandbox.sandbox_ready ? "ready" : "not ready"}
                tone={sandbox.sandbox_ready ? "good" : "warn"}
              />
            ) : null}
          </div>
          {sandboxLoading ? <p className="mt-2 text-sm text-slate-600">Checking sandbox…</p> : null}
          {sandboxError ? <div className="mt-2"><ErrorBanner message={sandboxError} /></div> : null}
          {sandbox ? (
            <dl className="mt-3 space-y-1 text-sm">
              <div className="flex gap-2">
                <dt className="text-slate-500">Mode</dt>
                <dd>{sandbox.mode}</dd>
              </div>
              {sandbox.backend ? (
                <div className="flex gap-2">
                  <dt className="text-slate-500">Backend</dt>
                  <dd>{sandbox.backend}</dd>
                </div>
              ) : null}
              {sandbox.image_architecture ? (
                <div className="flex gap-2">
                  <dt className="text-slate-500">Image arch</dt>
                  <dd>{sandbox.image_architecture}</dd>
                </div>
              ) : null}
            </dl>
          ) : null}
        </section>
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="font-semibold">Upload PDF</h2>
        <p className="mt-1 text-sm text-slate-600">
          The API enforces PDF type, page and size limits. The filename is stored as
          metadata only; files are not served back as downloads.
        </p>
        <form ref={uploadFormRef} onSubmit={handleUpload} className="mt-4 space-y-3">
          <div>
            <label htmlFor="pdf-upload" className="block text-sm font-medium">
              PDF file
            </label>
            <input
              id="pdf-upload"
              type="file"
              accept="application/pdf,.pdf"
              disabled={!client || uploadBusy}
              onChange={(event) => setSelectedFile(event.target.files?.[0] ?? null)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            />
          </div>
          {uploadError ? <ErrorBanner message={uploadError} /> : null}
          {uploaded ? (
            <Notice
              message={`Uploaded ${uploaded.metadata.original_filename} (${uploaded.page_count} page(s), ${formatBytes(uploaded.metadata.file_size_bytes)}).`}
            />
          ) : null}
          {uploaded ? (
            <p className="text-sm">
              {isDocumentId(uploaded.doc_id) ? (
                <Link
                  href={`/documents/${uploaded.doc_id}`}
                  className="font-medium text-sky-700 underline"
                >
                  Open document workspace
                </Link>
              ) : (
                <span className="text-slate-500">Uploaded document ID is invalid.</span>
              )}
            </p>
          ) : null}
          <button
            type="submit"
            disabled={!client || uploadBusy || selectedFile === null}
            className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
          >
            {uploadBusy ? "Uploading…" : "Upload and ingest"}
          </button>
        </form>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Documents</h2>
          <span className="text-xs text-slate-500">{documents.length} stored locally</span>
        </div>
        {documentsLoading ? <p className="mt-3 text-sm text-slate-600">Loading documents…</p> : null}
        {documentsError ? <div className="mt-3"><ErrorBanner message={documentsError} /></div> : null}
        {!documentsLoading && !documentsError && documents.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">No documents yet. Upload a synthetic PDF to begin.</p>
        ) : null}
        <ul className="mt-4 divide-y divide-slate-100">
          {documents.map((document) => (
            <li key={document.doc_id} className="py-3">
              <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="font-medium">{document.metadata.original_filename}</p>
                  <p className="text-xs text-slate-600">
                    {document.page_count} page(s) · {formatBytes(document.metadata.file_size_bytes)} ·
                    {" "}ingested {formatTimestamp(document.ingested_at)}
                  </p>
                  <p className="mt-1 break-all font-mono text-xs text-slate-500">
                    {document.doc_id}
                  </p>
                </div>
                {isDocumentId(document.doc_id) ? (
                  <Link
                    href={`/documents/${document.doc_id}`}
                    className="text-sm font-medium text-sky-700 underline"
                  >
                    Open workspace
                  </Link>
                ) : (
                  <span className="text-sm text-slate-500">Invalid document ID</span>
                )}
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="font-semibold">Open a workflow run</h2>
        <form onSubmit={handleOpenRun} className="mt-3 flex flex-col gap-2 sm:flex-row">
          <div className="flex-1">
            <label htmlFor="run-id" className="sr-only">
              Workflow run ID
            </label>
            <input
              id="run-id"
              value={runIdInput}
              onChange={(event) => setRunIdInput(event.target.value)}
              placeholder="run_…"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium"
          >
            Open run
          </button>
        </form>
        {runInputError ? <div className="mt-2"><ErrorBanner message={runInputError} /></div> : null}

        <div className="mt-6 flex items-center justify-between">
          <h3 className="text-sm font-semibold">Recent runs on this browser</h3>
          {recentRuns.length > 0 ? (
            <button
              type="button"
              onClick={handleClearRecent}
              className="text-xs text-slate-600 underline"
            >
              Clear recent runs
            </button>
          ) : null}
        </div>
        <p className="mt-1 text-xs text-slate-500">
          Browser hints only (run ID, document ID, question and last seen status). Status is
          always refreshed from the local API when a run is opened.
        </p>
        {recentRuns.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">No recent runs recorded in this browser.</p>
        ) : (
          <ul className="mt-3 divide-y divide-slate-100">
            {recentRuns.map((run) => (
              <li key={run.runId} className="flex flex-col gap-1 py-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="text-sm">{run.question}</p>
                  <p className="text-xs text-slate-500">
                    {formatTimestamp(run.createdAt)} · <span className="font-mono">{run.runId}</span>
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <RunStatusBadge status={run.lastStatus} />
                  <Link
                    href={`/workflows/${run.runId}`}
                    className="text-sm font-medium text-sky-700 underline"
                  >
                    Open
                  </Link>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
