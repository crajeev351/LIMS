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
    <div className="min-h-screen flex flex-col bg-[#EDF0F3]/40 text-[#0E0E0F] font-sans">
      {/* Top Application Header */}
      <header className="sticky top-0 z-40 w-full border-b border-[#EDF0F3] bg-white/95 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="flex items-center gap-2 font-bold text-lg text-[#0E0E0F] tracking-tight"
            >
              <div className="w-8 h-8 rounded-lg bg-[#003EED] text-white flex items-center justify-center">
                <Activity className="w-5 h-5" />
              </div>
              <span>{env.NEXT_PUBLIC_APP_NAME}</span>
            </Link>
            <span className="text-xs font-semibold uppercase px-2 py-0.5 rounded-full bg-[#EDF0F3] text-[#0E0E0F] border border-[#EDF0F3]">
              {env.NEXT_PUBLIC_APP_ENV}
            </span>
          </div>

          <div className="flex items-center gap-4 text-sm font-medium">
            {isDev && (
              <Link
                href="/dev-demo"
                className="text-xs px-2.5 py-1 rounded bg-[#EDF0F3] text-[#0E0E0F] hover:bg-[#EDF0F3]/80 transition"
              >
                Dev Form Demo
              </Link>
            )}
            <div className="flex items-center gap-1.5 text-xs text-[#8794A2]">
              <Shield className="w-3.5 h-3.5 text-[#10B981]" />
              <span className="text-[#0E0E0F]">TLS / Secure Transport</span>
            </div>
          </div>
        </div>
      </header>

      {/* Main Page Content */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">{children}</main>

      {/* Global Enterprise Footer */}
      <footer className="border-t border-slate-200 bg-white py-6">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-500 gap-2">
          <p>© {new Date().getFullYear()} Imperium Official. All rights reserved.</p>
          <p className="font-mono">Baseline Foundation v0.1.0 • Multi-Tenant LIMS</p>
        </div>
      </footer>
    </div>
  );
}
