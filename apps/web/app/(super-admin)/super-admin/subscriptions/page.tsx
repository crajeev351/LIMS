"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Calendar, Clock, ExternalLink, RefreshCw, Sparkles } from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { RenewalModal } from "@/components/super-admin/RenewalModal";
import type { SubscriptionListItem } from "@lims/shared-types";

export default function SubscriptionsPage() {
  const { admin, logout } = useSuperAdminAuth();

  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  // Renewal Modal state
  const [renewalTarget, setRenewalTarget] = useState<SubscriptionListItem | null>(null);

  const {
    data: subData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "subscriptions", { statusFilter, page, pageSize }],
    queryFn: () =>
      api.getSubscriptions({
        status: statusFilter !== "ALL" ? statusFilter : undefined,
        page,
        page_size: pageSize,
      }),
  });

  const columns: Column<SubscriptionListItem>[] = [
    {
      key: "laboratory_name",
      header: "Laboratory",
      sortable: true,
      render: (sub) => (
        <div>
          <Link
            href={`/super-admin/laboratories/${sub.laboratory_id}`}
            className="font-semibold text-ink hover:text-primary transition flex items-center gap-1.5 text-sm"
          >
            <span>{sub.laboratory_name || "Enrolled Laboratory"}</span>
            <ExternalLink className="w-3 h-3 text-ink-subtle" />
          </Link>
          <div className="text-[11px] font-mono text-ink-subtle mt-0.5">
            ID: {sub.id.slice(0, 8)}...
          </div>
        </div>
      ),
    },
    {
      key: "plan_name",
      header: "Plan & Terms",
      render: (sub) => (
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-ink text-xs">
              {sub.plan_name || "Enterprise Tier"}
            </span>
            {sub.is_trial && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium bg-signal-yellow/15 text-status-warning-ink border border-signal-yellow/40">
                <Sparkles className="w-2.5 h-2.5" />
                Trial
              </span>
            )}
          </div>
          <div className="text-xs text-ink-subtle">
            Duration: {sub.duration_name || "Standard Term"}
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (sub) => <StatusBadge status={sub.status} />,
    },
    {
      key: "start_date",
      header: "Start Date",
      sortable: true,
      render: (sub) => (
        <div className="text-xs text-ink-subtle flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-ink-subtle" />
          {sub.start_date
            ? new Date(sub.start_date).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })
            : "Awaiting activation"}
        </div>
      ),
    },
    {
      key: "end_date",
      header: "Current Expiry Date",
      sortable: true,
      render: (sub) => (
        <div className="text-xs font-medium text-ink flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5 text-ink-subtle" />
          {sub.end_date
            ? new Date(sub.end_date).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })
            : "Not activated"}
        </div>
      ),
    },
    {
      key: "activation_deadline",
      header: "Activation Deadline",
      render: (sub) => (
        <div className="text-xs text-ink-subtle">
          {sub.activation_deadline
            ? new Date(sub.activation_deadline).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })
            : "-"}
        </div>
      ),
    },
    {
      key: "id",
      header: "Actions",
      render: (sub) => (
        <div className="flex items-center gap-2">
          <button
            onClick={() => setRenewalTarget(sub)}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold text-status-success-ink bg-status-success/10 hover:bg-status-success/15 transition border border-status-success/30"
          >
            <RefreshCw className="w-3 h-3" />
            <span>Renew</span>
          </button>
        </div>
      ),
    },
  ];

  return (
    <SuperAdminGuard>
      <DashboardShell
        portalType="super-admin"
        portalTitle="Platform Super Admin"
        navItems={superAdminNavItems}
        userFullName={admin?.fullName}
        userEmail={admin?.email}
        userRole={admin?.role}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-status-success/15 text-status-success-ink border border-status-success/30">
                  Subscription & Billing Operations
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-ink mt-1">
                Subscription Management
              </h1>
              <p className="text-sm text-ink-subtle mt-0.5">
                Central ledger of all commercial subscription agreements, active terms, and renewal
                states.
              </p>
            </div>

            <button
              onClick={() => refetch()}
              disabled={isFetching}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-ink bg-white border border-line hover:bg-surface-muted/40 transition self-start sm:self-auto disabled:opacity-50"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-status-success" : ""}`}
              />
              Refresh Subscriptions
            </button>
          </div>

          {/* Quick Stats Bar */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-ink-subtle">Total Subscriptions</span>
              <p className="text-2xl font-bold text-ink mt-1">{subData?.total || 0}</p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-status-success">Active Licenses</span>
              <p className="text-2xl font-bold text-status-success mt-1">
                {subData?.items.filter((s) => s.status === "ACTIVE").length || 0}
              </p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-status-warning-ink">
                Pending Activation
              </span>
              <p className="text-2xl font-bold text-status-warning-ink mt-1">
                {subData?.items.filter((s) => s.status === "PENDING_ACTIVATION").length || 0}
              </p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-status-error">Expired</span>
              <p className="text-2xl font-bold text-status-error mt-1">
                {subData?.items.filter((s) => s.status === "EXPIRED").length || 0}
              </p>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="bg-surface-subtle border border-line rounded-xl p-4 rounded-2xl border border-line bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
            <div className="flex items-center gap-2 overflow-x-auto pb-1 md:pb-0">
              {["ALL", "ACTIVE", "PENDING_ACTIVATION", "EXPIRED"].map((status) => (
                <button
                  key={status}
                  onClick={() => {
                    setStatusFilter(status);
                    setPage(1);
                  }}
                  className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition shrink-0 ${
                    statusFilter === status
                      ? "bg-primary text-white "
                      : "text-ink-subtle hover:bg-surface-muted hover:text-ink"
                  }`}
                >
                  {status === "ALL" ? "All Subscriptions" : status.replace("_", " ")}
                </button>
              ))}
            </div>
          </div>

          {/* Subscriptions Table */}
          <div className="bg-surface border border-line rounded-xl rounded-2xl border border-line bg-white overflow-hidden">
            <DataTable
              columns={columns}
              data={subData?.items || []}
              isLoading={isLoading}
              currentPage={page}
              pageSize={pageSize}
              totalItems={subData?.total || 0}
              totalPages={subData?.total_pages || Math.ceil((subData?.total || 0) / pageSize) || 1}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No subscriptions found"
              emptyDescription="No subscription records found matching your selection."
            />
          </div>
        </div>

        {/* Renewal Modal */}
        <RenewalModal
          isOpen={!!renewalTarget}
          onClose={() => setRenewalTarget(null)}
          subscription={renewalTarget}
          onSuccess={() => refetch()}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
