const TONE_CLASSES = {
  neutral: "border-slate-300 bg-slate-100 text-slate-700",
  good: "border-emerald-300 bg-emerald-50 text-emerald-800",
  warn: "border-amber-300 bg-amber-50 text-amber-800",
  bad: "border-red-300 bg-red-50 text-red-800",
  info: "border-sky-300 bg-sky-50 text-sky-800",
} as const;

export type BadgeTone = keyof typeof TONE_CLASSES;

export function StatusBadge({ label, tone = "neutral" }: { label: string; tone?: BadgeTone }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${TONE_CLASSES[tone] ?? TONE_CLASSES.neutral}`}
    >
      {label}
    </span>
  );
}

const RUN_STATUS_TONES: Record<string, BadgeTone> = {
  queued: "info",
  analyzing: "info",
  needs_review: "warn",
  abstained: "warn",
  failed: "bad",
  approved: "good",
  rejected: "bad",
  finalized: "good",
};

export function RunStatusBadge({ status }: { status: string }) {
  return <StatusBadge label={status.replaceAll("_", " ")} tone={RUN_STATUS_TONES[status] ?? "neutral"} />;
}

const ANALYSIS_STATUS_TONES: Record<string, BadgeTone> = {
  answered: "good",
  abstained: "warn",
  generation_failed: "bad",
  verification_failed: "bad",
};

export function AnalysisStatusBadge({ status }: { status: string }) {
  return (
    <StatusBadge
      label={status.replaceAll("_", " ")}
      tone={ANALYSIS_STATUS_TONES[status] ?? "neutral"}
    />
  );
}

const INDEX_STATUS_TONES: Record<string, BadgeTone> = {
  pending: "neutral",
  indexing: "info",
  ready: "good",
  failed: "bad",
};

export function IndexStatusBadge({ state }: { state: string }) {
  return (
    <StatusBadge label={state} tone={INDEX_STATUS_TONES[state] ?? "neutral"} />
  );
}
