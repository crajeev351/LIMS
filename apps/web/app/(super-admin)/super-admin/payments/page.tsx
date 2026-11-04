"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Calendar, CreditCard, ExternalLink, FileCheck, RefreshCw, Sliders } from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { PaymentAdjustmentModal } from "@/components/super-admin/PaymentAdjustmentModal";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import type { PaymentListItem } from "@lims/shared-types";

export default function PaymentHistoryPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [fromDate, setFromDate] = useState<string>("");
  const [toDate, setToDate] = useState<string>("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  // Modal states
  const [verifyTarget, setVerifyTarget] = useState<PaymentListItem | null>(null);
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

  const handleVerifyConfirm = async () => {
    if (!verifyTarget) return;

    try {
      await api.verifyPayment(verifyTarget.id);
      toastSuccess(
        "Payment Verified",
        `Payment #${verifyTarget.id.slice(0, 8)} has been verified and cleared.`
      );
      refetch();
    } catch (err: any) {
      toastError("Verification Failed", err?.message || "Failed to verify transaction");
    } finally {
      setVerifyTarget(null);
    }
  };

  const columns: Column<PaymentListItem>[] = [
    {
      key: "id",
      header: "Transaction ID",
      render: (p) => (
        <div>
          <div className="font-mono text-xs font-semibold text-slate-900">#{p.id.slice(0, 8)}</div>
          <div className="text-[11px] font-medium text-slate-500 uppercase tracking-wider mt-0.5">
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
              className="font-semibold text-slate-900 hover:text-emerald-600 transition flex items-center gap-1.5 text-xs"
            >
              <span>{p.laboratory_name || "Enrolled Laboratory"}</span>
              <ExternalLink className="w-3 h-3 text-slate-400" />
            </Link>
          ) : (
            <span className="font-semibold text-slate-900 text-xs">
              {p.laboratory_name || "Platform Tenant"}
            </span>
          )}
          <div className="text-[11px] text-slate-400 font-mono mt-0.5">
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
          <div className="font-bold text-slate-900 text-sm">
            ₹
            {parseFloat(p.total_amount || "0").toLocaleString("en-IN", {
              minimumFractionDigits: 2,
            })}
          </div>
          <div className="text-[11px] text-slate-500">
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
          <div className="font-medium text-slate-800 text-xs flex items-center gap-1">
            <CreditCard className="w-3 h-3 text-slate-400" />
            <span>{p.payment_method ? p.payment_method.replace("_", " ") : "N/A"}</span>
          </div>
          {p.payment_reference ? (
            <div className="font-mono text-[11px] text-slate-500 mt-0.5">
              Ref: {p.payment_reference}
            </div>
          ) : (
            <div className="text-[11px] text-slate-400 italic">No UTR recorded</div>
          )}
        </div>
      ),
    },
    {
      key: "payment_date",
      header: "Date",
      sortable: true,
      render: (p) => (
        <div className="text-xs text-slate-600 flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-slate-400" />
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
      render: (p) => (
        <div className="flex items-center gap-2">
          {p.payment_status !== "VERIFIED" && p.payment_status !== "REFUNDED" && (
            <button
              onClick={() => setVerifyTarget(p)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold text-emerald-700 bg-emerald-50 hover:bg-emerald-100 transition border border-emerald-200"
              title="Verify Payment"
            >
              <FileCheck className="w-3 h-3" />
              <span>Verify</span>
            </button>
          )}

          <button
            onClick={() => setAdjustmentTarget(p)}
            className="p-1.5 rounded-lg text-slate-500 hover:text-amber-700 hover:bg-amber-50 transition border border-transparent hover:border-amber-200"
            title="Adjust Transaction"
          >
            <Sliders className="w-3.5 h-3.5" />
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
                  Financial Records & Invoicing
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Payment History
              </h1>
              <p className="text-sm text-slate-500 mt-0.5">
                Comprehensive financial ledger with 18% GST tax computations, UTR verification, and
                audited adjustments.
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
              Refresh Ledger
            </button>
          </div>

          {/* Quick Metrics Bar */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-slate-500">Total Transactions</span>
              <p className="text-2xl font-bold text-slate-900 mt-1">{paymentData?.total || 0}</p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-emerald-600">Verified Cleared</span>
              <p className="text-2xl font-bold text-emerald-600 mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "VERIFIED" || p.payment_status === "PAID"
                ).length || 0}
              </p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-amber-600">Pending Verification</span>
              <p className="text-2xl font-bold text-amber-600 mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "RECORDED" || p.payment_status === "PENDING"
                ).length || 0}
              </p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-slate-500">Refunded / Adjusted</span>
              <p className="text-2xl font-bold text-slate-700 mt-1">
                {paymentData?.items.filter(
                  (p) => p.payment_status === "REFUNDED" || p.payment_status === "ADJUSTED"
                ).length || 0}
              </p>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="glass-panel p-4 rounded-2xl border border-slate-200/80 bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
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
                      ? "bg-slate-900 text-white shadow-sm"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  {status === "ALL" ? "All Payments" : status}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1.5">
                <span className="text-xs text-slate-500">From:</span>
                <input
                  type="date"
                  value={fromDate}
                  onChange={(e) => {
                    setFromDate(e.target.value);
                    setPage(1);
                  }}
                  className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-white text-slate-800"
                />
              </div>
              <div className="flex items-center gap-1.5">
                <span className="text-xs text-slate-500">To:</span>
                <input
                  type="date"
                  value={toDate}
                  onChange={(e) => {
                    setToDate(e.target.value);
                    setPage(1);
                  }}
                  className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-white text-slate-800"
                />
              </div>
            </div>
          </div>

          {/* Payment Data Table */}
          <div className="glass-card rounded-2xl border border-slate-200/80 bg-white overflow-hidden shadow-sm">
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

        {/* Verification Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={!!verifyTarget}
          onClose={() => setVerifyTarget(null)}
          onConfirm={handleVerifyConfirm}
          title="Verify & Clear Payment"
          description={`Are you sure you want to verify payment #${verifyTarget?.id.slice(
            0,
            8
          )} of ₹${parseFloat(verifyTarget?.total_amount || "0").toFixed(2)} for ${
            verifyTarget?.laboratory_name || "the laboratory"
          }? This marks the transaction as officially settled.`}
          confirmText="Yes, Verify Payment"
          variant="primary"
        />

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
