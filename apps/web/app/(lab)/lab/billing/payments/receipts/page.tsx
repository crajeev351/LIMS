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
import { HtmlPdfPreviewFrame } from "@/components/billing/HtmlPdfPreviewFrame";

interface ReceiptedPaymentRow {
  id: string;
  customer_id: string;
  customer_code?: string | null;
  customer_name?: string | null;
  primary_invoice_number?: string | null;
  primary_invoice_outstanding?: string | null;
  customer_net_outstanding?: string | null;
  payment_date: string;
  amount: string;
  currency_code: string;
  payment_method_code: string;
  payment_reference?: string | null;
  allocated_amount: string;
  unallocated_amount: string;
  status: string;
  receipt?: {
    id: string;
    receipt_number: string;
    receipt_date: string;
    is_advance_receipt: boolean;
    pdf_hash_sha256?: string | null;
  } | null;
}

export default function PaymentReceiptsPage() {
  const { settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [selectedPayment, setSelectedPayment] = useState<ReceiptedPaymentRow | null>(null);

  const paymentsQ = useQuery<ReceiptedPaymentRow[]>({
    queryKey: ["billing-payment-receipts"],
    queryFn: () => api.get<ReceiptedPaymentRow[]>("/api/v1/lab/billing/payments"),
  });

  const allocateFifoMut = useMutation({
    mutationFn: (paymentId: string) =>
      api.post(`/api/v1/lab/billing/payments/${paymentId}/allocate`, {
        auto_allocate_fifo: true,
        allocations: [],
      }),
    onSuccess: () => {
      toastSuccess("Advance funds allocated FIFO to open invoices.");
      void qc.invalidateQueries({ queryKey: ["billing-payment-receipts"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Allocation failed"),
  });

  const receiptRows = (paymentsQ.data || []).filter((p) => Boolean(p.receipt));

  const columns: Column<ReceiptedPaymentRow>[] = [
    {
      key: "receipt_number",
      header: "Receipt #",
      render: (r) => (
        <span className="font-mono font-bold text-slate-900">{r.receipt?.receipt_number}</span>
      ),
    },
    {
      key: "customer_name",
      header: "Company / Invoice",
      render: (r) => (
        <div className="text-xs">
          <div className="font-semibold text-slate-900">
            {r.customer_name || r.customer_id?.slice(0, 8) || "Customer"}
          </div>
          <div className="text-[11px] text-slate-500">
            {r.primary_invoice_number ? `${r.primary_invoice_number} • ` : ""}
            Remaining Due:{" "}
            <strong>
              {formatCurrency(r.customer_net_outstanding || 0, settings, r.currency_code)}
            </strong>
          </div>
        </div>
      ),
    },
    { key: "payment_date", header: "Date", render: (r) => formatDate(r.payment_date, settings) },
    { key: "payment_method_code", header: "Method" },
    {
      key: "amount",
      header: "Amount",
      align: "right",
      render: (r) => (
        <span className="font-mono font-semibold">
          {formatCurrency(r.amount, settings, r.currency_code)}
        </span>
      ),
    },
    {
      key: "unallocated_amount",
      header: "Unallocated Credit",
      align: "right",
      render: (r) => (
        <span className="font-mono text-emerald-700">
          {formatCurrency(r.unallocated_amount, settings, r.currency_code)}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (r) => (
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => setSelectedPayment(r)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700"
          >
            Preview Receipt
          </button>
          {Number(r.unallocated_amount) > 0 && hasPermission("Billing:edit:all") && (
            <button
              type="button"
              onClick={() => allocateFifoMut.mutate(r.id)}
              className="rounded-lg bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-white"
            >
              Auto-Allocate FIFO
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <BillingShell
      title="Payment Receipts & Unallocated Advances"
      subtitle="Immutable payment receipts and advance-to-invoice settlement."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
    >
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={receiptRows} isLoading={paymentsQ.isLoading} />
      </div>

      {selectedPayment?.receipt && (
        <HtmlPdfPreviewFrame
          title={`Receipt ${selectedPayment.receipt.receipt_number}`}
          pdfPath={`/api/v1/lab/billing/payments/${selectedPayment.id}/receipt/pdf`}
          sha256={selectedPayment.receipt.pdf_hash_sha256}
        />
      )}
    </BillingShell>
  );
}
