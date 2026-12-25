"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Calendar,
  CheckCircle2,
  CreditCard,
  ExternalLink,
  FileCheck,
  Loader2,
  RefreshCw,
  Sliders,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { PaymentAdjustmentModal } from "@/components/super-admin/PaymentAdjustmentModal";
import { useToast } from "@/components/ui/Toast";
import { cn } from "@/lib/utils";
import type { PaymentListItem } from "@lims/shared-types";

export default function PaymentHistoryPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [fromDate, setFromDate] = useState<string>("");
  const [toDate, setToDate] = useState<string>("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  // Modal & action states
  const [togglingId, setTogglingId] = useState<string | null>(null);
  const [adjustmentTarget, setAdjustmentTarget] = useState<PaymentListItem | null>(null);

  const {
    data: paymentData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "payments", { statusFilter, fromDate, toDate, page, pageSize }],
    queryFn: () =>
      api.getPayments({
        payment_status: statusFilter !== "ALL" ? statusFilter : undefined,
        from_date: fromDate || undefined,
        to_date: toDate || undefined,
        page,
        page_size: pageSize,
      }),
  });

  const handleToggleVerify = async (p: PaymentListItem) => {
    const isCurrentlyVerified = p.payment_status === "PAID" || p.payment_status === "VERIFIED";
    const nextStatus = isCurrentlyVerified ? "PENDING" : "PAID";
    setTogglingId(p.id);

    // Optimistic update for immediate visual response
    queryClient.setQueryData(
      ["super-admin", "payments", { statusFilter, fromDate, toDate, page, pageSize }],
      (old: any) => {
        if (!old || !old.items) return old;
        return {
          ...old,
          items: old.items.map((item: PaymentListItem) =>
            item.id === p.id ? { ...item, payment_status: nextStatus } : item
          ),
        };
      }
    );

    try {
      if (isCurrentlyVerified) {
        await api.unverifyPayment(p.id);
        toastSuccess(
          "Payment Unverified",
          `Payment #${p.id.slice(0, 8)} switched back to Verify (Pending).`
        );
      } else {
        await api.verifyPayment(p.id);
        toastSuccess(
          "Payment Verified",
          `Payment #${p.id.slice(0, 8)} has been verified and cleared.`
        );
      }
      refetch();
    } catch (err: any) {
      refetch();
      toastError(
        isCurrentlyVerified ? "Unverify Failed" : "Verification Failed",
        err?.message || "Failed to update payment status"
      );
    } finally {
      setTogglingId(null);
    }
  };

  const columns: Column<PaymentListItem>[] = [
    {
      key: "id",
      header: "Transaction ID",
      render: (p) => (
        <div>
          <div className="font-mono text-xs font-semibold text-ink">#{p.id.slice(0, 8)}</div>
          <div className="text-[11px] font-medium text-ink-subtle uppercase tracking-wider mt-0.5">
            {p.transaction_type.replace("_", " ")}
          </div>
        </div>
      ),
    },
    {
      key: "laboratory_name",
      header: "Laboratory",
      sortable: true,
      render: (p) => (
        <div>
          {p.laboratory_id ? (
            <Link
              href={`/super-admin/laboratories/${p.laboratory_id}`}
              className="font-semibold text-ink hover:text-primary transition flex items-center gap-1.5 text-xs"
            >
              <span>{p.laboratory_name || "Enrolled Laboratory"}</span>
              <ExternalLink className="w-3 h-3 text-ink-subtle" />
            </Link>
          ) : (
            <span className="font-semibold text-ink text-xs">
              {p.laboratory_name || "Platform Tenant"}
            </span>
          )}
          <div className="text-[11px] text-ink-subtle font-mono mt-0.5">
            Sub: {p.subscription_id?.slice(0, 8)}
          </div>
        </div>
      ),
    },
    {
      key: "total_amount",
      header: "Amount (INR)",
      sortable: true,
      render: (p) => (
        <div className="space-y-0.5">
          <div className="font-bold text-ink text-sm">
            ₹
            {parseFloat(p.total_amount || "0").toLocaleString("en-IN", {
              minimumFractionDigits: 2,
            })}
          </div>
          <div className="text-[11px] text-ink-subtle">
            Base: ₹{parseFloat(p.amount || "0").toFixed(0)} • GST: ₹
            {parseFloat(p.tax_amount || "0").toFixed(0)}
          </div>
        </div>
      ),
    },
    {
      key: "payment_status",
      header: "Payment Status",
      render: (p) => <StatusBadge status={p.payment_status} />,
    },
    {
      key: "payment_method",
      header: "Method & Reference",
      render: (p) => (
        <div>
          <div className="font-medium text-ink text-xs flex items-center gap-1">
            <CreditCard className="w-3 h-3 text-ink-subtle" />
            <span>{p.payment_method ? p.payment_method.replace("_", " ") : "N/A"}</span>
          </div>
          {p.payment_reference ? (
            <div className="font-mono text-[11px] text-ink-subtle mt-0.5">
              Ref: {p.payment_reference}
            </div>
          ) : (
            <div className="text-[11px] text-ink-subtle italic">No UTR recorded</div>
          )}
        </div>
      ),
    },
    {
      key: "payment_date",
      header: "Date",
      sortable: true,
      render: (p) => (
        <div className="text-xs text-ink-subtle flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-ink-subtle" />
          {p.payment_date
            ? new Date(p.payment_date).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })
            : new Date(p.created_at).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (p) => {
        const isVerified = p.payment_status === "PAID" || p.payment_status === "VERIFIED";
        const isToggling = togglingId === p.id;

        return (
          <div className="flex items-center gap-2">
            {p.payment_status !== "REFUNDED" && (
              <button
                onClick={() => handleToggleVerify(p)}
                disabled={isToggling}
                className={cn(
                  "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold transition ",
                  isVerified
                    ? "text-white bg-status-success hover:bg-status-success border border-status-success"
                    : "text-status-success-ink bg-status-success/10 hover:bg-status-success/20 border border-status-success/30",
                  isToggling && "opacity-70 cursor-not-allowed"
                )}
                title={
                  isVerified
                    ? "Payment is Verified. Click to switch to Verify (Pending)."
                    : "Payment is Pending. Click to switch to Verified (Paid)."
                }
              >
                {isToggling ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : isVerified ? (
                  <CheckCircle2 className="w-3 h-3" />
                ) : (
                  <FileCheck className="w-3 h-3" />
                )}
                <span>{isVerified ? "Verified" : "Verify"}</span>
              </button>
            )}

            <button
              onClick={() => setAdjustmentTarget(p)}
              className="p-1.5 rounded-lg text-ink-subtle hover:text-status-warning-ink hover:bg-signal-yellow/15 transition border border-transparent hover:border-signal-yellow/40"
              title="Adjust Transaction"
            >
              <Sliders className="w-3.5 h-3.5" />
            </button>
          </div>
        );
      },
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
                  Financial Records & Invoicing
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-ink mt-1">Payment History</h1>
              <p className="text-sm text-ink-subtle mt-0.5">
                Comprehensive financial ledger with 18% GST tax computations, UTR verification, and
                audited adjustments.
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
              Refresh Ledger
            </button>
          </div>

          {/* Quick Metrics Bar */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-ink-subtle">Total Transactions</span>
              <p className="text-2xl font-bold text-ink mt-1">{paymentData?.total || 0}</p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-status-success">Verified Cleared</span>
              <p className="text-2xl font-bold text-status-success mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "VERIFIED" || p.payment_status === "PAID"
                ).length || 0}
              </p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-status-warning-ink">
                Pending Verification
              </span>
              <p className="text-2xl font-bold text-status-warning-ink mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "RECORDED" || p.payment_status === "PENDING"
                ).length || 0}
              </p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-ink-subtle">Refunded / Adjusted</span>
              <p className="text-2xl font-bold text-ink mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "REFUNDED" || p.payment_status === "ADJUSTED"
                ).length || 0}
              </p>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="bg-surface-subtle border border-line rounded-xl p-4 rounded-2xl border border-line bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
            <div className="flex items-center gap-2 overflow-x-auto pb-1 md:pb-0">
              {["ALL", "VERIFIED", "RECORDED", "PENDING", "REFUNDED"].map((status) => (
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
                  {status === "ALL" ? "All Payments" : status}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1.5">
                <span className="text-xs text-ink-subtle">From:</span>
                <input
                  type="date"
                  value={fromDate}
                  onChange={(e) => {
                    setFromDate(e.target.value);
                    setPage(1);
                  }}
                  className="px-2.5 py-1 text-xs rounded-lg border border-line bg-white text-ink"
                />
              </div>
              <div className="flex items-center gap-1.5">
                <span className="text-xs text-ink-subtle">To:</span>
                <input
                  type="date"
                  value={toDate}
                  onChange={(e) => {
                    setToDate(e.target.value);
                    setPage(1);
                  }}
                  className="px-2.5 py-1 text-xs rounded-lg border border-line bg-white text-ink"
                />
              </div>
            </div>
          </div>

          {/* Payment Data Table */}
          <div className="bg-surface border border-line rounded-xl rounded-2xl border border-line bg-white overflow-hidden">
            <DataTable
              columns={columns}
              data={paymentData?.items || []}
              isLoading={isLoading}
              currentPage={page}
              pageSize={pageSize}
              totalItems={paymentData?.total || 0}
              totalPages={
                paymentData?.total_pages || Math.ceil((paymentData?.total || 0) / pageSize) || 1
              }
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No payment records found"
              emptyDescription="No payment records found matching your selection."
            />
          </div>
        </div>

        {/* Payment Adjustment Modal */}
        <PaymentAdjustmentModal
          isOpen={!!adjustmentTarget}
          onClose={() => setAdjustmentTarget(null)}
          payment={adjustmentTarget}
          onSuccess={() => refetch()}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
