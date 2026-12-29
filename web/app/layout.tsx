import type { Metadata } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";

import "./globals.css";
import { AppShell } from "@/components/app-shell";

export const metadata: Metadata = {
  title: "LexGround — Local legal document review",
  description: "Local-first, source-grounded review for synthetic legal documents.",
};

/**
 * The middleware emits a fresh CSP nonce per request. Reading request headers
 * here forces dynamic rendering so Next.js can attach that nonce to its
 * rendered script tags instead of serving statically prerendered HTML.
 */
export const dynamic = "force-dynamic";

export default async function RootLayout({ children }: { children: ReactNode }) {
  await headers();
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
