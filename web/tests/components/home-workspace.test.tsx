import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HomeWorkspace } from "@/components/home-workspace";
import type { DocumentSummary, IngestedDocument } from "@/lib/types";

const mocks = vi.hoisted(() => ({
  health: vi.fn(),
  sandbox: vi.fn(),
  listDocuments: vi.fn(),
  uploadDocument: vi.fn(),
}));

vi.mock("@/lib/use-api", () => ({
  useApi: () => ({ client: mocks, configurationError: null }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

const DOC_ID = `doc_${"a".repeat(64)}`;
const SUMMARY: DocumentSummary = {
  doc_id: DOC_ID,
  sha256: "b".repeat(64),
  page_count: 1,
  parser: { name: "pypdfium2", version: "1.0", pdfium_version: null },
  metadata: {
    title: null,
    author: null,
    subject: null,
    keywords: null,
    creator: null,
    producer: null,
    creation_date: null,
    modification_date: null,
    original_filename: "Synthetic Contract.pdf",
    file_size_bytes: 1234,
  },
  ingested_at: "2026-12-25T12:00:00Z",
};

const INGESTED: IngestedDocument = {
  ...SUMMARY,
  pages: [{ page_no: 1, text: "Synthetic text.", char_start: 0, char_end: 15 }],
  text: "Synthetic text.",
};

describe("HomeWorkspace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.health.mockResolvedValue({ status: "ok", version: "0.1.0" });
    mocks.sandbox.mockResolvedValue({ mode: "process-only", sandbox_ready: false });
    mocks.listDocuments.mockResolvedValue([SUMMARY]);
    mocks.uploadDocument.mockResolvedValue(INGESTED);
  });

  it("loads health, sandbox and documents and uploads a PDF", async () => {
    const user = userEvent.setup();
    render(<HomeWorkspace />);

    expect(await screen.findByText("0.1.0")).toBeTruthy();
    expect((await screen.findAllByText("Synthetic Contract.pdf")).length).toBeGreaterThan(0);
    expect(screen.getByText("not ready")).toBeTruthy();

    const file = new File(["%PDF-1.7"], "synthetic.pdf", { type: "application/pdf" });
    const input = screen.getByLabelText("PDF file");
    await user.upload(input, file);
    const button = screen.getByRole("button", { name: "Upload and ingest" });
    await user.click(button);

    await waitFor(() => {
      expect(mocks.uploadDocument).toHaveBeenCalledWith(file, "synthetic.pdf");
    });
    expect(await screen.findByText(/Uploaded Synthetic Contract.pdf/)).toBeTruthy();
    await waitFor(() => {
      expect(mocks.listDocuments.mock.calls.length).toBeGreaterThanOrEqual(2);
    });
  });

  it("renders malformed document IDs without workspace links", async () => {
    const user = userEvent.setup();
    mocks.listDocuments.mockResolvedValue([{ ...SUMMARY, doc_id: "not-a-doc" }]);
    mocks.uploadDocument.mockResolvedValue({ ...INGESTED, doc_id: "also-not-a-doc" });
    render(<HomeWorkspace />);

    expect(await screen.findByText("Invalid document ID")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Open workspace" })).toBeNull();

    const file = new File(["%PDF-1.7"], "synthetic.pdf", { type: "application/pdf" });
    await user.upload(screen.getByLabelText("PDF file"), file);
    await user.click(screen.getByRole("button", { name: "Upload and ingest" }));
    expect(await screen.findByText("Uploaded document ID is invalid.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Open document workspace" })).toBeNull();
  });

  it("rejects malformed run IDs locally before navigation", async () => {
    const user = userEvent.setup();
    render(<HomeWorkspace />);
    await screen.findByText("0.1.0");
    await user.type(screen.getByLabelText("Workflow run ID"), "not-a-run");
    await user.click(screen.getByRole("button", { name: "Open run" }));
    expect(await screen.findByText(/Enter a run ID/)).toBeTruthy();
  });
});
