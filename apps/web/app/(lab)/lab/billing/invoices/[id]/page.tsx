"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, CheckCircle2, CreditCard, Lock, Mail, Pencil, Trash2 } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import {
  formatCurrency,
  formatDate,
  useBillingMetadata,
  usePermissions,
} from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { BillingStatusPill } from "@/components/billing/BillingStatusPill";
import { HtmlPdfPreviewFrame } from "@/components/billing/HtmlPdfPreviewFrame";
import { StepUpConfirmModal } from "@/components/billing/StepUpConfirmModal";

interface InvoiceDetail {
  id: string;
  invoice_number?: string | null;
  draft_reference: string;
  financial_year_label?: string | null;
  invoice_date: string;
  due_date: string;
  customer_id: string;
  customer_snapshot_json: Record<string, unknown>;
  place_of_supply_state_code?: string | null;
  customer_reference?: string | null;
  purchase_order_number?: string | null;
  supply_category?: string | null;
  is_reverse_charge: boolean;
  currency_code: string;
  subtotal_amount: string;
  discount_amount: string;
  taxable_amount: string;
  cgst_amount: string;
  sgst_amount: string;
  igst_amount: string;
  cess_amount: string;
  round_off_amount: string;
  total_amount: string;
  status: string;
  is_locked: boolean;
  pdf_hash_sha256?: string | null;
  e_invoice_irn?: string | null;
  paid_amount: string;
  credited_amount: string;
  debited_amount: string;
  outstanding_amount: string;
  derived_payment_status: string;
  items: Array<{
    id: string;
    description: string;
    hsn_sac_code?: string | null;
    quantity: string;
    unit_rate: string;
    taxable_value: string;
    gst_rate_percent: string;
    cgst_amount: string;
    sgst_amount: string;
    igst_amount: string;
    line_total: string;
  }>;
}

