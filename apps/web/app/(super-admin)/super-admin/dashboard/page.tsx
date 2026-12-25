"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Building2,
  CalendarClock,
  CheckCircle2,
  CreditCard,
  RefreshCw,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { SkeletonCard } from "@/components/ui/LoadingState";
import { ErrorState } from "@/components/ui/ErrorState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { DataTable, type Column } from "@/components/ui/DataTable";
import type { RecentActivityItem } from "@lims/shared-types";

import { superAdminNavItems } from "@/modules/super-admin/navigation";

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
          <span className="font-semibold text-ink text-xs">{item.action.replace(/_/g, " ")}</span>
        </div>
      ),
    },
    {
      key: "description",
      header: "Description",
      render: (item) => <span className="text-ink-subtle text-xs">{item.description}</span>,
    },
    {
      key: "laboratory_name",
      header: "Laboratory",
      render: (item) => (
        <span className="font-medium text-ink text-xs">
          {item.laboratory_name || "Platform-wide"}
        </span>
      ),
    },
    {
      key: "actor_type",
      header: "Actor",
      render: (item) => (
        <span className="text-2xs font-semibold px-2 py-0.5 rounded bg-surface-muted text-ink-subtle border border-line">
          {item.actor_type}
        </span>
      ),
    },
    {
      key: "created_at",
      header: "Timestamp",
      render: (item) => (
        <span className="text-2xs text-ink-subtle font-mono">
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
              <h2 className="text-xl font-bold tracking-tight text-ink">
                Platform Operational Overview
              </h2>
              <p className="text-xs text-ink-subtle mt-0.5">
                Real-time tenant health, licensing metrics, and recent administrative audit events
              </p>
            </div>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-line bg-white text-xs font-semibold text-ink hover:bg-surface-muted  transition-colors"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${
                    isFetching ? "animate-spin text-primary" : "text-ink-subtle"
                  }`}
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
              <div className="bg-surface border border-line rounded-xl p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-ink-subtle uppercase tracking-wider">
                    Total Laboratories
                  </span>
                  <div className="w-8 h-8 rounded-lg bg-primary/10 border border-primary/20 text-primary flex items-center justify-center ">
                    <Building2 className="w-4 h-4" />
                  </div>
                </div>
                <div className="mt-3">
                  <span className="text-2xl font-bold tracking-tight text-ink">
                    {stats?.total_laboratories ?? 0}
                  </span>
                </div>
                <p className="mt-1 text-2xs text-ink-subtle">Registered clinical lab tenants</p>
              </div>

              {/* Card 2: Active Licenses */}
              <div className="bg-surface border border-line rounded-xl p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-ink-subtle uppercase tracking-wider">
                    Active Licenses
                  </span>
                  <div className="w-8 h-8 rounded-lg bg-primary/10 border border-primary/20 text-primary flex items-center justify-center ">
                    <CheckCircle2 className="w-4 h-4" />
                  </div>
                </div>
                <div className="mt-3">
                  <span className="text-2xl font-bold tracking-tight text-ink">
                    {stats?.active_licenses ?? 0}
                  </span>
                </div>
                <p className="mt-1 text-2xs text-primary font-medium">Redeemed & authorized keys</p>
              </div>

              {/* Card 3: Expiring Soon */}
              <div className="bg-surface border border-line rounded-xl p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-ink-subtle uppercase tracking-wider">
                    Expiring Soon
                  </span>
                  <div className="w-8 h-8 rounded-lg bg-signal-yellow/15 border border-signal-yellow/30 text-status-warning-ink flex items-center justify-center ">
                    <CalendarClock className="w-4 h-4" />
                  </div>
                </div>
                <div className="mt-3">
                  <span className="text-2xl font-bold tracking-tight text-ink">
                    {stats?.expiring_soon ?? 0}
                  </span>
                </div>
                <p className="mt-1 text-2xs text-status-warning-ink font-medium">
                  Within 30-day window
                </p>
              </div>

              {/* Card 4: Payments Pending */}
              <div className="bg-surface border border-line rounded-xl p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-ink-subtle uppercase tracking-wider">
                    Payments Pending
                  </span>
                  <div className="w-8 h-8 rounded-lg bg-signal-yellow/15 border border-signal-yellow/30 text-status-warning-ink flex items-center justify-center ">
                    <CreditCard className="w-4 h-4" />
                  </div>
                </div>
                <div className="mt-3 flex items-baseline gap-2">
                  <span className="text-2xl font-bold tracking-tight text-ink">
                    ₹{stats?.outstanding_amount ?? "0.00"}
                  </span>
                  <span className="text-xs font-semibold text-status-warning-ink">
                    ({stats?.payments_pending_count ?? 0} unverified)
                  </span>
                </div>
                <p className="mt-1 text-2xs text-ink-subtle">
                  Awaiting Super Admin ledger settlement
                </p>
              </div>
            </div>
          )}

          {/* Recent Platform Activity */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-ink tracking-tight flex items-center gap-2">
                <Activity className="w-4 h-4 text-primary" />
                <span>Recent Platform Activity</span>
              </h3>
              {stats?.cached_at && (
                <span className="text-2xs text-ink-subtle">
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
