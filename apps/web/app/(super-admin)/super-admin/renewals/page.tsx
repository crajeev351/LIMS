"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AlertCircle, Calendar, Clock, ExternalLink, Flame, RefreshCw } from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { RenewalModal } from "@/components/super-admin/RenewalModal";
import type { SubscriptionListItem } from "@lims/shared-types";

export default function RenewalManagementPage() {
  const { admin, logout } = useSuperAdminAuth();

  const [activeTab, setActiveTab] = useState<"EXPIRING_30" | "CRITICAL_7" | "EXPIRED" | "ALL">(
    "EXPIRING_30"
  );
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  // Renewal Modal target
  const [renewalTarget, setRenewalTarget] = useState<SubscriptionListItem | null>(null);

  const {
    data: subData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "subscriptions", "all-for-renewals"],
    queryFn: () =>
      api.getSubscriptions({
        page: 1,
        page_size: 100,
      }),
  });

  const now = new Date();

  // Filter subscriptions based on tab
  const allItems = subData?.items || [];
  const filteredItems = allItems.filter((sub) => {
    if (!sub.end_date) return false;
    const expiry = new Date(sub.end_date);
    const diffMs = expiry.getTime() - now.getTime();
    const diffDays = Math.ceil(diffMs / (1000 * 60 * 60 * 24));

    if (activeTab === "EXPIRING_30") {
      return diffDays > 0 && diffDays <= 30;
    }
    if (activeTab === "CRITICAL_7") {
      return diffDays > 0 && diffDays <= 7;
    }
    if (activeTab === "EXPIRED") {
      return diffDays <= 0 || sub.status === "EXPIRED";
    }
    return true;
  });

  // Client pagination
  const paginatedItems = filteredItems.slice((page - 1) * pageSize, page * pageSize);

  const getDaysRemainingLabel = (endDateStr?: string | null) => {
    if (!endDateStr) return <span className="text-slate-400">N/A</span>;
    const expiry = new Date(endDateStr);
    const diffDays = Math.ceil((expiry.getTime() - now.getTime()) / (1000 * 60 * 60 * 24));

    if (diffDays < 0) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-red-100 text-red-800 border border-red-200">
          <AlertCircle className="w-3 h-3" />
          Expired {Math.abs(diffDays)}d ago
        </span>
      );
    }
    if (diffDays <= 7) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-amber-100 text-amber-800 border border-amber-200">
          <Flame className="w-3 h-3 text-amber-600" />
          {diffDays} days left
        </span>
      );
    }
    if (diffDays <= 30) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-blue-50 text-blue-700 border border-blue-200">
          <Clock className="w-3 h-3 text-blue-500" />
          {diffDays} days left
        </span>
      );
    }
    return <span className="text-xs text-slate-600">{diffDays} days left</span>;
  };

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
          <div className="text-[11px] text-slate-400 font-mono mt-0.5">
            Plan: {sub.plan_name || "Standard Enterprise"}
          </div>
        </div>
      ),
    },
    {
      key: "end_date_window",
      header: "Urgency / Window",
      render: (sub) => getDaysRemainingLabel(sub.end_date),
    },
    {
      key: "end_date",
      header: "Expiry Date",
      sortable: true,
      render: (sub) => (
        <div className="text-xs font-medium text-slate-800 flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-slate-400" />
          {sub.end_date
            ? new Date(sub.end_date).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })
            : "N/A"}
        </div>
      ),
    },
    {
      key: "status",
      header: "Subscription Status",
      render: (sub) => <StatusBadge status={sub.status} />,
    },
    {
      key: "id",
      header: "Actions",
      render: (sub) => (
        <button
          onClick={() => setRenewalTarget(sub)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-700 shadow-sm transition"
        >
          <RefreshCw className="w-3 h-3" />
          <span>Process Renewal</span>
        </button>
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
                  Lifecycle Retention & Expiry Desk
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Renewal Management
              </h1>
              <p className="text-sm text-slate-500 mt-0.5">
                Proactively monitor expiring subscriptions, automate grace period policies, and
                process extension contracts.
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
              Refresh Expiry Queue
            </button>
          </div>

          {/* Tab Navigation */}
          <div className="glass-panel p-2 rounded-2xl border border-slate-200/80 bg-white flex flex-wrap gap-2">
            <button
              onClick={() => {
                setActiveTab("EXPIRING_30");
                setPage(1);
              }}
              className={`px-4 py-2 text-xs font-semibold rounded-xl transition flex items-center gap-2 ${
                activeTab === "EXPIRING_30"
                  ? "bg-slate-900 text-white shadow-sm"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              <Clock className="w-3.5 h-3.5" />
              <span>Expiring Soon (&lt; 30 Days)</span>
              <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-slate-800 text-slate-200">
                {
                  allItems.filter((s) => {
                    if (!s.end_date) return false;
                    const d = Math.ceil(
                      (new Date(s.end_date).getTime() - now.getTime()) / 86400000
                    );
                    return d > 0 && d <= 30;
                  }).length
                }
              </span>
            </button>

            <button
              onClick={() => {
                setActiveTab("CRITICAL_7");
                setPage(1);
              }}
              className={`px-4 py-2 text-xs font-semibold rounded-xl transition flex items-center gap-2 ${
                activeTab === "CRITICAL_7"
                  ? "bg-amber-600 text-white shadow-sm"
                  : "text-amber-700 hover:bg-amber-50"
              }`}
            >
              <Flame className="w-3.5 h-3.5" />
              <span>Critical Attention (&lt; 7 Days)</span>
              <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-amber-800 text-amber-100">
                {
                  allItems.filter((s) => {
                    if (!s.end_date) return false;
                    const d = Math.ceil(
                      (new Date(s.end_date).getTime() - now.getTime()) / 86400000
                    );
                    return d > 0 && d <= 7;
                  }).length
                }
              </span>
            </button>

            <button
              onClick={() => {
                setActiveTab("EXPIRED");
                setPage(1);
              }}
              className={`px-4 py-2 text-xs font-semibold rounded-xl transition flex items-center gap-2 ${
                activeTab === "EXPIRED"
                  ? "bg-red-600 text-white shadow-sm"
                  : "text-red-700 hover:bg-red-50"
              }`}
            >
              <AlertCircle className="w-3.5 h-3.5" />
              <span>Expired Contracts</span>
              <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-red-800 text-red-100">
                {
                  allItems.filter((s) => {
                    if (!s.end_date) return false;
                    const d = Math.ceil(
                      (new Date(s.end_date).getTime() - now.getTime()) / 86400000
                    );
                    return d <= 0 || s.status === "EXPIRED";
                  }).length
                }
              </span>
            </button>

            <button
              onClick={() => {
                setActiveTab("ALL");
                setPage(1);
              }}
              className={`px-4 py-2 text-xs font-semibold rounded-xl transition flex items-center gap-2 ${
                activeTab === "ALL"
                  ? "bg-slate-900 text-white shadow-sm"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              <span>All Subscriptions</span>
            </button>
          </div>

          {/* Table */}
          <div className="glass-card rounded-2xl border border-slate-200/80 bg-white overflow-hidden shadow-sm">
            <DataTable
              columns={columns}
              data={paginatedItems}
              isLoading={isLoading}
              currentPage={page}
              pageSize={pageSize}
              totalItems={filteredItems.length}
              totalPages={Math.ceil(filteredItems.length / pageSize) || 1}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No renewal records found"
              emptyDescription="No laboratories found in this renewal window."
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
