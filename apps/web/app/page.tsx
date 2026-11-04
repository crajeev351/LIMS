import Link from "next/link";
import {
  Activity,
  ArrowRight,
  Building2,
  CheckCircle2,
  Cpu,
  Database,
  FlaskConical,
  Server,
  Shield,
} from "lucide-react";
import { env } from "@/lib/env";

export default function HomePage() {
  const isDev = env.NEXT_PUBLIC_APP_ENV === "development";

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900 font-sans">
      {/* Top Application Header */}
      <header className="sticky top-0 z-40 w-full border-b border-slate-200/80 bg-white/95 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="flex items-center gap-2.5 font-bold text-lg text-slate-900 tracking-tight"
            >
              <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-primary-600 to-primary-700 text-white flex items-center justify-center shadow-xs">
                <Activity className="w-5 h-5" />
              </div>
              <span>{env.NEXT_PUBLIC_APP_NAME}</span>
            </Link>
            <span
              className={`text-2xs font-semibold uppercase px-2.5 py-0.5 rounded-full border shadow-2xs ${
                env.NEXT_PUBLIC_APP_ENV === "production"
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : env.NEXT_PUBLIC_APP_ENV === "staging"
                    ? "bg-amber-50 text-amber-700 border-amber-200"
                    : "bg-blue-50 text-blue-700 border-blue-200"
              }`}
            >
              {env.NEXT_PUBLIC_APP_ENV}
            </span>
          </div>

          <div className="flex items-center gap-4 text-xs font-medium">
            {isDev && (
              <Link
                href="/dev-demo"
                className="text-xs px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200 transition border border-slate-200/80"
              >
                Dev Form Demo
              </Link>
            )}
            <div className="flex items-center gap-1.5 text-xs text-slate-500">
              <Shield className="w-3.5 h-3.5 text-emerald-600" />
              <span>TLS / Secure Transport</span>
            </div>
          </div>
        </div>
      </header>

      {/* Main Gateway */}
      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-12 space-y-10">
        {/* Platform Banner */}
        <div className="glass-card p-8 bg-gradient-to-br from-white via-white/95 to-slate-50/60 shadow-md">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-50 text-emerald-700 text-xs font-semibold mb-4 border border-emerald-200">
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>Next.js Baseline Initialized</span>
          </div>
          <h1 className="text-3xl font-extrabold text-slate-900 tracking-tight sm:text-4xl">
            {env.NEXT_PUBLIC_APP_NAME}
          </h1>
          <p className="mt-3 text-slate-600 leading-relaxed text-sm max-w-2xl">
            Enterprise Multi-Tenant Laboratory Information Management System. Choose your authorized
            portal to access platform administration or laboratory diagnostic operations.
          </p>
        </div>

        {/* Portals Section */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Portal 1: Super Admin */}
          <Link
            href="/super-admin/dashboard"
            className="group glass-card p-7 hover:border-primary-300 hover:shadow-lg transition-all duration-200 flex flex-col justify-between"
          >
            <div className="space-y-4">
              <div className="w-12 h-12 rounded-xl bg-blue-50 border border-blue-200 text-primary-600 flex items-center justify-center shadow-xs group-hover:scale-105 transition-transform">
                <Building2 className="w-6 h-6" />
              </div>
              <div>
                <span className="text-2xs font-bold uppercase tracking-wider text-primary-600 block">
                  Platform Administration
                </span>
                <h3 className="text-xl font-bold text-slate-900 tracking-tight mt-1">
                  Super Admin Portal
                </h3>
                <p className="text-xs text-slate-500 mt-2 leading-relaxed">
                  Laboratory onboarding, 16-digit license issuance, subscription management,
                  financial ledgers, suspension controls, and platform audit logs.
                </p>
              </div>
            </div>

            <div className="mt-6 flex items-center gap-2 text-xs font-semibold text-primary-600 group-hover:text-primary-700">
              <span>Open Super Admin Workspace</span>
              <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
            </div>
          </Link>

          {/* Portal 2: Laboratory Portal */}
          <Link
            href="/lab/dashboard"
            className="group glass-card p-7 hover:border-teal-300 hover:shadow-lg transition-all duration-200 flex flex-col justify-between"
          >
            <div className="space-y-4">
              <div className="w-12 h-12 rounded-xl bg-teal-50 border border-teal-200 text-teal-700 flex items-center justify-center shadow-xs group-hover:scale-105 transition-transform">
                <FlaskConical className="w-6 h-6" />
              </div>
              <div>
                <span className="text-2xs font-bold uppercase tracking-wider text-teal-700 block">
                  Clinical Diagnostics
                </span>
                <h3 className="text-xl font-bold text-slate-900 tracking-tight mt-1">
                  Laboratory Portal
                </h3>
                <p className="text-xs text-slate-500 mt-2 leading-relaxed">
                  Tenant workspace for registered pathologists, laboratory technicians, and
                  administrators. Protected by PostgreSQL Row-Level Security.
                </p>
              </div>
            </div>

            <div className="mt-6 flex items-center gap-2 text-xs font-semibold text-teal-700 group-hover:text-teal-800">
              <span>Open Laboratory Workspace</span>
              <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
            </div>
          </Link>
        </div>

        {/* System Architecture Indicators */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="glass-card-solid p-5">
            <div className="w-8 h-8 rounded-lg bg-blue-50 text-primary-600 flex items-center justify-center mb-3">
              <Server className="w-4 h-4" />
            </div>
            <h4 className="font-semibold text-slate-900 text-xs">Target API Endpoint</h4>
            <p className="mt-1 text-2xs text-slate-500 font-mono truncate">
              {env.NEXT_PUBLIC_API_URL}
            </p>
          </div>

          <div className="glass-card-solid p-5">
            <div className="w-8 h-8 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center mb-3">
              <Cpu className="w-4 h-4" />
            </div>
            <h4 className="font-semibold text-slate-900 text-xs">Runtime Environment</h4>
            <p className="mt-1 text-2xs text-slate-500 uppercase font-mono">
              {env.NEXT_PUBLIC_APP_ENV}
            </p>
          </div>

          <div className="glass-card-solid p-5">
            <div className="w-8 h-8 rounded-lg bg-purple-50 text-purple-600 flex items-center justify-center mb-3">
              <Database className="w-4 h-4" />
            </div>
            <h4 className="font-semibold text-slate-900 text-xs">Token Storage Policy</h4>
            <p className="mt-1 text-2xs text-slate-500">In-Memory Only (Zero localStorage)</p>
          </div>
        </div>
      </main>

      {/* Global Enterprise Footer */}
      <footer className="border-t border-slate-200 bg-white py-6">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-500 gap-2">
          <p>© {new Date().getFullYear()} Imperium Official. All rights reserved.</p>
          <p className="font-mono">Level L1.11 • Enterprise Platform Foundations</p>
        </div>
      </footer>
    </div>
  );
}
