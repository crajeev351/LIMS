import type { ReactNode } from "react";
import Link from "next/link";
import { Activity, Shield } from "lucide-react";
import { env } from "@/lib/env";

export interface ShellProps {
  children: ReactNode;
}

export function Shell({ children }: ShellProps) {
  const isDev = env.NEXT_PUBLIC_APP_ENV === "development";

  return (
    <div className="min-h-screen flex flex-col bg-surface-muted/40 text-ink font-sans">
      {/* Top Application Header */}
      <header className="sticky top-0 z-40 w-full border-b border-line bg-white/95 ">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="flex items-center gap-2 font-bold text-lg text-ink tracking-tight"
            >
              <div className="w-8 h-8 rounded-lg bg-primary text-white flex items-center justify-center">
                <Activity className="w-5 h-5" />
              </div>
              <span>{env.NEXT_PUBLIC_APP_NAME}</span>
            </Link>
            <span className="text-xs font-semibold uppercase px-2 py-0.5 rounded-full bg-surface-muted text-ink border border-line">
              {env.NEXT_PUBLIC_APP_ENV}
            </span>
          </div>

          <div className="flex items-center gap-4 text-sm font-medium">
            {isDev && (
              <Link
                href="/dev-demo"
                className="text-xs px-2.5 py-1 rounded bg-surface-muted text-ink hover:bg-surface-muted/80 transition"
              >
                Dev Form Demo
              </Link>
            )}
            <div className="flex items-center gap-1.5 text-xs text-ink-subtle">
              <Shield className="w-3.5 h-3.5 text-status-success" />
              <span className="text-ink">TLS / Secure Transport</span>
            </div>
          </div>
        </div>
      </header>

      {/* Main Page Content */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">{children}</main>

      {/* Global Enterprise Footer */}
      <footer className="border-t border-line bg-white py-6">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between text-xs text-ink-muted gap-2">
          <p>© {new Date().getFullYear()} Imperium Official. All rights reserved.</p>
          <p className="font-mono">Baseline Foundation v0.1.0 • Multi-Tenant LIMS</p>
        </div>
      </footer>
    </div>
  );
}
