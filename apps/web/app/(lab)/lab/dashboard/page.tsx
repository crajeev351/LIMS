"use client";

import {
  Activity,
  Building2,
  CalendarCheck2,
  FileText,
  FlaskConical,
  Settings,
  ShieldCheck,
  Users,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell, type NavItem } from "@/components/layout/DashboardShell";
import { StatusBadge } from "@/components/ui/StatusBadge";

const labNavItems: NavItem[] = [
  { label: "Overview", href: "/lab/dashboard", icon: <FlaskConical className="w-4 h-4" /> },
  { label: "Diagnostic Tests", href: "/lab/tests", icon: <Activity className="w-4 h-4" /> },
  { label: "Patients", href: "/lab/patients", icon: <Users className="w-4 h-4" /> },
  { label: "Reports", href: "/lab/reports", icon: <FileText className="w-4 h-4" /> },
  { label: "Lab Settings", href: "/lab/settings", icon: <Settings className="w-4 h-4" /> },
];

export default function LabDashboardPage() {
  const { user, laboratory, subscription, logout } = useLabAuth();

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Lab Administrator"}
        userEmail={user?.email || "lab@imperium.local"}
        userRole={user?.role || "LAB_ADMIN"}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Laboratory Banner */}
          <div className="glass-card p-6 bg-gradient-to-r from-white via-white/90 to-teal-50/40">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <h2 className="text-xl font-bold tracking-tight text-slate-900">
                    {laboratory?.name || "Apex Molecular Laboratory"}
                  </h2>
                  <StatusBadge status={laboratory?.status || "ACTIVE"} size="sm" />
                </div>
                <p className="text-xs text-slate-500 flex items-center gap-2">
                  <span>
                    Tenant Reference: {user?.tenantId ? user.tenantId.slice(0, 8) : "Active Tenant"}
                  </span>
                  <span>•</span>
                  <span>Official Email: {laboratory?.official_email || user?.email}</span>
                </p>
              </div>

              <div className="flex items-center gap-3">
                <div className="px-3.5 py-2 rounded-xl bg-white border border-slate-200 shadow-2xs text-right">
                  <span className="text-2xs font-semibold text-slate-400 block uppercase tracking-wider">
                    Subscription Tier
                  </span>
                  <span className="text-xs font-bold text-slate-900">
                    {subscription?.plan_name || "Diagnostic Standard"}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="glass-card p-5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Access Status
                </span>
                <div className="w-8 h-8 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center border border-emerald-200/80">
                  <ShieldCheck className="w-4 h-4" />
                </div>
              </div>
              <div className="mt-3">
                <span className="text-2xl font-bold tracking-tight text-emerald-700">
                  Authorized
                </span>
              </div>
              <p className="mt-1 text-2xs text-slate-500">Row-Level Security Active</p>
            </div>

            <div className="glass-card p-5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Active Subscription
                </span>
                <div className="w-8 h-8 rounded-lg bg-blue-50 text-primary-600 flex items-center justify-center border border-blue-200/80">
                  <CalendarCheck2 className="w-4 h-4" />
                </div>
              </div>
              <div className="mt-3">
                <span className="text-2xl font-bold tracking-tight text-slate-900">Active</span>
              </div>
              <p className="mt-1 text-2xs text-slate-500">
                Valid until{" "}
                {subscription?.end_date
                  ? new Date(subscription.end_date).toLocaleDateString()
                  : "Active Period"}
              </p>
            </div>

            <div className="glass-card p-5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Facility Unit
                </span>
                <div className="w-8 h-8 rounded-lg bg-teal-50 text-teal-700 flex items-center justify-center border border-teal-200/80">
                  <Building2 className="w-4 h-4" />
                </div>
              </div>
              <div className="mt-3">
                <span className="text-2xl font-bold tracking-tight text-slate-900">Main Lab</span>
              </div>
              <p className="mt-1 text-2xs text-slate-500">Primary Registered Premises</p>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
