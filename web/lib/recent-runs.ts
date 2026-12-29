/** Bounded localStorage hint store for recently created workflow runs. */

import { isDocumentId, isRunId } from "./format.ts";
import type { RunStatus } from "./types.ts";

export const RECENT_RUNS_STORAGE_NAME = "lexground.recent-runs.v1";
export const MAX_RECENT_RUNS = 20;

const RUN_STATUSES: ReadonlySet<RunStatus> = new Set([
  "queued",
  "analyzing",
  "needs_review",
  "abstained",
  "failed",
  "approved",
  "rejected",
  "finalized",
]);

export interface RecentRun {
  runId: string;
  docId: string;
  question: string;
  createdAt: string;
  lastStatus: RunStatus;
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/** Return browser localStorage when available, tolerating blocked storage. */
export function getBrowserStorage(): StorageLike | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function parseEntry(value: unknown): RecentRun | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return null;
  }
  const record = value as Record<string, unknown>;
  if (typeof record.runId !== "string" || !isRunId(record.runId)) {
    return null;
  }
  if (typeof record.docId !== "string" || !isDocumentId(record.docId)) {
    return null;
  }
  if (
    typeof record.question !== "string" ||
    record.question.trim().length === 0 ||
    record.question.length > 2000
  ) {
    return null;
  }
  if (typeof record.createdAt !== "string" || Number.isNaN(Date.parse(record.createdAt))) {
    return null;
  }
  if (typeof record.lastStatus !== "string" || !RUN_STATUSES.has(record.lastStatus as RunStatus)) {
    return null;
  }
  return {
    runId: record.runId,
    docId: record.docId,
    question: record.question,
    createdAt: record.createdAt,
    lastStatus: record.lastStatus as RunStatus,
  };
}

/** Parse stored hints defensively; malformed entries are dropped. */
export function parseRecentRuns(raw: string | null): RecentRun[] {
  if (raw === null || raw.length === 0) {
    return [];
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) {
    return [];
  }
  const result: RecentRun[] = [];
  const seen = new Set<string>();
  for (const item of parsed) {
    const entry = parseEntry(item);
    if (entry === null || seen.has(entry.runId)) {
      continue;
    }
    seen.add(entry.runId);
    result.push(entry);
    if (result.length >= MAX_RECENT_RUNS) {
      break;
    }
  }
  return result;
}

export function serializeRecentRuns(runs: RecentRun[]): string {
  return JSON.stringify(runs.slice(0, MAX_RECENT_RUNS));
}

export function loadRecentRuns(storage?: StorageLike | null): RecentRun[] {
  if (!storage) {
    return [];
  }
  try {
    return parseRecentRuns(storage.getItem(RECENT_RUNS_STORAGE_NAME));
  } catch {
    return [];
  }
}

export function rememberRecentRun(
  storage: StorageLike | null | undefined,
  entry: RecentRun,
): RecentRun[] {
  const current = loadRecentRuns(storage);
  const normalized = parseEntry(entry);
  if (normalized === null) {
    return current;
  }
  const next = [normalized, ...current.filter((item) => item.runId !== normalized.runId)].slice(
    0,
    MAX_RECENT_RUNS,
  );
  if (storage) {
    try {
      storage.setItem(RECENT_RUNS_STORAGE_NAME, serializeRecentRuns(next));
    } catch {
      // Storage can be unavailable or full; hints are best-effort only.
    }
  }
  return next;
}

export function updateRecentRunStatus(
  storage: StorageLike | null | undefined,
  runId: string,
  lastStatus: RunStatus,
): RecentRun[] {
  const current = loadRecentRuns(storage);
  let changed = false;
  const next = current.map((item) => {
    if (item.runId === runId && item.lastStatus !== lastStatus) {
      changed = true;
      return { ...item, lastStatus };
    }
    return item;
  });
  if (changed && storage) {
    try {
      storage.setItem(RECENT_RUNS_STORAGE_NAME, serializeRecentRuns(next));
    } catch {
      // Best-effort hint persistence only.
    }
  }
  return next;
}

export function clearRecentRuns(storage: StorageLike | null | undefined): void {
  if (!storage) {
    return;
  }
  try {
    storage.removeItem(RECENT_RUNS_STORAGE_NAME);
  } catch {
    // Best-effort hint persistence only.
  }
}
