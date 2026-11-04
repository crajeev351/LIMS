"use client";

import {
  Building2,
  CalendarCheck2,
  CheckCircle2,
  FlaskConical,
  LogOut,
  Mail,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { StatusBadge } from "@/components/ui/StatusBadge";

export default function LabDashboardPage() {
  const { user, laboratory, subscription, logout } = useLabAuth();

  const formattedExpiry = subscription?.end_date
    ? new Date(subscription.end_date).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "Active Subscription Period";

  return (
    <LabGuard>
      <div className="min-h-screen bg-slate-50 font-sans flex flex-col">
        {/* Top Navigation Bar */}
        <header className="sticky top-0 z-40 bg-white/95 border-b border-slate-200 backdrop-blur-md">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-clinical-teal to-teal-700 text-white flex items-center justify-center shadow-sm">
                <FlaskConical className="w-5 h-5" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h1 className="text-base font-bold text-slate-900 tracking-tight">
                    {laboratory?.name || "Apex Molecular Laboratory"}
                  </h1>
                  <StatusBadge status={laboratory?.status || "ACTIVE"} size="sm" />
                </div>
                <span className="text-2xs font-semibold text-slate-500 uppercase tracking-wider block">
                  Laboratory Workspace • Tenant{" "}
                  {user?.tenantId ? user.tenantId.slice(0, 8) : "Active"}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-4">
              <div className="hidden sm:flex flex-col text-right">
                <span className="text-xs font-bold text-slate-900">
                  {user?.fullName || "Laboratory Administrator"}
                </span>
                <span className="text-2xs text-slate-500">
                  {user?.email || "lab@imperium.local"}
                </span>
              </div>

              <button
                type="button"
                onClick={logout}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50 transition shadow-2xs"
              >
                <LogOut className="w-3.5 h-3.5 text-slate-500" />
                <span>Sign Out</span>
              </button>
            </div>
          </div>
        </header>

        {/* Main Workspace Body */}
        <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
          {/* Activation Complete Banner */}
          <div className="glass-card p-6 bg-gradient-to-r from-white via-white/95 to-teal-50/40 border border-teal-200/80">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-start gap-4">
                <div className="w-12 h-12 rounded-2xl bg-teal-50 border border-teal-200 text-teal-700 flex items-center justify-center shrink-0 shadow-2xs">
                  <CheckCircle2 className="w-6 h-6" />
                </div>
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="inline-block px-2.5 py-0.5 rounded-full text-2xs font-bold bg-teal-100/80 text-teal-800 border border-teal-200 uppercase tracking-wider">
                      Activation complete
                    </span>
                  </div>
                  <h2 className="text-xl font-bold tracking-tight text-slate-900">
                    Diagnostic Facility Ready & Authenticated
                  </h2>
                  <p className="text-xs text-slate-600 max-w-2xl leading-relaxed">
                    Your single-use license activation is finalized, tenant row-level security is
                    active, and the primary administrator identity is verified. Laboratory
                    operational modules will unlock in subsequent clinical integration phases.
                  </p>
                </div>
              </div>

              <div className="shrink-0">
                <div className="px-4 py-2.5 rounded-xl bg-white border border-slate-200 shadow-2xs text-center sm:text-right">
                  <span className="text-2xs font-semibold text-slate-400 block uppercase tracking-wider">
                    Subscription Tier
                  </span>
                  <span className="text-sm font-bold text-slate-900">
                    {subscription?.plan_name || "Diagnostic Standard"}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
            <div className="glass-card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Access Status
                </span>
                <div className="w-8 h-8 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center border border-emerald-200/80">
                  <ShieldCheck className="w-4 h-4" />
                </div>
              </div>
              <div>
                <span className="text-2xl font-bold tracking-tight text-emerald-700">
                  Authorized
                </span>
              </div>
              <p className="text-2xs text-slate-500">Multi-Tenant Row-Level Security Enforced</p>
            </div>

            <div className="glass-card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Active Subscription
                </span>
                <div className="w-8 h-8 rounded-lg bg-blue-50 text-primary-600 flex items-center justify-center border border-blue-200/80">
                  <CalendarCheck2 className="w-4 h-4" />
                </div>
              </div>
              <div>
                <span className="text-2xl font-bold tracking-tight text-slate-900">
                  {subscription?.status || "ACTIVE"}
                </span>
              </div>
              <p className="text-2xs text-slate-500">Valid through {formattedExpiry}</p>
            </div>

            <div className="glass-card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Facility Unit
                </span>
                <div className="w-8 h-8 rounded-lg bg-teal-50 text-teal-700 flex items-center justify-center border border-teal-200/80">
                  <Building2 className="w-4 h-4" />
                </div>
              </div>
              <div>
                <span className="text-2xl font-bold tracking-tight text-slate-900">
                  Main Facility
                </span>
              </div>
              <p className="text-2xs text-slate-500">Registered Laboratory Unit</p>
            </div>
          </div>

          {/* Account Profile Details */}
          <div className="glass-card p-6 space-y-4">
            <h3 className="text-sm font-bold text-slate-900 uppercase tracking-wider flex items-center gap-2">
              <UserCheck className="w-4 h-4 text-teal-700" />
              <span>Registered Laboratory Identity Details</span>
            </h3>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/60 space-y-2">
                <div className="flex justify-between py-1 border-b border-slate-200/60">
                  <span className="text-slate-500">Facility Code</span>
                  <span className="font-semibold text-slate-900 font-mono">
                    {user?.tenantId ? user.tenantId.slice(0, 12).toUpperCase() : "FAC-01"}
                  </span>
                </div>
                <div className="flex justify-between py-1 border-b border-slate-200/60">
                  <span className="text-slate-500">Official Contact Email</span>
                  <span className="font-semibold text-slate-900 flex items-center gap-1">
                    <Mail className="w-3 h-3 text-slate-400" />
                    <span>{laboratory?.official_email || user?.email || "—"}</span>
                  </span>
                </div>
                <div className="flex justify-between py-1">
                  <span className="text-slate-500">Tenant Reference UUID</span>
                  <span className="font-mono text-2xs text-slate-700">
                    {user?.tenantId || "Provisioned"}
                  </span>
                </div>
              </div>

              <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/60 space-y-2">
                <div className="flex justify-between py-1 border-b border-slate-200/60">
                  <span className="text-slate-500">Primary Administrator</span>
                  <span className="font-semibold text-slate-900">{user?.fullName || "—"}</span>
                </div>
                <div className="flex justify-between py-1 border-b border-slate-200/60">
                  <span className="text-slate-500">Administrator Email</span>
                  <span className="font-semibold text-slate-900">{user?.email || "—"}</span>
                </div>
                <div className="flex justify-between py-1">
                  <span className="text-slate-500">Assigned Access Role</span>
                  <span className="font-semibold text-teal-800">{user?.role || "LAB_ADMIN"}</span>
                </div>
              </div>
            </div>
          </div>
        </main>
      </div>
    </LabGuard>
  );
}
