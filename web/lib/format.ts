/** Deterministic, dependency-free display and identifier helpers. */

const DOCUMENT_ID_PATTERN = /^doc_[0-9a-f]{64}$/;
const RUN_ID_PATTERN = /^run_[0-9a-f]{32}$/;

export function isDocumentId(value: string): boolean {
  return DOCUMENT_ID_PATTERN.test(value);
}

export function isRunId(value: string): boolean {
  return RUN_ID_PATTERN.test(value);
}

export function formatTimestamp(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return `${parsed.toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) {
    return "—";
  }
  if (bytes < 1024) {
    return `${Math.trunc(bytes)} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatScore(score: number): string {
  if (!Number.isFinite(score)) {
    return "—";
  }
  return score.toFixed(4);
}

export function formatPercent(value: number): string {
  if (!Number.isFinite(value) || value < 0 || value > 1) {
    return "—";
  }
  return `${(value * 100).toFixed(1)}%`;
}

export function formatOptionalNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return Number.isInteger(value) ? String(value) : value.toFixed(3);
}
