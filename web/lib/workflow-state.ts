/** Pure workflow review/finalize gating helpers. */

import type { ReviewRequest, RunView } from "./types.ts";

export type ReviewDecision = ReviewRequest["decision"];

const DRAFT_HASH_PATTERN = /^[0-9a-f]{64}$/;

function isPrintableReviewer(value: string): boolean {
  for (const character of value) {
    const code = character.codePointAt(0) ?? 0;
    if (code < 32 || (code >= 127 && code <= 159)) {
      return false;
    }
  }
  return true;
}

export function canReviewRun(run: Pick<RunView, "status" | "draft_sha256">): boolean {
  return (
    run.status === "needs_review" &&
    typeof run.draft_sha256 === "string" &&
    DRAFT_HASH_PATTERN.test(run.draft_sha256)
  );
}

export function canFinalizeRun(run: Pick<RunView, "status">): boolean {
  return run.status === "approved";
}

export function buildReviewRequest(
  run: Pick<RunView, "status" | "draft_sha256">,
  reviewer: string,
  decision: ReviewDecision,
): ReviewRequest {
  if (!canReviewRun(run) || run.draft_sha256 === null) {
    throw new Error("This run is not reviewable.");
  }
  const trimmedReviewer = reviewer.trim();
  if (
    trimmedReviewer.length < 1 ||
    trimmedReviewer.length > 100 ||
    !isPrintableReviewer(trimmedReviewer)
  ) {
    throw new Error("Reviewer name must be 1-100 printable characters.");
  }
  if (decision !== "approve" && decision !== "reject") {
    throw new Error("Review decision is invalid.");
  }
  return {
    reviewer: trimmedReviewer,
    decision,
    draft_sha256: run.draft_sha256,
  };
}
