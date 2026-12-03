"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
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

interface RefundRow {
  id: string;
  original_payment_id: string;
  refund_date: string;
  refund_amount: string;
  refund_method_code: string;
  reason_text: string;
  convert_to_customer_credit: boolean;
  status: string;
}

interface VerifiedPaymentOption {
  id: string;
  customer_name?: string | null;
  customer_code?: string | null;
  payment_date: string;
  amount: string;
  unallocated_amount: string;
  currency_code: string;
  payment_method_code: string;
  payment_reference?: string | null;
  status: string;
}

export default function RefundManagementPage() {
  const { metadata, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [paymentId, setPaymentId] = useState("");
  const [amount, setAmount] = useState("");
  const [methodCode, setMethodCode] = useState("");
  const [reasonId, setReasonId] = useState("");
  const [reasonText, setReasonText] = useState("");
  const [toCredit, setToCredit] = useState(false);

  const [actionTarget, setActionTarget] = useState<{
    refund: RefundRow;
    kind: "APPROVE" | "REJECT" | "PROCESS";
  } | null>(null);

  const refundsQ = useQuery<RefundRow[]>({
    queryKey: ["billing-refunds"],
    queryFn: () => api.get<RefundRow[]>("/api/v1/lab/billing/refunds"),
  });

  const paymentsQ = useQuery<VerifiedPaymentOption[]>({
    queryKey: ["billing-verified-payments-for-refund"],
    queryFn: async () => {
      const rows = await api.get<VerifiedPaymentOption[]>("/api/v1/lab/billing/payments");
      return (rows || []).filter(
        (p) =>
          (p.status === "VERIFIED" || p.status === "PARTIALLY_REFUNDED") &&
          Number(p.unallocated_amount) > 0
      );
    },
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/refunds", {
        original_payment_id: paymentId,
        refund_amount: amount,
        refund_method_code: methodCode || metadata?.payment_methods?.[0]?.code || "",
        reason_id: reasonId || undefined,
        reason_text: reasonText.trim(),
        convert_to_customer_credit: toCredit,
        idempotency_key: crypto.randomUUID(),
      }),
    onSuccess: () => {
      toastSuccess("Refund request submitted for manager approval.");
      setAmount("");
      setReasonText("");
      void qc.invalidateQueries({ queryKey: ["billing-refunds"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Refund request failed"),
  });

  const decideMut = useMutation({
    mutationFn: ({ id, decision, reason }: { id: string; decision: string; reason: string }) =>
      api.post(`/api/v1/lab/billing/refunds/${id}/decide`, {
        decision,
        reason,
        auto_process: decision === "APPROVE",
      }),
    onSuccess: () => {
      toastSuccess("Refund decision applied.");
      void qc.invalidateQueries({ queryKey: ["billing-refunds"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Decision failed"),
  });

  const processMut = useMutation({
    mutationFn: ({ id, remarks }: { id: string; remarks: string }) =>
      api.post(`/api/v1/lab/billing/refunds/${id}/process`, { remarks }),
    onSuccess: () => {
      toastSuccess("Refund processed and voucher generated.");
      void qc.invalidateQueries({ queryKey: ["billing-refunds"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Processing failed"),
  });

  const reasons = metadata?.reasons?.REFUND || [];
  const methods = metadata?.payment_methods || [];

  const columns: Column<RefundRow>[] = [
    { key: "refund_date", header: "Date", render: (r) => formatDate(r.refund_date, settings) },
    {
      key: "refund_amount",
      header: "Amount",
      align: "right",
      render: (r) => (
        <span className="font-mono font-bold">{formatCurrency(r.refund_amount, settings)}</span>
      ),
    },
    { key: "refund_method_code", header: "Mode" },
    {
      key: "convert_to_customer_credit",
      header: "Credit Wallet",
      render: (r) => (r.convert_to_customer_credit ? "Yes (Customer Credit)" : "Direct Payout"),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <BillingStatusPill workflowCode="REFUND" stateCode={r.status} />,
    },
    {
      key: "actions",
      header: "Authorization",
      render: (r) => (
        <div className="flex flex-wrap gap-1.5">
          {r.status === "PENDING_APPROVAL" && hasPermission("Payments:approve:all") && (
            <>
              <button
                type="button"
                onClick={() => setActionTarget({ refund: r, kind: "APPROVE" })}
                className="rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Approve &amp; Process
              </button>
              <button
                type="button"
                onClick={() => setActionTarget({ refund: r, kind: "REJECT" })}
                className="rounded-lg bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Reject
              </button>
            </>
          )}
          {r.status === "APPROVED" && hasPermission("Payments:approve:all") && (
            <button
              type="button"
              onClick={() => setActionTarget({ refund: r, kind: "PROCESS" })}
              className="rounded-lg bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-white"
            >
              Process Refund
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <BillingShell
      title="Refund Management"
      subtitle="Segregation-of-duties controlled refunds and convert-to-customer-credit workflows."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
    >
      {hasPermission("Payments:create:all") && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-6"
        >
          <select
            value={paymentId}
            onChange={(e) => setPaymentId(e.target.value)}
            required
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs md:col-span-2"
          >
            <option value="">Select verified payment...</option>
            {(paymentsQ.data || []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.customer_name ? `${p.customer_name} • ` : ""}
                {p.payment_method_code} {p.payment_reference || p.id.slice(0, 8)} (Avail:{" "}
                {formatCurrency(p.unallocated_amount, settings, p.currency_code)})
              </option>
            ))}
          </select>
          <input
            type="number"
            step="0.01"
            min="0.01"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            required
            placeholder="Refund Amount"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <select
            value={methodCode || methods[0]?.code || ""}
            onChange={(e) => setMethodCode(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            {methods.map((m) => (
              <option key={m.code} value={m.code}>
                {m.display_name}
              </option>
            ))}
          </select>
          <select
            value={reasonId}
            onChange={(e) => {
              setReasonId(e.target.value);
              const found = reasons.find((r) => r.id === e.target.value);
              if (found && !reasonText) setReasonText(found.title);
            }}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            <option value="">Refund Reason</option>
            {reasons.map((r) => (
              <option key={r.id} value={r.id}>
                {r.title}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={createMut.isPending}
            className="inline-flex items-center justify-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Request Refund</span>
          </button>
          <div className="flex flex-wrap items-center gap-3 md:col-span-6">
            <input
              type="text"
              value={reasonText}
              onChange={(e) => setReasonText(e.target.value)}
              required
              placeholder="Refund explanation / customer request reference..."
              className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs"
            />
            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={toCredit}
                onChange={(e) => setToCredit(e.target.checked)}
              />
              <span>Convert to Customer Credit instead of bank payout</span>
            </label>
          </div>
        </form>
      )}

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={refundsQ.data || []} isLoading={refundsQ.isLoading} />
      </div>

      <StepUpConfirmModal
        isOpen={Boolean(actionTarget)}
        onClose={() => setActionTarget(null)}
        onConfirm={async ({ reason }) => {
          if (!actionTarget) return;
          if (actionTarget.kind === "PROCESS") {
            await processMut.mutateAsync({
              id: actionTarget.refund.id,
              remarks: reason || "Processed",
            });
          } else {
            await decideMut.mutateAsync({
              id: actionTarget.refund.id,
              decision: actionTarget.kind,
              reason: reason || "Reviewed",
            });
          }
        }}
        title="Authorize Refund Action"
        description="Refund approvals enforce maker-checker segregation of duties and update immutable customer ledger entries."
        variant={actionTarget?.kind === "REJECT" ? "danger" : "primary"}
      />
    </BillingShell>
  );
}
