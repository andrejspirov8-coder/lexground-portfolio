import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_RECENT_RUNS,
  RECENT_RUNS_STORAGE_NAME,
  clearRecentRuns,
  loadRecentRuns,
  parseRecentRuns,
  rememberRecentRun,
  serializeRecentRuns,
  updateRecentRunStatus,
} from "../../lib/recent-runs.ts";
import type { RecentRun, StorageLike } from "../../lib/recent-runs.ts";

const DOC_ID = `doc_${"a".repeat(64)}`;
const RUN_ID = `run_${"b".repeat(32)}`;

function makeRun(overrides: Partial<RecentRun> = {}): RecentRun {
  return {
    runId: RUN_ID,
    docId: DOC_ID,
    question: "What notice is required?",
    createdAt: "2026-12-25T12:00:00Z",
    lastStatus: "queued",
    ...overrides,
  };
}

function memoryStorage(initial: Record<string, string> = {}): StorageLike & {
  data: Map<string, string>;
} {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => {
      data.set(key, value);
    },
    removeItem: (key) => {
      data.delete(key);
    },
  };
}

test("parseRecentRuns tolerates malformed storage and drops invalid entries", () => {
  assert.deepEqual(parseRecentRuns(null), []);
  assert.deepEqual(parseRecentRuns(""), []);
  assert.deepEqual(parseRecentRuns("{not json"), []);
  assert.deepEqual(parseRecentRuns('{"runId":"x"}'), []);
  assert.deepEqual(parseRecentRuns("null"), []);

  const valid = makeRun();
  const parsed = parseRecentRuns(
    JSON.stringify([
      valid,
      { ...valid, runId: `run_${"c".repeat(32)}` }, // duplicate? no, different
      { ...valid }, // duplicate runId
      { ...valid, runId: "run_short" },
      { ...valid, runId: `run_${"c".repeat(32)}`, docId: "doc_bad" },
      { ...valid, runId: `run_${"d".repeat(32)}`, question: "   " },
      { ...valid, runId: `run_${"e".repeat(32)}`, createdAt: "not-a-date" },
      { ...valid, runId: `run_${"f".repeat(32)}`, lastStatus: "unknown" },
      "string",
      null,
    ]),
  );
  assert.equal(parsed.length, 2);
  assert.equal(parsed[0].runId, valid.runId);
  assert.equal(parsed[1].runId, `run_${"c".repeat(32)}`);
});

test("parseRecentRuns caps entries at MAX_RECENT_RUNS", () => {
  const entries = Array.from({ length: MAX_RECENT_RUNS + 5 }, (_, index) => ({
    ...makeRun(),
    runId: `run_${index.toString(16).padStart(32, "0")}`,
  }));
  const parsed = parseRecentRuns(JSON.stringify(entries));
  assert.equal(parsed.length, MAX_RECENT_RUNS);
  assert.equal(parsed[0].runId, entries[0].runId);
});

test("rememberRecentRun deduplicates, prepends and persists hints only", () => {
  const storage = memoryStorage();
  const first = makeRun();
  let runs = rememberRecentRun(storage, first);
  assert.equal(runs.length, 1);
  const stored = storage.getItem(RECENT_RUNS_STORAGE_NAME);
  assert.ok(stored);
  assert.equal(stored.includes("document text"), false);
  assert.equal(stored?.includes("question"), true);

  const second = makeRun({
    runId: `run_${"c".repeat(32)}`,
    question: "Second question",
  });
  runs = rememberRecentRun(storage, second);
  assert.deepEqual(
    runs.map((item) => item.runId),
    [second.runId, first.runId],
  );

  const updated = { ...first, lastStatus: "needs_review" as const };
  runs = rememberRecentRun(storage, updated);
  assert.equal(runs.length, 2);
  assert.equal(runs[0].runId, first.runId);
  assert.equal(runs[0].lastStatus, "needs_review");
  assert.equal(runs[1].runId, second.runId);
});

test("rememberRecentRun ignores invalid entries and tolerates storage failure", () => {
  const failing: StorageLike = {
    getItem: () => {
      throw new Error("blocked");
    },
    setItem: () => {
      throw new Error("quota");
    },
    removeItem: () => {
      throw new Error("blocked");
    },
  };
  assert.deepEqual(loadRecentRuns(failing), []);
  const runs = rememberRecentRun(failing, makeRun());
  assert.equal(runs.length, 1);
  assert.deepEqual(rememberRecentRun(failing, { ...makeRun(), runId: "bad" }), []);
  assert.doesNotThrow(() => clearRecentRuns(failing));

  const storage = memoryStorage();
  rememberRecentRun(storage, makeRun());
  const before = storage.getItem(RECENT_RUNS_STORAGE_NAME);
  assert.deepEqual(rememberRecentRun(storage, { ...makeRun(), docId: "bad" }), [makeRun()]);
  assert.equal(storage.getItem(RECENT_RUNS_STORAGE_NAME), before);
});

test("updateRecentRunStatus updates known runs and clearRecentRuns removes hints", () => {
  const storage = memoryStorage();
  rememberRecentRun(storage, makeRun());
  const updated = updateRecentRunStatus(storage, RUN_ID, "approved");
  assert.equal(updated[0].lastStatus, "approved");
  assert.equal(parseRecentRuns(storage.getItem(RECENT_RUNS_STORAGE_NAME))[0].lastStatus, "approved");
  const unknown = updateRecentRunStatus(storage, `run_${"9".repeat(32)}`, "failed");
  assert.equal(unknown.length, 1);
  clearRecentRuns(storage);
  assert.equal(storage.getItem(RECENT_RUNS_STORAGE_NAME), null);
});

test("serializeRecentRuns caps and round-trips valid entries", () => {
  const entries = Array.from({ length: MAX_RECENT_RUNS + 2 }, (_, index) => ({
    ...makeRun(),
    runId: `run_${index.toString(16).padStart(32, "0")}`,
  }));
  const parsed = parseRecentRuns(serializeRecentRuns(entries));
  assert.equal(parsed.length, MAX_RECENT_RUNS);
  assert.deepEqual(parsed[0], entries[0]);
});