export default function InvoicePreviewPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const invoiceId = String(params?.id || "");
  const { settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [sendEmail, setSendEmail] = useState("");
  const [confirmIssueOpen, setConfirmIssueOpen] = useState(false);
  const [confirmCancelOpen, setConfirmCancelOpen] = useState(false);
  const [editingDraft, setEditingDraft] = useState(false);
  const [draftDueDate, setDraftDueDate] = useState("");
  const [draftCustRef, setDraftCustRef] = useState("");
  const [draftPoNumber, setDraftPoNumber] = useState("");
  const [draftPosState, setDraftPosState] = useState("");

  const invoiceQ = useQuery<InvoiceDetail>({
    queryKey: ["billing-invoice-detail", invoiceId],
    queryFn: () => api.get<InvoiceDetail>(`/api/v1/lab/billing/invoices/${invoiceId}`),
    enabled: Boolean(invoiceId),
  });

  const issueMut = useMutation({
    mutationFn: () =>
      api.post(`/api/v1/lab/billing/invoices/${invoiceId}/issue`, {
        idempotency_key: crypto.randomUUID(),
      }),
    onSuccess: () => {
      toastSuccess("Tax invoice issued & locked.");
      void qc.invalidateQueries({ queryKey: ["billing-invoice-detail", invoiceId] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Issue failed"),
  });

  const cancelMut = useMutation({
    mutationFn: (reason: string) =>
      api.post(`/api/v1/lab/billing/invoices/${invoiceId}/cancel`, { reason }),
    onSuccess: () => {
      toastSuccess("Invoice cancelled with reversal entry.");
      void qc.invalidateQueries({ queryKey: ["billing-invoice-detail", invoiceId] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Cancellation failed"),
  });

  const sendMut = useMutation({
    mutationFn: () =>
      api.post(`/api/v1/lab/billing/invoices/${invoiceId}/send`, {
        recipient_email: sendEmail.trim(),
      }),
    onSuccess: () => toastSuccess("Tax invoice sent to customer email."),
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to send email"),
  });

  const updateDraftMut = useMutation({
    mutationFn: () =>
      api.patch(`/api/v1/lab/billing/invoices/${invoiceId}`, {
        due_date: draftDueDate || undefined,
        customer_reference: draftCustRef.trim() || undefined,
        purchase_order_number: draftPoNumber.trim() || undefined,
        place_of_supply_state_code: draftPosState.trim() || undefined,
      }),
    onSuccess: () => {
      toastSuccess("Draft invoice updated.");
      setEditingDraft(false);
      void qc.invalidateQueries({ queryKey: ["billing-invoice-detail", invoiceId] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Draft update failed"),
  });

  const deleteDraftMut = useMutation({
    mutationFn: () => api.delete(`/api/v1/lab/billing/invoices/${invoiceId}`),
    onSuccess: () => {
      toastSuccess("Draft invoice deleted.");
      router.push("/lab/billing/invoices");
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Draft delete failed"),
  });

  const inv = invoiceQ.data;

  return (
    <BillingShell
      title={inv ? `Invoice ${inv.invoice_number || inv.draft_reference}` : "Invoice Preview"}
      subtitle={
        inv
          ? `${String(inv.customer_snapshot_json?.name || "")} • Supply: ${
              inv.supply_category || "STANDARD"
            }`
          : undefined
      }
      backHref="/lab/billing/invoices"
      backLabel="Invoice Register"
      actions={
        inv ? (
          <div className="flex flex-wrap items-center gap-2">
            <BillingStatusPill workflowCode="TAX_INVOICE" stateCode={inv.status} />
            {inv.is_locked && (
              <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                <Lock className="h-3 w-3" />
                <span>Immutable</span>
              </span>
            )}
          </div>
        ) : undefined
      }
    >
      {inv ? (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">Invoice Total</div>
              <div className="mt-1 font-mono text-base font-bold text-slate-900">
                {formatCurrency(inv.total_amount, settings, inv.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">Paid</div>
              <div className="mt-1 font-mono text-base font-bold text-emerald-700">
                {formatCurrency(inv.paid_amount, settings, inv.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">
                Credit / Debit Notes
              </div>
              <div className="mt-1 font-mono text-xs font-semibold text-slate-700">
                -{formatCurrency(inv.credited_amount, settings, inv.currency_code)} / +
                {formatCurrency(inv.debited_amount, settings, inv.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">Outstanding</div>
              <div className="mt-1 font-mono text-base font-bold text-blue-700">
                {formatCurrency(inv.outstanding_amount, settings, inv.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">Dates</div>
              <div className="mt-1 text-[11px] text-slate-700">
                <div>Inv: {formatDate(inv.invoice_date, settings)}</div>
                <div>Due: {formatDate(inv.due_date, settings)}</div>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex flex-wrap items-center gap-2">
              {!inv.is_locked && inv.status === "DRAFT" && hasPermission("Billing:create:all") && (
                <>
                  <button
                    type="button"
                    onClick={() => setConfirmIssueOpen(true)}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-bold text-white"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    <span>Issue Tax Invoice</span>
                  </button>
                  {hasPermission("Billing:edit:all") && (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          setDraftDueDate(inv.due_date || "");
                          setDraftCustRef(inv.customer_reference || "");
                          setDraftPoNumber(inv.purchase_order_number || "");
                          setDraftPosState(inv.place_of_supply_state_code || "");
                          setEditingDraft((prev) => !prev);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                        <span>Edit Draft</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteDraftMut.mutate()}
                        disabled={deleteDraftMut.isPending}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        <span>Delete Draft</span>
                      </button>
                    </>
                  )}
                </>
              )}
              {inv.is_locked &&
                Number(inv.outstanding_amount) > 0 &&
                hasPermission("Payments:create:all") && (
                  <Link
                    href={`/lab/billing/payments/new?customerId=${inv.customer_id}&invoiceId=${inv.id}`}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-bold text-white"
                  >
                    <CreditCard className="h-4 w-4" />
                    <span>Record Payment</span>
                  </Link>
                )}
              {inv.status !== "CANCELLED" && hasPermission("Billing:approve:all") && (
                <button
                  type="button"
                  onClick={() => setConfirmCancelOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700"
                >
                  <Ban className="h-4 w-4" />
                  <span>Cancel Invoice</span>
                </button>
              )}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendMut.mutate();
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                type="email"
                value={sendEmail}
                onChange={(e) => setSendEmail(e.target.value)}
                required
                placeholder="Customer email"
                className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs"
              />
              <button
                type="submit"
                disabled={sendMut.isPending}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800"
              >
                <Mail className="h-3.5 w-3.5" />
                <span>Send Email</span>
              </button>
            </form>
          </div>

          {editingDraft && !inv.is_locked && inv.status === "DRAFT" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                updateDraftMut.mutate();
              }}
              className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-slate-50 p-4 shadow-sm sm:grid-cols-5"
            >
              <label className="space-y-1 text-[11px] font-semibold text-slate-600">
                <span>Due Date</span>
                <input
                  type="date"
                  value={draftDueDate}
                  onChange={(e) => setDraftDueDate(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                />
              </label>
              <label className="space-y-1 text-[11px] font-semibold text-slate-600">
                <span>Customer Reference</span>
                <input
                  type="text"
                  value={draftCustRef}
                  onChange={(e) => setDraftCustRef(e.target.value)}
                  placeholder="Reference"
                  className="w-full rounded-xl border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                />
              </label>
              <label className="space-y-1 text-[11px] font-semibold text-slate-600">
                <span>PO Number</span>
                <input
                  type="text"
                  value={draftPoNumber}
                  onChange={(e) => setDraftPoNumber(e.target.value)}
                  placeholder="Purchase Order #"
                  className="w-full rounded-xl border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                />
              </label>
              <label className="space-y-1 text-[11px] font-semibold text-slate-600">
                <span>Place of Supply State Code</span>
                <input
                  type="text"
                  value={draftPosState}
                  onChange={(e) => setDraftPosState(e.target.value)}
                  maxLength={5}
                  placeholder="State code"
                  className="w-full rounded-xl border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-mono"
                />
              </label>
              <div className="flex items-end gap-2">
                <button
                  type="submit"
                  disabled={updateDraftMut.isPending}
                  className="rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
                >
                  Save Draft
                </button>
                <button
                  type="button"
                  onClick={() => setEditingDraft(false)}
                  className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Description</th>
                  <th className="px-4 py-2.5">SAC/HSN</th>
                  <th className="px-4 py-2.5 text-right">Qty</th>
                  <th className="px-4 py-2.5 text-right">Taxable</th>
                  <th className="px-4 py-2.5 text-right">CGST</th>
                  <th className="px-4 py-2.5 text-right">SGST</th>
                  <th className="px-4 py-2.5 text-right">IGST</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {inv.items.map((it) => (
                  <tr key={it.id}>
                    <td className="px-4 py-2.5 font-medium">{it.description}</td>
                    <td className="px-4 py-2.5 font-mono">{it.hsn_sac_code || "—"}</td>
                    <td className="px-4 py-2.5 text-right font-mono">{it.quantity}</td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      {formatCurrency(it.taxable_value, settings, inv.currency_code)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      {formatCurrency(it.cgst_amount, settings, inv.currency_code)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      {formatCurrency(it.sgst_amount, settings, inv.currency_code)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      {formatCurrency(it.igst_amount, settings, inv.currency_code)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-bold">
                      {formatCurrency(it.line_total, settings, inv.currency_code)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <HtmlPdfPreviewFrame
            title={`Tax Invoice PDF (${inv.invoice_number || inv.draft_reference})`}
            pdfPath={`/api/v1/lab/billing/invoices/${inv.id}/pdf`}
            sha256={inv.pdf_hash_sha256}
          />
        </div>
      ) : null}

      <StepUpConfirmModal
        isOpen={confirmIssueOpen}
        onClose={() => setConfirmIssueOpen(false)}
        onConfirm={async () => {
          await issueMut.mutateAsync();
        }}
        title="Authorize Official Tax Invoice Issuance"
        description="Once issued, the invoice number is allocated gaplessly, line snapshots lock permanently, and customer ledger receivables update."
        confirmText="Issue Invoice"
        requireReason={false}
      />

      <StepUpConfirmModal
        isOpen={confirmCancelOpen}
        onClose={() => setConfirmCancelOpen(false)}
        onConfirm={async ({ reason }) => {
          await cancelMut.mutateAsync(reason || "Cancelled by Accounts Manager");
        }}
        title="Cancel Tax Invoice"
        description="Cancelling posts an audited reversal ledger entry and frees underlying inward billable sources."
        confirmText="Confirm Cancellation"
        variant="danger"
      />
    </BillingShell>
  );
}
