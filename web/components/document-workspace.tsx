"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { DirectAnalysisPanel } from "@/components/direct-analysis-panel";
import { ErrorBanner } from "@/components/error-banner";
import { RetrievalPanel } from "@/components/retrieval-panel";
import { IndexStatusBadge } from "@/components/status-badge";
import { WorkflowCreatePanel } from "@/components/workflow-create-panel";
import { describeError, isAbortError } from "@/lib/errors";
import { formatBytes, formatTimestamp, isDocumentId } from "@/lib/format";
import type { IndexStatus, IngestedDocument } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export function DocumentWorkspace({ docId }: { docId: string }) {
  const { client, configurationError } = useApi();
  const [documentData, setDocumentData] = useState<IngestedDocument | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [indexStatus, setIndexStatus] = useState<IndexStatus | null>(null);
  const [indexStatusLoading, setIndexStatusLoading] = useState(true);
  const [indexStatusError, setIndexStatusError] = useState<string | null>(null);
  const [indexBusy, setIndexBusy] = useState(false);
  const [indexActionError, setIndexActionError] = useState<string | null>(null);
  const validDocId = isDocumentId(docId);

  useEffect(() => {
    if (!client || !validDocId) {
      setLoading(false);
      setIndexStatusLoading(false);
      return;
    }
    const api = client;
    const controller = new AbortController();
    let active = true;

    async function loadDocument(): Promise<void> {
      setLoading(true);
      setError(null);
      try {
        const result = await api.getDocument(docId, { signal: controller.signal });
        if (active) {
          setDocumentData(result);
        }
      } catch (caught) {
        if (active && !isAbortError(caught)) {
          setError(describeError(caught));
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    async function loadIndexStatus(): Promise<void> {
      setIndexStatusLoading(true);
      setIndexStatusError(null);
      try {
        const result = await api.getIndexStatus(docId, { signal: controller.signal });
        if (active) {
          setIndexStatus(result);
        }
      } catch (caught) {
        if (active && !isAbortError(caught)) {
          setIndexStatusError(describeError(caught));
        }
      } finally {
        if (active) {
          setIndexStatusLoading(false);
        }
      }
    }

    void loadDocument();
    void loadIndexStatus();
    return () => {
      active = false;
      controller.abort();
    };
  }, [client, docId, validDocId]);

  async function handleIndex(rebuild: boolean): Promise<void> {
    if (!client || !validDocId) {
      return;
    }
    setIndexBusy(true);
    setIndexActionError(null);
    try {
      const result = await client.indexDocument(docId, rebuild);
      setIndexStatus(result);
      setIndexStatusError(null);
    } catch (caught) {
      setIndexActionError(describeError(caught));
    } finally {
      setIndexBusy(false);
    }
  }

  if (!validDocId) {
    return (
      <div className="space-y-4">
        <ErrorBanner message="Document identifier is invalid." />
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
      <div>
        <Link href="/" className="text-sm text-sky-700 underline">
          ← Back to documents
        </Link>
      </div>

      {loading ? (
        <p className="text-sm text-slate-600">Loading document…</p>
      ) : null}
      {error ? (
        <div className="space-y-3">
          <ErrorBanner message={error} />
        </div>
      ) : null}

      {documentData ? (
        <>
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <h1 className="text-2xl font-semibold tracking-tight">
                  {documentData.metadata.original_filename}
                </h1>
                <p className="mt-1 break-all font-mono text-xs text-slate-500">
                  {documentData.doc_id}
                </p>
              </div>
              <span className="text-xs text-slate-500">
                {documentData.page_count} page(s) ·{" "}
                {formatBytes(documentData.metadata.file_size_bytes)}
              </span>
            </div>

            <dl className="mt-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
              {documentData.metadata.title ? (
                <div>
                  <dt className="text-slate-500">Title</dt>
                  <dd>{documentData.metadata.title}</dd>
                </div>
              ) : null}
              {documentData.metadata.author ? (
                <div>
                  <dt className="text-slate-500">Author</dt>
                  <dd>{documentData.metadata.author}</dd>
                </div>
              ) : null}
              {documentData.metadata.subject ? (
                <div>
                  <dt className="text-slate-500">Subject</dt>
                  <dd>{documentData.metadata.subject}</dd>
                </div>
              ) : null}
              {documentData.metadata.creator ? (
                <div>
                  <dt className="text-slate-500">Creator</dt>
                  <dd>{documentData.metadata.creator}</dd>
                </div>
              ) : null}
              {documentData.metadata.producer ? (
                <div>
                  <dt className="text-slate-500">Producer</dt>
                  <dd>{documentData.metadata.producer}</dd>
                </div>
              ) : null}
              {documentData.metadata.creation_date ? (
                <div>
                  <dt className="text-slate-500">Creation date</dt>
                  <dd>{documentData.metadata.creation_date}</dd>
                </div>
              ) : null}
              <div>
                <dt className="text-slate-500">Ingested</dt>
                <dd>{formatTimestamp(documentData.ingested_at)}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Parser</dt>
                <dd>
                  {documentData.parser.name} {documentData.parser.version}
                  {documentData.parser.pdfium_version
                    ? ` (pdfium ${documentData.parser.pdfium_version})`
                    : ""}
                </dd>
              </div>
              <div className="break-all sm:col-span-2">
                <dt className="text-slate-500">SHA-256</dt>
                <dd className="font-mono text-xs">{documentData.sha256}</dd>
              </div>
            </dl>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="font-semibold">Semantic index</h2>
                <p className="mt-1 text-sm text-slate-600">
                  Builds or rebuilds the document-scoped index using the locally configured
                  embedding model.
                </p>
              </div>
              {indexStatus ? <IndexStatusBadge state={indexStatus.state} /> : null}
            </div>

            {indexStatusLoading ? (
              <p className="mt-3 text-sm text-slate-600">Loading index status…</p>
            ) : null}
            {indexStatusError ? (
              <div className="mt-3">
                <ErrorBanner message={indexStatusError} />
              </div>
            ) : null}
            {indexStatus ? (
              <dl className="mt-3 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
                <div>
                  <dt className="text-slate-500">Ready</dt>
                  <dd>{indexStatus.ready ? "yes" : "no"}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Chunks / points</dt>
                  <dd>
                    {indexStatus.chunk_count} /{" "}
                    {indexStatus.point_count === null ? "—" : indexStatus.point_count}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">Embedding model</dt>
                  <dd>{indexStatus.embedding_model ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Dimensions</dt>
                  <dd>{indexStatus.dimensions ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Chunker version</dt>
                  <dd>{indexStatus.chunker_version ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Last error</dt>
                  <dd className="font-mono">{indexStatus.last_error_code ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-500">Updated</dt>
                  <dd>
                    {indexStatus.updated_at ? formatTimestamp(indexStatus.updated_at) : "—"}
                  </dd>
                </div>
              </dl>
            ) : null}

            {indexActionError ? (
              <div className="mt-3">
                <ErrorBanner message={indexActionError} />
              </div>
            ) : null}
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="button"
                disabled={!client || indexBusy}
                onClick={() => void handleIndex(false)}
                className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                {indexBusy ? "Indexing…" : "Build index"}
              </button>
              <button
                type="button"
                disabled={!client || indexBusy}
                onClick={() => void handleIndex(true)}
                className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50"
              >
                Rebuild index
              </button>
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="font-semibold">Page provenance</h2>
            <p className="mt-1 text-sm text-slate-600">
              Extracted page text is untrusted document data and is rendered as plain text.
              Offsets are Python string indices into the joined document text.
            </p>
            <div className="mt-3 space-y-2">
              {documentData.pages.map((page) => (
                <details key={page.page_no} className="rounded-lg border border-slate-200 p-3">
                  <summary className="cursor-pointer text-sm font-medium">
                    Page {page.page_no} · chars {page.char_start}–{page.char_end}
                  </summary>
                  <pre className="mt-2 whitespace-pre-wrap break-words rounded border border-slate-100 bg-slate-50 p-3 text-sm text-slate-900">
                    {page.text}
                  </pre>
                </details>
              ))}
            </div>
          </section>

          <RetrievalPanel docId={docId} client={client} />
          <DirectAnalysisPanel docId={docId} client={client} />
          <WorkflowCreatePanel docId={docId} client={client} />
        </>
      ) : null}
    </div>
  );
}
