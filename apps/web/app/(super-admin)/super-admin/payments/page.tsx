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
          <div className="font-mono text-xs font-semibold text-[#0E0E0F]">#{p.id.slice(0, 8)}</div>
          <div className="text-[11px] font-medium text-[#8794A2] uppercase tracking-wider mt-0.5">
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
              className="font-semibold text-[#0E0E0F] hover:text-[#003EED] transition flex items-center gap-1.5 text-xs"
            >
              <span>{p.laboratory_name || "Enrolled Laboratory"}</span>
              <ExternalLink className="w-3 h-3 text-[#8794A2]" />
            </Link>
          ) : (
            <span className="font-semibold text-[#0E0E0F] text-xs">
              {p.laboratory_name || "Platform Tenant"}
            </span>
          )}
          <div className="text-[11px] text-[#8794A2] font-mono mt-0.5">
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
          <div className="font-bold text-[#0E0E0F] text-sm">
            ₹
            {parseFloat(p.total_amount || "0").toLocaleString("en-IN", {
              minimumFractionDigits: 2,
            })}
          </div>
          <div className="text-[11px] text-[#8794A2]">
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
          <div className="font-medium text-[#0E0E0F] text-xs flex items-center gap-1">
            <CreditCard className="w-3 h-3 text-[#8794A2]" />
            <span>{p.payment_method ? p.payment_method.replace("_", " ") : "N/A"}</span>
          </div>
          {p.payment_reference ? (
            <div className="font-mono text-[11px] text-[#8794A2] mt-0.5">
              Ref: {p.payment_reference}
            </div>
          ) : (
            <div className="text-[11px] text-[#8794A2] italic">No UTR recorded</div>
          )}
        </div>
      ),
    },
    {
      key: "payment_date",
      header: "Date",
      sortable: true,
      render: (p) => (
        <div className="text-xs text-[#8794A2] flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-[#8794A2]" />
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
                  "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold transition shadow-xs",
                  isVerified
                    ? "text-white bg-[#10B981] hover:bg-[#059669] border border-[#10B981]"
                    : "text-[#047857] bg-[#10B981]/10 hover:bg-[#10B981]/20 border border-[#10B981]/30",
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
              className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#92400E] hover:bg-[#FDC603]/15 transition border border-transparent hover:border-[#FDC603]/40"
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
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#10B981]/15 text-[#047857] border border-[#10B981]/30">
                  Financial Records & Invoicing
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-[#0E0E0F] mt-1">
                Payment History
              </h1>
              <p className="text-sm text-[#8794A2] mt-0.5">
                Comprehensive financial ledger with 18% GST tax computations, UTR verification, and
                audited adjustments.
              </p>
            </div>

            <button
              onClick={() => refetch()}
              disabled={isFetching}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:bg-[#EDF0F3]/40 shadow-sm transition self-start sm:self-auto disabled:opacity-50"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-[#10B981]" : ""}`}
              />
              Refresh Ledger
            </button>
          </div>

          {/* Quick Metrics Bar */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="glass-card p-4 rounded-xl border border-[#EDF0F3] bg-white">
              <span className="text-xs font-semibold text-[#8794A2]">Total Transactions</span>
              <p className="text-2xl font-bold text-[#0E0E0F] mt-1">{paymentData?.total || 0}</p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-[#EDF0F3] bg-white">
              <span className="text-xs font-semibold text-[#10B981]">Verified Cleared</span>
              <p className="text-2xl font-bold text-[#10B981] mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "VERIFIED" || p.payment_status === "PAID"
                ).length || 0}
              </p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-[#EDF0F3] bg-white">
              <span className="text-xs font-semibold text-[#92400E]">Pending Verification</span>
              <p className="text-2xl font-bold text-[#92400E] mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "RECORDED" || p.payment_status === "PENDING"
                ).length || 0}
              </p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-[#EDF0F3] bg-white">
              <span className="text-xs font-semibold text-[#8794A2]">Refunded / Adjusted</span>
              <p className="text-2xl font-bold text-[#0E0E0F] mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "REFUNDED" || p.payment_status === "ADJUSTED"
                ).length || 0}
              </p>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="glass-panel p-4 rounded-2xl border border-[#EDF0F3] bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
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
                      ? "bg-[#003EED] text-white shadow-xs"
                      : "text-[#8794A2] hover:bg-[#EDF0F3] hover:text-[#0E0E0F]"
                  }`}
                >
                  {status === "ALL" ? "All Payments" : status}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1.5">
                <span className="text-xs text-[#8794A2]">From:</span>
                <input
                  type="date"
                  value={fromDate}
                  onChange={(e) => {
                    setFromDate(e.target.value);
                    setPage(1);
                  }}
                  className="px-2.5 py-1 text-xs rounded-lg border border-[#EDF0F3] bg-white text-[#0E0E0F]"
                />
              </div>
              <div className="flex items-center gap-1.5">
                <span className="text-xs text-[#8794A2]">To:</span>
                <input
                  type="date"
                  value={toDate}
                  onChange={(e) => {
                    setToDate(e.target.value);
                    setPage(1);
                  }}
                  className="px-2.5 py-1 text-xs rounded-lg border border-[#EDF0F3] bg-white text-[#0E0E0F]"
                />
              </div>
            </div>
          </div>

          {/* Payment Data Table */}
          <div className="glass-card rounded-2xl border border-[#EDF0F3] bg-white overflow-hidden shadow-sm">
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
