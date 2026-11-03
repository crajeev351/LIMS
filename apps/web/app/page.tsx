import Link from "next/link";
import { CheckCircle2, Server, Cpu, Database } from "lucide-react";
import { env } from "@/lib/env";

export default function HomePage() {
  return (
    <div className="max-w-3xl mx-auto space-y-8">
      {/* Platform Banner */}
      <div className="bg-white border border-slate-200 rounded-xl p-8 shadow-sm">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-50 text-emerald-700 text-xs font-semibold mb-4 border border-emerald-200">
          <CheckCircle2 className="w-3.5 h-3.5" />
          <span>Next.js Baseline Initialized</span>
        </div>
        <h1 className="text-2xl font-bold text-slate-900 tracking-tight sm:text-3xl">
          {env.NEXT_PUBLIC_APP_NAME}
        </h1>
        <p className="mt-2 text-slate-600 leading-relaxed text-sm">
          Frontend client skeleton initialized with Next.js App Router, strict TypeScript, Tailwind
          CSS, TanStack Query, and centralized API client. Zero business screens or mock dashboards
          exist.
        </p>
      </div>

      {/* System Status Architecture Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-white border border-slate-200 rounded-lg p-5">
          <div className="w-8 h-8 rounded-md bg-blue-50 text-blue-600 flex items-center justify-center mb-3">
            <Server className="w-4 h-4" />
          </div>
          <h3 className="font-semibold text-slate-900 text-sm">Target API Endpoint</h3>
          <p className="mt-1 text-xs text-slate-500 font-mono truncate">
            {env.NEXT_PUBLIC_API_URL}
          </p>
        </div>

        <div className="bg-white border border-slate-200 rounded-lg p-5">
          <div className="w-8 h-8 rounded-md bg-emerald-50 text-emerald-600 flex items-center justify-center mb-3">
            <Cpu className="w-4 h-4" />
          </div>
          <h3 className="font-semibold text-slate-900 text-sm">Runtime Environment</h3>
          <p className="mt-1 text-xs text-slate-500 uppercase font-mono">
            {env.NEXT_PUBLIC_APP_ENV}
          </p>
        </div>

        <div className="bg-white border border-slate-200 rounded-lg p-5">
          <div className="w-8 h-8 rounded-md bg-purple-50 text-purple-600 flex items-center justify-center mb-3">
            <Database className="w-4 h-4" />
          </div>
          <h3 className="font-semibold text-slate-900 text-sm">Token Storage Policy</h3>
          <p className="mt-1 text-xs text-slate-500">In-Memory / HttpOnly (No localStorage)</p>
        </div>
      </div>

      {/* Dev Route Navigation */}
      {env.NEXT_PUBLIC_APP_ENV === "development" && (
        <div className="bg-slate-100/80 border border-slate-200 rounded-lg p-4 flex items-center justify-between text-xs">
          <span className="text-slate-600">
            Developer Form Verification (React Hook Form + Zod + TanStack Query):
          </span>
          <Link
            href="/dev-demo"
            className="font-medium text-primary-600 hover:text-primary-700 underline"
          >
            Launch Dev Demo &rarr;
          </Link>
        </div>
      )}
    </div>
  );
}
