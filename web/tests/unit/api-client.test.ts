import assert from "node:assert/strict";
import test from "node:test";

import { ApiClientError, createApiClient } from "../../lib/api-client.ts";
import { ConfigurationError } from "../../lib/security.ts";
import type { RunView } from "../../lib/types.ts";

const DOC_ID = `doc_${"a".repeat(64)}`;
const RUN_ID = `run_${"b".repeat(32)}`;

interface RecordedCall {
  url: string;
  init: RequestInit;
}

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function recordingFetch(
  handler: (url: string, init: RequestInit) => Response | Promise<Response>,
): { calls: RecordedCall[]; fetchImpl: typeof fetch } {
  const calls: RecordedCall[] = [];
  const fetchImpl = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = String(input);
    const requestInit = init ?? {};
    calls.push({ url, init: requestInit });
    return handler(url, requestInit);
  };
  return { calls, fetchImpl: fetchImpl as typeof fetch };
}

test("createApiClient validates its base URL and exposes canonical base", () => {
  assert.throws(() => createApiClient({ baseUrl: "https://example.com" }), ConfigurationError);
  const client = createApiClient({
    baseUrl: "http://127.0.0.1:8000/",
    fetchImpl: recordingFetch(() => jsonResponse({})).fetchImpl,
  });
  assert.equal(client.baseUrl, "http://127.0.0.1:8000");
});

test("GET requests use loopback URL, no credentials, no-store and no CSRF header", async () => {
  const { calls, fetchImpl } = recordingFetch(() =>
    jsonResponse({ status: "ok", version: "0.1.0" }),
  );
  const client = createApiClient({ fetchImpl });
  const health = await client.health();
  assert.equal(health.status, "ok");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "http://127.0.0.1:8000/api/v1/health");
  assert.equal(calls[0].init.method, "GET");
  assert.equal(calls[0].init.credentials, "omit");
  assert.equal(calls[0].init.redirect, "error");
  assert.equal(calls[0].init.cache, "no-store");
  const headers = calls[0].init.headers as Headers;
  assert.equal(headers.get("Accept"), "application/json");
  assert.equal(headers.get("X-LexGround-CSRF"), null);
  assert.equal(headers.get("Cookie"), null);
  assert.equal(headers.get("Authorization"), null);
});

test("POST JSON requests add CSRF header and JSON content type", async () => {
  const runView: Partial<RunView> = { run_id: RUN_ID, status: "queued" };
  const { calls, fetchImpl } = recordingFetch(() => jsonResponse(runView, 202));
  const client = createApiClient({ fetchImpl });
  await client.createWorkflow({ doc_id: DOC_ID, question: "What notice is required?" });
  assert.equal(calls[0].url, "http://127.0.0.1:8000/api/v1/workflows");
  assert.equal(calls[0].init.method, "POST");
  const headers = calls[0].init.headers as Headers;
  assert.equal(headers.get("X-LexGround-CSRF"), "1");
  assert.equal(headers.get("Content-Type"), "application/json");
  assert.deepEqual(JSON.parse(String(calls[0].init.body)), {
    doc_id: DOC_ID,
    question: "What notice is required?",
  });
});

test("upload sends FormData without a manual content type and with CSRF", async () => {
  const { calls, fetchImpl } = recordingFetch(() =>
    jsonResponse({ doc_id: DOC_ID, pages: [], text: "" }, 201),
  );
  const client = createApiClient({ fetchImpl });
  const file = new Blob(["%PDF-1.7"], { type: "application/pdf" });
  await client.uploadDocument(file, "contract.pdf");
  assert.equal(calls[0].url, "http://127.0.0.1:8000/api/v1/documents");
  const headers = calls[0].init.headers as Headers;
  assert.equal(headers.get("X-LexGround-CSRF"), "1");
  assert.equal(headers.get("Content-Type"), null);
  assert.ok(calls[0].init.body instanceof FormData);
});

test("finalize POST omits body and content type but includes CSRF", async () => {
  const { calls, fetchImpl } = recordingFetch(() => jsonResponse({ run_id: RUN_ID }));
  const client = createApiClient({ fetchImpl });
  await client.finalizeWorkflow(RUN_ID);
  assert.equal(calls[0].url, `http://127.0.0.1:8000/api/v1/workflows/${RUN_ID}/finalize`);
  assert.equal(calls[0].init.method, "POST");
  assert.equal(calls[0].init.body, undefined);
  const headers = calls[0].init.headers as Headers;
  assert.equal(headers.get("X-LexGround-CSRF"), "1");
  assert.equal(headers.get("Content-Type"), null);
});

test("error envelope maps to ApiClientError with status, code and message", async () => {
  const { fetchImpl } = recordingFetch(() =>
    jsonResponse(
      { error: { code: "index_locked", message: "The index is locked by another operation." } },
      409,
    ),
  );
  const client = createApiClient({ fetchImpl });
  await assert.rejects(
    () => client.getIndexStatus(DOC_ID),
    (error: unknown) => {
      assert.ok(error instanceof ApiClientError);
      assert.equal(error.status, 409);
      assert.equal(error.code, "index_locked");
      assert.equal(error.message, "The index is locked by another operation.");
      return true;
    },
  );
});

