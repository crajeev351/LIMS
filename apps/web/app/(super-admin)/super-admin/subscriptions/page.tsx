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
            className="font-semibold text-slate-900 hover:text-emerald-600 transition flex items-center gap-1.5 text-sm"
          >
            <span>{sub.laboratory_name || "Enrolled Laboratory"}</span>
            <ExternalLink className="w-3 h-3 text-slate-400" />
          </Link>
          <div className="text-[11px] font-mono text-slate-400 mt-0.5">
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
            <span className="font-semibold text-slate-900 text-xs">
              {sub.plan_name || "Enterprise Tier"}
            </span>
            {sub.is_trial && (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium bg-amber-50 text-amber-700 border border-amber-200">
                <Sparkles className="w-2.5 h-2.5" />
                Trial
              </span>
            )}
          </div>
          <div className="text-xs text-slate-500">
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
        <div className="text-xs text-slate-600 flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-slate-400" />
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
        <div className="text-xs font-medium text-slate-800 flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5 text-slate-400" />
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
        <div className="text-xs text-slate-500">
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
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold text-emerald-700 bg-emerald-50 hover:bg-emerald-100 transition border border-emerald-200"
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
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-100 text-emerald-800 border border-emerald-200">
                  Subscription & Billing Operations
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Subscription Management
              </h1>
              <p className="text-sm text-slate-500 mt-0.5">
                Central ledger of all commercial subscription agreements, active terms, and renewal
                states.
              </p>
            </div>

            <button
              onClick={() => refetch()}
              disabled={isFetching}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-700 bg-white border border-slate-200 hover:bg-slate-50 shadow-sm transition self-start sm:self-auto disabled:opacity-50"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-emerald-600" : ""}`}
              />
              Refresh Subscriptions
            </button>
          </div>

          {/* Quick Stats Bar */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-slate-500">Total Subscriptions</span>
              <p className="text-2xl font-bold text-slate-900 mt-1">{subData?.total || 0}</p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-emerald-600">Active Licenses</span>
              <p className="text-2xl font-bold text-emerald-600 mt-1">
                {subData?.items.filter((s) => s.status === "ACTIVE").length || 0}
              </p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-amber-600">Pending Activation</span>
              <p className="text-2xl font-bold text-amber-600 mt-1">
                {subData?.items.filter((s) => s.status === "PENDING_ACTIVATION").length || 0}
              </p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-red-600">Expired</span>
              <p className="text-2xl font-bold text-red-600 mt-1">
                {subData?.items.filter((s) => s.status === "EXPIRED").length || 0}
              </p>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="glass-panel p-4 rounded-2xl border border-slate-200/80 bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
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
                      ? "bg-slate-900 text-white shadow-sm"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  {status === "ALL" ? "All Subscriptions" : status.replace("_", " ")}
                </button>
              ))}
            </div>
          </div>

          {/* Subscriptions Table */}
          <div className="glass-card rounded-2xl border border-slate-200/80 bg-white overflow-hidden shadow-sm">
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
