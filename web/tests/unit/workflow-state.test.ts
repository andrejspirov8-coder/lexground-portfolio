import assert from "node:assert/strict";
import test from "node:test";

import {
  buildReviewRequest,
  canFinalizeRun,
  canReviewRun,
  type ReviewDecision,
} from "../../lib/workflow-state.ts";
import type { RunStatus } from "../../lib/types.ts";

const DRAFT_HASH = "a".repeat(64);

test("canReviewRun requires needs_review and a valid draft hash", () => {
  assert.equal(canReviewRun({ status: "needs_review", draft_sha256: DRAFT_HASH }), true);
  assert.equal(canReviewRun({ status: "needs_review", draft_sha256: null }), false);
  assert.equal(canReviewRun({ status: "needs_review", draft_sha256: "short" }), false);
  assert.equal(canReviewRun({ status: "approved", draft_sha256: DRAFT_HASH }), false);
  assert.equal(canReviewRun({ status: "analyzing", draft_sha256: DRAFT_HASH }), false);
});

test("canFinalizeRun only allows approved runs", () => {
  const allowed: RunStatus[] = ["approved"];
  const denied: RunStatus[] = [
    "queued",
    "analyzing",
    "needs_review",
    "abstained",
    "failed",
    "rejected",
    "finalized",
  ];
  for (const status of allowed) {
    assert.equal(canFinalizeRun({ status }), true, status);
  }
  for (const status of denied) {
    assert.equal(canFinalizeRun({ status }), false, status);
  }
});

test("buildReviewRequest binds the displayed draft hash and validates reviewer", () => {
  const run = { status: "needs_review" as const, draft_sha256: DRAFT_HASH };
  assert.deepEqual(buildReviewRequest(run, " Reviewer One ", "approve"), {
    reviewer: "Reviewer One",
    decision: "approve",
    draft_sha256: DRAFT_HASH,
  });
  assert.throws(() => buildReviewRequest(run, "", "approve"), /Reviewer name/);
  assert.throws(() => buildReviewRequest(run, "x".repeat(101), "approve"), /Reviewer name/);
  assert.throws(() => buildReviewRequest(run, "bad\u0007name", "approve"), /Reviewer name/);
  assert.throws(
    () => buildReviewRequest({ status: "approved", draft_sha256: DRAFT_HASH }, "One", "approve"),
    /not reviewable/,
  );
  assert.throws(
    () => buildReviewRequest(run, "One", "maybe" as unknown as ReviewDecision),
    /decision/,
  );
});