test("malformed error bodies never leak raw content and fall back generically", async () => {
  const { fetchImpl } = recordingFetch(
    () =>
      new Response("<html>SECRET_DOCUMENT_TEXT_SHOULD_NOT_APPEAR</html>", {
        status: 500,
        headers: { "Content-Type": "text/html" },
      }),
  );
  const client = createApiClient({ fetchImpl });
  await assert.rejects(
    () => client.health(),
    (error: unknown) => {
      assert.ok(error instanceof ApiClientError);
      assert.equal(error.status, 500);
      assert.equal(error.code, "http_500");
      assert.equal(error.message, "The local API returned an error.");
      assert.equal(error.message.includes("SECRET_DOCUMENT_TEXT"), false);
      return true;
    },
  );
});

test("invalid JSON on 200 returns content-free invalid_response", async () => {
  const { fetchImpl } = recordingFetch(
    () => new Response("not json SECRET_DOCUMENT_TEXT", { status: 200 }),
  );
  const client = createApiClient({ fetchImpl });
  await assert.rejects(
    () => client.health(),
    (error: unknown) => {
      assert.ok(error instanceof ApiClientError);
      assert.equal(error.code, "invalid_response");
      assert.equal(error.message.includes("SECRET_DOCUMENT_TEXT"), false);
      return true;
    },
  );
});

test("network failures map to generic network_error without leak", async () => {
  const fetchImpl = async (): Promise<Response> => {
    throw new Error("connect ECONNREFUSED 127.0.0.1:8000 /tmp/secret");
  };
  const client = createApiClient({ fetchImpl: fetchImpl as typeof fetch });
  await assert.rejects(
    () => client.health(),
    (error: unknown) => {
      assert.ok(error instanceof ApiClientError);
      assert.equal(error.status, 0);
      assert.equal(error.code, "network_error");
      assert.equal(error.message, "Could not reach the local LexGround API.");
      return true;
    },
  );
});

test("abort errors propagate unchanged", async () => {
  const abortError = new Error("aborted");
  abortError.name = "AbortError";
  const fetchImpl = async (): Promise<Response> => {
    throw abortError;
  };
  const client = createApiClient({ fetchImpl: fetchImpl as typeof fetch });
  await assert.rejects(
    () => client.getWorkflow(RUN_ID),
    (error: unknown) => error === abortError,
  );
});

test("identifier validation rejects invalid IDs before fetch", async () => {
  const { calls, fetchImpl } = recordingFetch(() => jsonResponse({}));
  const client = createApiClient({ fetchImpl });
  const badDocId = "doc_../../etc/passwd";
  const badRunId = "../run_00000000000000000000000000000000";
  await assert.rejects(() => client.getDocument(badDocId), {
    name: "ApiClientError",
    code: "invalid_document_id",
  });
  await assert.rejects(() => client.getWorkflow(badRunId), {
    name: "ApiClientError",
    code: "invalid_run_id",
  });
  await assert.rejects(
    () => client.createWorkflow({ doc_id: DOC_ID, question: "q", run_id: "run_bad" }),
    { name: "ApiClientError", code: "invalid_run_id" },
  );
  await assert.rejects(
    () => client.retrieve(badDocId, { query: "notice" }),
    { name: "ApiClientError", code: "invalid_document_id" },
  );
  assert.equal(calls.length, 0);
});

test("document, retrieval, analysis and review endpoints hit the R6A contract", async () => {
  const { calls, fetchImpl } = recordingFetch(() => jsonResponse({ doc_id: DOC_ID }));
  const client = createApiClient({ fetchImpl });
  await client.getDocument(DOC_ID);
  await client.indexDocument(DOC_ID, true);
  await client.retrieve(DOC_ID, { query: "notice", top_k: 3, method: "lexical" });
  await client.analyze(DOC_ID, { question: "What notice?", method: "lexical" });
  await client.getWorkflow(RUN_ID);
  await client.reviewWorkflow(RUN_ID, {
    reviewer: "Reviewer One",
    decision: "approve",
    draft_sha256: "c".repeat(64),
  });
  await client.finalizeWorkflow(RUN_ID);
  assert.deepEqual(
    calls.map((call) => [call.init.method, call.url]),
    [
      ["GET", `http://127.0.0.1:8000/api/v1/documents/${DOC_ID}`],
      ["POST", `http://127.0.0.1:8000/api/v1/documents/${DOC_ID}/index`],
      ["POST", `http://127.0.0.1:8000/api/v1/documents/${DOC_ID}/retrieve`],
      ["POST", `http://127.0.0.1:8000/api/v1/documents/${DOC_ID}/analyze`],
      ["GET", `http://127.0.0.1:8000/api/v1/workflows/${RUN_ID}`],
      ["POST", `http://127.0.0.1:8000/api/v1/workflows/${RUN_ID}/review`],
      ["POST", `http://127.0.0.1:8000/api/v1/workflows/${RUN_ID}/finalize`],
    ],
  );
  assert.deepEqual(JSON.parse(String(calls[1].init.body)), { rebuild: true });
  assert.deepEqual(JSON.parse(String(calls[2].init.body)), {
    query: "notice",
    top_k: 3,
    method: "lexical",
  });
  assert.deepEqual(JSON.parse(String(calls[5].init.body)), {
    reviewer: "Reviewer One",
    decision: "approve",
    draft_sha256: "c".repeat(64),
  });
});
