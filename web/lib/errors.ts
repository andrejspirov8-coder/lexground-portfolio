/** Content-free UI error descriptions. */

import { ApiClientError } from "./api-client.ts";
import { ConfigurationError } from "./security.ts";

export function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

export function describeError(error: unknown): string {
  if (isAbortError(error)) {
    return "The request was cancelled.";
  }
  if (error instanceof ApiClientError) {
    return `${error.message} (${error.code})`;
  }
  if (error instanceof ConfigurationError) {
    return error.message;
  }
  return "An unexpected error occurred.";
}
