"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  formatCurrency,
  formatDate,
  useBillingMetadata,
  usePermissions,
} from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { BillingStatusPill } from "@/components/billing/BillingStatusPill";
import { StepUpConfirmModal } from "@/components/billing/StepUpConfirmModal";

interface PaymentRow {
  id: string;
  customer_id: string;
  customer_code?: string | null;
  customer_name?: string | null;
  primary_invoice_id?: string | null;
  primary_invoice_number?: string | null;
  primary_invoice_total?: string | null;
  primary_invoice_outstanding?: string | null;
  customer_net_outstanding?: string | null;
  allocated_amount: string;
  unallocated_amount: string;
  payment_date: string;
  amount: string;
  currency_code: string;
  payment_method_code: string;
  payment_reference?: string | null;
  is_advance: boolean;
  status: string;
}

export default function PaymentVerificationPage() {
  const { getWorkflowStates, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState("");
  const [modalAction, setModalAction] = useState<{
    payment: PaymentRow;
    mode: "VERIFIED" | "FAILED" | "BOUNCED";
  } | null>(null);

  const paymentsQ = useQuery<PaymentRow[]>({
    queryKey: ["billing-payments-verification", statusFilter],
    queryFn: () =>
      api.get<PaymentRow[]>("/api/v1/lab/billing/payments", {
        params: statusFilter ? { status: statusFilter } : undefined,
      }),
  });

  const verifyMut = useMutation({
    mutationFn: ({ id, decision, reason }: { id: string; decision: string; reason?: string }) =>
      api.post(`/api/v1/lab/billing/payments/${id}/verify`, {
        decision,
        reason,
        auto_allocate_fifo: true,
      }),
    onSuccess: () => {
      toastSuccess("Payment verification recorded.");
      void qc.invalidateQueries({ queryKey: ["billing-payments-verification"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Verification failed"),
  });

  const bounceMut = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      api.post(`/api/v1/lab/billing/payments/${id}/bounce`, { reason }),
    onSuccess: () => {
      toastSuccess("Payment marked bounced with ledger reversal.");
      void qc.invalidateQueries({ queryKey: ["billing-payments-verification"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Bounce failed"),
  });

  const states = getWorkflowStates("PAYMENT");

  const columns: Column<PaymentRow>[] = [
    { key: "payment_date", header: "Date", render: (r) => formatDate(r.payment_date, settings) },
    {
      key: "customer_name",
      header: "Company / Customer",
      render: (r) => (
        <div>
          <div className="font-semibold text-slate-900">
            {r.customer_name || r.customer_id.slice(0, 8)}
          </div>
          <div className="text-[11px] text-slate-500">
            {r.customer_code ? `${r.customer_code} • ` : ""}
            Remaining Account Due:{" "}
            <strong
              className={
                Number(r.customer_net_outstanding || 0) > 0 ? "text-amber-700" : "text-emerald-700"
              }
            >
              {formatCurrency(r.customer_net_outstanding || 0, settings, r.currency_code)}
            </strong>
          </div>
        </div>
      ),
    },
    {
      key: "primary_invoice_number",
      header: "Linked Invoice & Remaining",
      render: (r) =>
        r.primary_invoice_number ? (
          <div className="text-xs">
            <div className="font-mono font-semibold text-slate-800">{r.primary_invoice_number}</div>
            <div className="text-[11px] text-slate-500">
              Inv Remaining:{" "}
              <strong className="text-blue-700">
                {formatCurrency(r.primary_invoice_outstanding || 0, settings, r.currency_code)}
              </strong>{" "}
              / {formatCurrency(r.primary_invoice_total || 0, settings, r.currency_code)}
            </div>
          </div>
        ) : (
          <span className="text-[11px] text-slate-500">
            {r.is_advance ? "Advance Deposit" : "Unlinked / FIFO"}
          </span>
        ),
    },
    {
      key: "payment_method_code",
      header: "Method & Ref",
      render: (r) => (
        <div>
          <span className="font-semibold">{r.payment_method_code}</span>
          <div className="font-mono text-[11px] text-slate-500">{r.payment_reference || "—"}</div>
        </div>
      ),
    },
    {
      key: "amount",
      header: "Amount / Unallocated",
      align: "right",
      render: (r) => (
        <div>
          <div className="font-mono font-bold">
            {formatCurrency(r.amount, settings, r.currency_code)}
          </div>
          <div className="text-[10px] text-slate-500">
            Alloc: {formatCurrency(r.allocated_amount || 0, settings, r.currency_code)} | Unalloc:{" "}
            {formatCurrency(r.unallocated_amount || 0, settings, r.currency_code)}
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <BillingStatusPill workflowCode="PAYMENT" stateCode={r.status} />,
    },
    {
      key: "actions",
      header: "Controls",
      render: (r) => (
        <div className="flex flex-wrap gap-1.5">
          {r.status === "PENDING_VERIFICATION" && hasPermission("Payments:approve:all") && (
            <>
              <button
                type="button"
                onClick={() => setModalAction({ payment: r, mode: "VERIFIED" })}
                className="rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Verify &amp; Receipt
              </button>
              <button
                type="button"
                onClick={() => setModalAction({ payment: r, mode: "FAILED" })}
                className="rounded-lg bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Mark Failed
              </button>
            </>
          )}
          {r.status === "VERIFIED" && hasPermission("Billing:approve:all") && (
            <button
              type="button"
              onClick={() => setModalAction({ payment: r, mode: "BOUNCED" })}
              className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700"
            >
              Cheque Bounce / Reverse
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <BillingShell
      title="Payment Verification Queue"
      subtitle="Second-person verification, receipt issuance, and cheque bounce reversals."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
      actions={
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold"
        >
          <option value="">All Payment States</option>
          {states.map((s) => (
            <option key={s.state_code} value={s.state_code}>
              {s.display_name}
            </option>
          ))}
        </select>
      }
    >
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={paymentsQ.data || []} isLoading={paymentsQ.isLoading} />
      </div>

      <StepUpConfirmModal
        isOpen={Boolean(modalAction)}
        onClose={() => setModalAction(null)}
        onConfirm={async ({ reason }) => {
          if (!modalAction) return;
          if (modalAction.mode === "BOUNCED") {
            await bounceMut.mutateAsync({
              id: modalAction.payment.id,
              reason: reason || "Bounced",
            });
          } else {
            await verifyMut.mutateAsync({
              id: modalAction.payment.id,
              decision: modalAction.mode,
              reason,
            });
          }
        }}
        title={
          modalAction?.mode === "VERIFIED"
            ? "Verify Payment & Issue Receipt"
            : modalAction?.mode === "FAILED"
              ? "Reject Payment Entry"
              : "Mark Verified Payment as Bounced"
        }
        description="Second-person payment verification prevents self-verification of recorded cash/cheque entries."
        variant={modalAction?.mode === "VERIFIED" ? "primary" : "danger"}
        requireReason={modalAction?.mode !== "VERIFIED"}
      />
    </BillingShell>
  );
}
