/** Polling controller for R6A workflow runs (queued/analyzing only). */

import type { RunStatus, RunView } from "./types.ts";

const POLLABLE_STATUSES: ReadonlySet<RunStatus> = new Set(["queued", "analyzing"]);

export function shouldPollStatus(status: RunStatus): boolean {
  return POLLABLE_STATUSES.has(status);
}

export type GetRun = (
  runId: string,
  options?: { signal?: AbortSignal },
) => Promise<RunView>;

export type Sleep = (milliseconds: number, signal?: AbortSignal) => Promise<void>;

export interface PollOptions {
  intervalMs?: number;
  signal?: AbortSignal;
  onUpdate?: (run: RunView) => void;
  sleep?: Sleep;
  getRun?: GetRun;
}

export function createAbortError(): Error {
  const error = new Error("The operation was aborted.");
  error.name = "AbortError";
  return error;
}

export function defaultSleep(milliseconds: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(createAbortError());
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(createAbortError());
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, milliseconds);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/**
 * Fetch a run once, then poll until it is no longer queued/analyzing.
 * Stops on needs_review and every terminal state; supports AbortSignal.
 */
export async function pollWorkflowRun(
  getRun: GetRun,
  runId: string,
  options: PollOptions = {},
): Promise<RunView> {
  const intervalMs = options.intervalMs ?? 1000;
  const sleep = options.sleep ?? defaultSleep;
  const signal = options.signal;
  if (signal?.aborted) {
    throw createAbortError();
  }
  let run = await getRun(runId, { signal });
  options.onUpdate?.(run);
  while (shouldPollStatus(run.status)) {
    if (signal?.aborted) {
      throw createAbortError();
    }
    await sleep(intervalMs, signal);
    if (signal?.aborted) {
      throw createAbortError();
    }
    run = await getRun(runId, { signal });
    options.onUpdate?.(run);
  }
  return run;
}
