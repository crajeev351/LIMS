"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Building2,
  Calendar,
  CalendarClock,
  CheckCircle2,
  CreditCard,
  KeyRound,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell, type NavItem } from "@/components/layout/DashboardShell";
import { SkeletonCard } from "@/components/ui/LoadingState";
import { ErrorState } from "@/components/ui/ErrorState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { DataTable, type Column } from "@/components/ui/DataTable";
import type { RecentActivityItem } from "@lims/shared-types";

const superAdminNavItems: NavItem[] = [
  { label: "Dashboard", href: "/super-admin/dashboard", icon: <Activity className="w-4 h-4" /> },
  {
    label: "Laboratories",
    href: "/super-admin/laboratories",
    icon: <Building2 className="w-4 h-4" />,
  },
  { label: "Licenses", href: "/super-admin/licenses", icon: <KeyRound className="w-4 h-4" /> },
  {
    label: "Subscriptions",
    href: "/super-admin/subscriptions",
    icon: <Calendar className="w-4 h-4" />,
  },
  { label: "Payments", href: "/super-admin/payments", icon: <CreditCard className="w-4 h-4" /> },
  {
    label: "Audit Logs",
    href: "/super-admin/audit-logs",
    icon: <ShieldAlert className="w-4 h-4" />,
  },
];

export default function SuperAdminDashboardPage() {
  const { admin, logout } = useSuperAdminAuth();

  const {
    data: stats,
    isLoading,
    isError,
    error,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "dashboard"],
    queryFn: () => api.getSuperAdminDashboard(),
    refetchInterval: 30000, // Refresh every 30s matching backend cache
  });

  const columns: Column<RecentActivityItem>[] = [
    {
      key: "action",
      header: "Action / Event",
      render: (item) => (
        <div className="flex items-center gap-2">
          <StatusBadge status={item.action} size="sm" />
          <span className="font-semibold text-slate-900 text-xs">
            {item.action.replace(/_/g, " ")}
          </span>
        </div>
      ),
    },
    {
      key: "description",
      header: "Description",
      render: (item) => <span className="text-slate-600 text-xs">{item.description}</span>,
    },
    {
      key: "laboratory_name",
      header: "Laboratory",
      render: (item) => (
        <span className="font-medium text-slate-800 text-xs">
          {item.laboratory_name || "Platform-wide"}
        </span>
      ),
    },
    {
      key: "actor_type",
      header: "Actor",
      render: (item) => (
        <span className="text-2xs font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200">
          {item.actor_type}
        </span>
      ),
    },
    {
      key: "created_at",
      header: "Timestamp",
      render: (item) => (
        <span className="text-2xs text-slate-500 font-mono">
          {new Date(item.created_at).toLocaleString()}
        </span>
      ),
    },
  ];

  return (
    <SuperAdminGuard>
      <DashboardShell
        portalType="super-admin"
        portalTitle="Super Admin"
        navItems={superAdminNavItems}
        userFullName={admin?.fullName}
        userEmail={admin?.email}
        userRole={admin?.role}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Welcome & Actions Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h2 className="text-xl font-bold tracking-tight text-slate-900">
                Platform Operational Overview
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Real-time tenant health, licensing metrics, and recent administrative audit events
              </p>
            </div>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50 shadow-2xs transition"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-primary-600" : ""}`}
                />
                <span>Refresh Stats</span>
              </button>
            </div>
          </div>

          {/* Metric Cards Grid */}
          {isLoading ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {Array.from({ length: 4 }).map((_, i) => (
                <SkeletonCard key={i} />
              ))}
            </div>
          ) : isError ? (
            <ErrorState
              title="Unable to load dashboard indicators"
              message={
                error instanceof Error ? error.message : "Failed to load aggregate statistics"
              }
              onRetry={() => refetch()}
            />
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {/* Card 1: Total Laboratories */}
              <div className="glass-card p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    Total Laboratories
                  </span>
                  <div className="w-8 h-8 rounded-lg bg-blue-50 border border-blue-200/80 text-primary-600 flex items-center justify-center shadow-xs">
                    <Building2 className="w-4 h-4" />
                  </div>
                </div>
                <div className="mt-3">
                  <span className="text-2xl font-bold tracking-tight text-slate-900">
                    {stats?.total_laboratories ?? 0}
                  </span>
                </div>
                <p className="mt-1 text-2xs text-slate-500">Registered clinical lab tenants</p>
              </div>

              {/* Card 2: Active Licenses */}
              <div className="glass-card p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    Active Licenses
                  </span>
                  <div className="w-8 h-8 rounded-lg bg-emerald-50 border border-emerald-200/80 text-emerald-600 flex items-center justify-center shadow-xs">
                    <CheckCircle2 className="w-4 h-4" />
                  </div>
                </div>
                <div className="mt-3">
                  <span className="text-2xl font-bold tracking-tight text-slate-900">
                    {stats?.active_licenses ?? 0}
                  </span>
                </div>
                <p className="mt-1 text-2xs text-emerald-600 font-medium">
                  Redeemed & authorized keys
                </p>
              </div>

              {/* Card 3: Expiring Soon */}
              <div className="glass-card p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    Expiring Soon
                  </span>
                  <div className="w-8 h-8 rounded-lg bg-amber-50 border border-amber-200/80 text-amber-600 flex items-center justify-center shadow-xs">
                    <CalendarClock className="w-4 h-4" />
                  </div>
                </div>
                <div className="mt-3">
                  <span className="text-2xl font-bold tracking-tight text-slate-900">
                    {stats?.expiring_soon ?? 0}
                  </span>
                </div>
                <p className="mt-1 text-2xs text-amber-700 font-medium">Within 30-day window</p>
              </div>

              {/* Card 4: Payments Pending */}
              <div className="glass-card p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    Payments Pending
                  </span>
                  <div className="w-8 h-8 rounded-lg bg-rose-50 border border-rose-200/80 text-rose-600 flex items-center justify-center shadow-xs">
                    <CreditCard className="w-4 h-4" />
                  </div>
                </div>
                <div className="mt-3 flex items-baseline gap-2">
                  <span className="text-2xl font-bold tracking-tight text-slate-900">
                    ₹{stats?.outstanding_amount ?? "0.00"}
                  </span>
                  <span className="text-xs font-semibold text-rose-600">
                    ({stats?.payments_pending_count ?? 0} unverified)
                  </span>
                </div>
                <p className="mt-1 text-2xs text-slate-500">
                  Awaiting Super Admin ledger settlement
                </p>
              </div>
            </div>
          )}

          {/* Recent Platform Activity */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-900 tracking-tight flex items-center gap-2">
                <Activity className="w-4 h-4 text-primary-600" />
                <span>Recent Platform Activity</span>
              </h3>
              {stats?.cached_at && (
                <span className="text-2xs text-slate-400">
                  Cached at {new Date(stats.cached_at).toLocaleTimeString()}
                </span>
              )}
            </div>

            <DataTable
              columns={columns}
              data={stats?.recent_activity || []}
              isLoading={isLoading}
              emptyTitle="No recent platform activity"
              emptyDescription="Audit records and lifecycle events will appear here chronologically."
            />
          </div>
        </div>
      </DashboardShell>
    </SuperAdminGuard>
  );
}
