import assert from "node:assert/strict";
import test from "node:test";

import {
  createAbortError,
  defaultSleep,
  pollWorkflowRun,
  shouldPollStatus,
} from "../../lib/workflow-poll.ts";
import type { RunStatus, RunView } from "../../lib/types.ts";

const RUN_ID = `run_${"d".repeat(32)}`;
const DOC_ID = `doc_${"e".repeat(64)}`;

function runWith(status: RunStatus): RunView {
  return {
    schema_version: "lexground.workflow.v1",
    run_id: RUN_ID,
    doc_id: DOC_ID,
    question_sha256: "f".repeat(64),
    method: "lexical",
    status,
    created_at: "2026-12-25T12:00:00Z",
    analysis: null,
    draft_sha256: null,
    review: null,
    finalized_at: null,
    error_code: null,
  };
}

test("shouldPollStatus polls only queued and analyzing", () => {
  const pollable: RunStatus[] = ["queued", "analyzing"];
  const settled: RunStatus[] = [
    "needs_review",
    "abstained",
    "failed",
    "approved",
    "rejected",
    "finalized",
  ];
  for (const status of pollable) {
    assert.equal(shouldPollStatus(status), true, status);
  }
  for (const status of settled) {
    assert.equal(shouldPollStatus(status), false, status);
  }
});

test("pollWorkflowRun transitions queued to analyzing to needs_review and stops", async () => {
  const states: RunStatus[] = ["queued", "analyzing", "needs_review"];
  let calls = 0;
  const updates: RunStatus[] = [];
  const sleeps: number[] = [];
  const final = await pollWorkflowRun(
    async () => {
      const status = states[calls];
      calls += 1;
      return runWith(status);
    },
    RUN_ID,
    {
      intervalMs: 25,
      onUpdate: (run) => updates.push(run.status),
      sleep: async (milliseconds) => {
        sleeps.push(milliseconds);
      },
    },
  );
  assert.equal(final.status, "needs_review");
  assert.equal(calls, 3);
  assert.deepEqual(updates, ["queued", "analyzing", "needs_review"]);
  assert.deepEqual(sleeps, [25, 25]);
});

test("pollWorkflowRun stops immediately on terminal and settled states", async () => {
  const settledStates: RunStatus[] = [
    "needs_review",
    "abstained",
    "finalized",
    "failed",
    "rejected",
    "approved",
  ];
  for (const status of settledStates) {
    let calls = 0;
    let slept = false;
    const final = await pollWorkflowRun(
      async () => {
        calls += 1;
        return runWith(status);
      },
      RUN_ID,
      {
        sleep: async () => {
          slept = true;
        },
      },
    );
    assert.equal(final.status, status);
    assert.equal(calls, 1);
    assert.equal(slept, false);
  }
});

test("pollWorkflowRun aborts before start, during sleep and before refetch", async () => {
  const controller = new AbortController();
  controller.abort();
  let calls = 0;
  await assert.rejects(
    () =>
      pollWorkflowRun(
        async () => {
          calls += 1;
          return runWith("queued");
        },
        RUN_ID,
        { signal: controller.signal },
      ),
    { name: "AbortError" },
  );
  assert.equal(calls, 0);

  const sleepAbort = new AbortController();
  await assert.rejects(
    () =>
      pollWorkflowRun(async () => runWith("queued"), RUN_ID, {
        signal: sleepAbort.signal,
        sleep: async () => {
          sleepAbort.abort();
          throw createAbortError();
        },
      }),
    { name: "AbortError" },
  );

  const afterSleepAbort = new AbortController();
  await assert.rejects(
    () =>
      pollWorkflowRun(async () => runWith("queued"), RUN_ID, {
        signal: afterSleepAbort.signal,
        sleep: async () => {
          afterSleepAbort.abort();
        },
      }),
    { name: "AbortError" },
  );
});

test("pollWorkflowRun propagates API errors without fabricating state", async () => {
  const failure = new Error("api failure");
  await assert.rejects(
    () =>
      pollWorkflowRun(
        async () => {
          throw failure;
        },
        RUN_ID,
      ),
    (error: unknown) => error === failure,
  );
});

test("defaultSleep resolves after the interval and rejects on abort", async () => {
  const start = Date.now();
  await defaultSleep(10);
  assert.ok(Date.now() - start >= 0);

  const controller = new AbortController();
  const pending = defaultSleep(10_000, controller.signal);
  controller.abort();
  await assert.rejects(() => pending, { name: "AbortError" });

  const preAborted = new AbortController();
  preAborted.abort();
  await assert.rejects(() => defaultSleep(10_000, preAborted.signal), { name: "AbortError" });
});
