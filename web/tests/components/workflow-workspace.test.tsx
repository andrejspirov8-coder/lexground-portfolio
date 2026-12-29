import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { WorkflowWorkspace } from "@/components/workflow-workspace";
import { ApiClientError } from "@/lib/api-client";
import type { RunView } from "@/lib/types";

const mocks = vi.hoisted(() => ({
  getWorkflow: vi.fn(),
  reviewWorkflow: vi.fn(),
  finalizeWorkflow: vi.fn(),
}));

vi.mock("@/lib/use-api", () => ({
  useApi: () => ({ client: mocks, configurationError: null }),
}));

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

const RUN_ID = `run_${"a".repeat(32)}`;
const DOC_ID = `doc_${"b".repeat(64)}`;
const DRAFT = "c".repeat(64);

function makeRun(overrides: Partial<RunView> = {}): RunView {
  return {
    schema_version: "lexground.workflow.v1",
    run_id: RUN_ID,
    doc_id: DOC_ID,
    question_sha256: "d".repeat(64),
    method: "lexical",
    status: "needs_review",
    created_at: "2026-12-25T12:00:00Z",
    analysis: null,
    draft_sha256: DRAFT,
    review: null,
    finalized_at: null,
    error_code: null,
    ...overrides,
  };
}

describe("WorkflowWorkspace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("requires explicit review and finalization actions", async () => {
    const needsReview = makeRun();
    const approved = makeRun({
      status: "approved",
      review: {
        run_id: RUN_ID,
        reviewer: "Reviewer One",
        decision: "approve",
        draft_sha256: DRAFT,
        decided_at: "2026-12-25T12:01:00Z",
      },
    });
    const finalized = makeRun({
      status: "finalized",
      finalized_at: "2026-12-25T12:02:00Z",
      review: approved.review,
    });
    mocks.getWorkflow.mockResolvedValue(needsReview);
    mocks.reviewWorkflow.mockResolvedValue(approved);
    mocks.finalizeWorkflow.mockResolvedValue(finalized);

    const user = userEvent.setup();
    render(<WorkflowWorkspace runId={RUN_ID} />);

    expect(await screen.findByText("Human review required")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Finalize report" })).toBeNull();
    expect(mocks.finalizeWorkflow).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText(/Reviewer name/), "Reviewer One");
    await user.click(screen.getByRole("button", { name: "Record approval" }));

    await waitFor(() => {
      expect(mocks.reviewWorkflow).toHaveBeenCalledWith(RUN_ID, {
        reviewer: "Reviewer One",
        decision: "approve",
        draft_sha256: DRAFT,
      });
    });
    expect(await screen.findByRole("button", { name: "Finalize report" })).toBeTruthy();
    expect(mocks.finalizeWorkflow).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Finalize report" }));
    await waitFor(() => {
      expect(mocks.finalizeWorkflow).toHaveBeenCalledWith(RUN_ID);
    });
    expect(await screen.findByText(/This run was finalized/)).toBeTruthy();
  });

  it("does not show review or finalize controls for a rejected run", async () => {
    mocks.getWorkflow.mockResolvedValue(
      makeRun({
        status: "rejected",
        review: {
          run_id: RUN_ID,
          reviewer: "Reviewer One",
          decision: "reject",
          draft_sha256: DRAFT,
          decided_at: "2026-12-25T12:01:00Z",
        },
      }),
    );
    render(<WorkflowWorkspace runId={RUN_ID} />);
    expect(await screen.findByText(/This run was rejected/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Record approval" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Finalize report" })).toBeNull();
  });

  it("displays content-free API errors and never approves automatically", async () => {
    mocks.getWorkflow.mockRejectedValue(
      new ApiClientError(503, "model_unavailable", "The local model is not available."),
    );
    render(<WorkflowWorkspace runId={RUN_ID} />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(
      "The local model is not available. (model_unavailable)",
    );
    expect(mocks.reviewWorkflow).not.toHaveBeenCalled();
    expect(mocks.finalizeWorkflow).not.toHaveBeenCalled();
  });
});
