/** Typed client for the local R6A `/api/v1` boundary. */

import { isDocumentId, isRunId } from "./format.ts";
import { resolveApiBaseUrl } from "./security.ts";
import type {
  AnalysisResult,
  AnalyzeRequest,
  DocumentSummary,
  ErrorEnvelope,
  HealthResponse,
  IndexRequest,
  IndexStatus,
  IngestedDocument,
  RetrievalResponse,
  RetrieveRequest,
  ReviewRequest,
  RunView,
  SandboxStatus,
  WorkflowCreateRequest,
} from "./types.ts";

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
  }
}

export interface ApiClientOptions {
  baseUrl?: string | null;
  fetchImpl?: typeof fetch;
}

export interface RequestOptions {
  signal?: AbortSignal;
}

interface RequestInitWithBody {
  body?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseErrorEnvelope(payload: unknown): { code: string; message: string } | null {
  if (!isRecord(payload) || !isRecord(payload.error)) {
    return null;
  }
  const { code, message } = payload.error;
  if (typeof code !== "string" || code.length === 0) {
    return null;
  }
  if (typeof message !== "string" || message.length === 0) {
    return null;
  }
  return { code, message };
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

export interface ApiClient {
  readonly baseUrl: string;
  health(options?: RequestOptions): Promise<HealthResponse>;
  sandbox(options?: RequestOptions): Promise<SandboxStatus>;
  listDocuments(options?: RequestOptions): Promise<DocumentSummary[]>;
  uploadDocument(
    file: Blob,
    filename: string,
    options?: RequestOptions,
  ): Promise<IngestedDocument>;
  getDocument(docId: string, options?: RequestOptions): Promise<IngestedDocument>;
  indexDocument(
    docId: string,
    rebuild?: boolean,
    options?: RequestOptions,
  ): Promise<IndexStatus>;
  getIndexStatus(docId: string, options?: RequestOptions): Promise<IndexStatus>;
  retrieve(
    docId: string,
    payload: RetrieveRequest,
    options?: RequestOptions,
  ): Promise<RetrievalResponse>;
  analyze(
    docId: string,
    payload: AnalyzeRequest,
    options?: RequestOptions,
  ): Promise<AnalysisResult>;
  createWorkflow(
    payload: WorkflowCreateRequest,
    options?: RequestOptions,
  ): Promise<RunView>;
  getWorkflow(runId: string, options?: RequestOptions): Promise<RunView>;
  reviewWorkflow(
    runId: string,
    payload: ReviewRequest,
    options?: RequestOptions,
  ): Promise<RunView>;
  finalizeWorkflow(runId: string, options?: RequestOptions): Promise<RunView>;
}

export function createApiClient(options: ApiClientOptions = {}): ApiClient {
  const baseUrl = resolveApiBaseUrl(options.baseUrl);
  const fetchImpl = options.fetchImpl ?? globalThis.fetch;

  function assertDocumentId(docId: string): void {
    if (!isDocumentId(docId)) {
      throw new ApiClientError(400, "invalid_document_id", "Document identifier is invalid.");
    }
  }

  function assertRunId(runId: string): void {
    if (!isRunId(runId)) {
      throw new ApiClientError(400, "invalid_run_id", "Workflow run identifier is invalid.");
    }
  }

  async function requestJson<T>(
    method: "GET" | "POST",
    path: string,
    request: RequestInitWithBody = {},
  ): Promise<T> {
    const headers = new Headers({ Accept: "application/json" });
    if (method === "POST") {
      headers.set("X-LexGround-CSRF", "1");
    }
    let body: BodyInit | undefined;
    if (request.formData !== undefined) {
      body = request.formData;
    } else if (request.body !== undefined) {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(request.body);
    }
    let response: Response;
    try {
      response = await fetchImpl(`${baseUrl}/api/v1${path}`, {
        method,
        headers,
        body,
        credentials: "omit",
        cache: "no-store",
        redirect: "error",
        signal: request.signal,
      });
    } catch (error) {
      if (isAbortError(error)) {
        throw error;
      }
      throw new ApiClientError(0, "network_error", "Could not reach the local LexGround API.");
    }

    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      if (!response.ok) {
        throw new ApiClientError(
          response.status,
          `http_${response.status}`,
          "The local API returned an error.",
        );
      }
      throw new ApiClientError(
        response.status,
        "invalid_response",
        "The local API returned an unexpected response.",
      );
    }

    if (!response.ok) {
      const envelope: ErrorEnvelope["error"] | null = parseErrorEnvelope(payload);
      if (envelope !== null) {
        throw new ApiClientError(response.status, envelope.code, envelope.message);
      }
      throw new ApiClientError(
        response.status,
        `http_${response.status}`,
        `The local API returned an error (${response.status}).`,
      );
    }
    return payload as T;
  }

  return {
    baseUrl,
    async health(options) {
      return requestJson<HealthResponse>("GET", "/health", { signal: options?.signal });
    },
    async sandbox(options) {
      return requestJson<SandboxStatus>("GET", "/sandbox", { signal: options?.signal });
    },
    async listDocuments(options) {
      return requestJson<DocumentSummary[]>("GET", "/documents", { signal: options?.signal });
    },
    async uploadDocument(file, filename, options) {
      const formData = new FormData();
      formData.append("file", file, filename);
      return requestJson<IngestedDocument>("POST", "/documents", {
        formData,
        signal: options?.signal,
      });
    },
    async getDocument(docId, options) {
      assertDocumentId(docId);
      return requestJson<IngestedDocument>("GET", `/documents/${docId}`, {
        signal: options?.signal,
      });
    },
    async indexDocument(docId, rebuild = false, options) {
      assertDocumentId(docId);
      const payload: IndexRequest = { rebuild };
      return requestJson<IndexStatus>("POST", `/documents/${docId}/index`, {
        body: payload,
        signal: options?.signal,
      });
    },
    async getIndexStatus(docId, options) {
      assertDocumentId(docId);
      return requestJson<IndexStatus>("GET", `/documents/${docId}/index-status`, {
        signal: options?.signal,
      });
    },
    async retrieve(docId, payload, options) {
      assertDocumentId(docId);
      return requestJson<RetrievalResponse>("POST", `/documents/${docId}/retrieve`, {
        body: payload,
        signal: options?.signal,
      });
    },
    async analyze(docId, payload, options) {
      assertDocumentId(docId);
      return requestJson<AnalysisResult>("POST", `/documents/${docId}/analyze`, {
        body: payload,
        signal: options?.signal,
      });
    },
    async createWorkflow(payload, options) {
      assertDocumentId(payload.doc_id);
      if (payload.run_id !== undefined) {
        assertRunId(payload.run_id);
      }
      return requestJson<RunView>("POST", "/workflows", {
        body: payload,
        signal: options?.signal,
      });
    },
    async getWorkflow(runId, options) {
      assertRunId(runId);
      return requestJson<RunView>("GET", `/workflows/${runId}`, {
        signal: options?.signal,
      });
    },
    async reviewWorkflow(runId, payload, options) {
      assertRunId(runId);
      return requestJson<RunView>("POST", `/workflows/${runId}/review`, {
        body: payload,
        signal: options?.signal,
      });
    },
    async finalizeWorkflow(runId, options) {
      assertRunId(runId);
      return requestJson<RunView>("POST", `/workflows/${runId}/finalize`, {
        signal: options?.signal,
      });
    },
  };
}
