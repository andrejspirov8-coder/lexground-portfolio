import Link from "next/link";
import type { ReactNode } from "react";

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-4 sm:flex-row sm:items-center sm:justify-between">
          <Link href="/" className="text-lg font-semibold tracking-tight text-slate-900">
            LexGround
          </Link>
          <p className="text-xs text-slate-600">
            Local-only review · Synthetic documents only · Findings require human approval
          </p>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8">{children}</main>
      <footer className="mx-auto max-w-6xl px-4 pb-8 text-xs text-slate-500">
        LexGround does not provide legal advice. Document text is untrusted data; verify
        quotations and citations before relying on any output.
      </footer>
    </div>
  );
}
