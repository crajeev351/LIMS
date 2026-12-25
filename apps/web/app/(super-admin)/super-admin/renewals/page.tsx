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
    if (!endDateStr) return <span className="text-ink-subtle">N/A</span>;
    const expiry = new Date(endDateStr);
    const diffDays = Math.ceil((expiry.getTime() - now.getTime()) / (1000 * 60 * 60 * 24));

    if (diffDays < 0) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-status-error-tint text-status-error-ink border border-status-error/30">
          <AlertCircle className="w-3 h-3" />
          Expired {Math.abs(diffDays)}d ago
        </span>
      );
    }
    if (diffDays <= 7) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-signal-yellow/20 text-status-warning-ink border border-signal-yellow/40">
          <Flame className="w-3 h-3 text-status-warning-ink" />
          {diffDays} days left
        </span>
      );
    }
    if (diffDays <= 30) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-status-info-tint text-primary border border-primary/20">
          <Clock className="w-3 h-3 text-primary" />
          {diffDays} days left
        </span>
      );
    }
    return <span className="text-xs text-ink-subtle">{diffDays} days left</span>;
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
            className="font-semibold text-ink hover:text-primary transition flex items-center gap-1.5 text-sm"
          >
            <span>{sub.laboratory_name || "Enrolled Laboratory"}</span>
            <ExternalLink className="w-3 h-3 text-ink-subtle" />
          </Link>
          <div className="text-[11px] text-ink-subtle font-mono mt-0.5">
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
        <div className="text-xs font-medium text-ink flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-ink-subtle" />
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
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-primary hover:bg-primary-700 transition"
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
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-status-success/15 text-status-success-ink border border-status-success/30">
                  Lifecycle Retention & Expiry Desk
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-ink mt-1">
                Renewal Management
              </h1>
              <p className="text-sm text-ink-subtle mt-0.5">
                Proactively monitor expiring subscriptions, automate grace period policies, and
                process extension contracts.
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
              Refresh Expiry Queue
            </button>
          </div>

          {/* Tab Navigation */}
          <div className="bg-surface-subtle border border-line rounded-xl p-2 rounded-2xl border border-line bg-white flex flex-wrap gap-2">
            <button
              onClick={() => {
                setActiveTab("EXPIRING_30");
                setPage(1);
              }}
              className={`px-4 py-2 text-xs font-semibold rounded-xl transition flex items-center gap-2 ${
                activeTab === "EXPIRING_30"
                  ? "bg-primary text-white "
                  : "text-ink-subtle hover:bg-surface-muted hover:text-ink"
              }`}
            >
              <Clock className="w-3.5 h-3.5" />
              <span>Expiring Soon (&lt; 30 Days)</span>
              <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-ink text-line">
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
                  ? "bg-status-warning-ink text-white "
                  : "text-status-warning-ink hover:bg-signal-yellow/15"
              }`}
            >
              <Flame className="w-3.5 h-3.5" />
              <span>Critical Attention (&lt; 7 Days)</span>
              <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-status-warning-ink text-status-warning-tint">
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
                  ? "bg-status-error text-white "
                  : "text-status-error hover:bg-status-error/10"
              }`}
            >
              <AlertCircle className="w-3.5 h-3.5" />
              <span>Expired Contracts</span>
              <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-status-error-ink text-status-error-tint">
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
                  ? "bg-primary text-white "
                  : "text-ink-subtle hover:bg-surface-muted hover:text-ink"
              }`}
            >
              <span>All Subscriptions</span>
            </button>
          </div>

          {/* Table */}
          <div className="bg-surface border border-line rounded-xl rounded-2xl border border-line bg-white overflow-hidden">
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
