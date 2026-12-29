import assert from "node:assert/strict";
import test from "node:test";

import { ApiClientError } from "../../lib/api-client.ts";
import { describeError, isAbortError } from "../../lib/errors.ts";
import { ConfigurationError } from "../../lib/security.ts";

test("describeError formats API errors with their content-free code", () => {
  assert.equal(
    describeError(new ApiClientError(409, "workflow_busy", "Another workflow command is running.")),
    "Another workflow command is running. (workflow_busy)",
  );
  assert.equal(
    describeError(new ConfigurationError("API base URL must be loopback.")),
    "API base URL must be loopback.",
  );
});

test("describeError hides unexpected exception messages", () => {
  const error = new Error("SECRET_DOCUMENT_TEXT");
  assert.equal(describeError(error).includes("SECRET_DOCUMENT_TEXT"), false);
  assert.equal(describeError("raw string"), "An unexpected error occurred.");
});

test("abort detection only matches AbortError", () => {
  const abort = new Error("aborted");
  abort.name = "AbortError";
  assert.equal(isAbortError(abort), true);
  assert.equal(isAbortError(new Error("aborted")), false);
  assert.equal(describeError(abort), "The request was cancelled.");
});
