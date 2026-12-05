"use client";

import { useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRightLeft, Mail, Trash2 } from "lucide-react";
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

interface QuotationDetail {
  id: string;
  quotation_number: string;
  quotation_date: string;
  validity_date: string;
  customer_id: string;
  currency_code: string;
  subtotal_amount: string;
  discount_amount: string;
  taxable_amount: string;
  tax_amount: string;
  total_payable_amount: string;
  status: string;
  pdf_hash_sha256?: string | null;
  requires_discount_approval: boolean;
  items: Array<{
    id: string;
    description: string;
    quantity: string;
    unit_rate: string;
    discount_amount: string;
    discount_percent?: string;
    taxable_value: string;
    tax_amount: string;
    line_total: string;
  }>;
}

export default function QuotationPreviewPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const quotationId = String(params?.id || "");
  const { getTransitionsFrom, getLabelText, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [sendEmail, setSendEmail] = useState("");
  const [transitionReason, setTransitionReason] = useState("");

  const quoteQ = useQuery<QuotationDetail>({
    queryKey: ["billing-quotation-detail", quotationId],
    queryFn: () => api.get<QuotationDetail>(`/api/v1/lab/billing/quotations/${quotationId}`),
    enabled: Boolean(quotationId),
  });

  const transitionMut = useMutation({
    mutationFn: (target_state: string) =>
      api.post(`/api/v1/lab/billing/quotations/${quotationId}/transition`, {
        target_state,
        reason: transitionReason.trim() || undefined,
      }),
    onSuccess: () => {
      toastSuccess("Quotation status updated.");
      setTransitionReason("");
      void qc.invalidateQueries({ queryKey: ["billing-quotation-detail", quotationId] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Transition failed"),
  });

  const sendMut = useMutation({
    mutationFn: () =>
      api.post(`/api/v1/lab/billing/quotations/${quotationId}/send`, {
        recipient_email: sendEmail.trim(),
      }),
    onSuccess: () => {
      toastSuccess("Quotation PDF dispatched via email.");
      void qc.invalidateQueries({ queryKey: ["billing-quotation-detail", quotationId] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to send quotation"),
  });

  const convertMut = useMutation({
    mutationFn: (target_type: "PROFORMA" | "INVOICE_DRAFT") =>
      api.post<{ target_type: string; target_id: string }>(
        `/api/v1/lab/billing/quotations/${quotationId}/convert`,
        { target_type }
      ),
    onSuccess: (res) => {
      toastSuccess(`Converted quotation to ${res.target_type}.`);
      if (res.target_type === "INVOICE_DRAFT") {
        router.push(`/lab/billing/invoices/${res.target_id}`);
      } else {
        router.push("/lab/billing/proformas");
      }
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Conversion failed"),
  });

  const deleteDraftMut = useMutation({
    mutationFn: () => api.delete(`/api/v1/lab/billing/quotations/${quotationId}`),
    onSuccess: () => {
      toastSuccess("Draft quotation deleted.");
      void qc.invalidateQueries({ queryKey: ["billing-quotations"] });
      router.push("/lab/billing/quotations");
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to delete draft"),
  });

  const q = quoteQ.data;
  const nextTransitions = q ? getTransitionsFrom("QUOTATION", q.status) : [];
  const mandatoryNotice = getLabelText("QUOTATION_NOT_TAX_INVOICE");

  return (
    <BillingShell
      title={q ? `Quotation ${q.quotation_number}` : "Quotation Preview"}
      subtitle={mandatoryNotice || undefined}
      backHref="/lab/billing/quotations"
      backLabel="Quotations"
      actions={q ? <BillingStatusPill workflowCode="QUOTATION" stateCode={q.status} /> : undefined}
    >
      {q ? (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs text-slate-600">
              Date: <strong>{formatDate(q.quotation_date, settings)}</strong> • Valid Until:{" "}
              <strong>{formatDate(q.validity_date, settings)}</strong> • Discount:{" "}
              <strong className="text-emerald-700">
                {formatCurrency(q.discount_amount, settings, q.currency_code)}
              </strong>{" "}
              • Tax: <strong>{formatCurrency(q.tax_amount, settings, q.currency_code)}</strong> •
              Total:{" "}
              <strong className="text-slate-900">
                {formatCurrency(q.total_payable_amount, settings, q.currency_code)}
              </strong>
            </div>

            {hasPermission("Billing:edit:all") && (
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={transitionReason}
                  onChange={(e) => setTransitionReason(e.target.value)}
                  placeholder="Optional transition note"
                  className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs"
                />
                {nextTransitions.map((t) => (
                  <button
                    key={t.to_state_code}
                    type="button"
                    onClick={() => transitionMut.mutate(t.to_state_code)}
                    className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
                  >
                    {t.transition_name}
                  </button>
                ))}
                {q.status === "ACCEPTED" && (
                  <>
                    <button
                      type="button"
                      onClick={() => convertMut.mutate("PROFORMA")}
                      className="inline-flex items-center gap-1 rounded-xl bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white"
                    >
                      <ArrowRightLeft className="h-3.5 w-3.5" />
                      <span>Convert to Proforma</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => convertMut.mutate("INVOICE_DRAFT")}
                      className="inline-flex items-center gap-1 rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white"
                    >
                      <ArrowRightLeft className="h-3.5 w-3.5" />
                      <span>Convert to Invoice Draft</span>
                    </button>
                  </>
                )}
                {q.status === "DRAFT" && (
                  <button
                    type="button"
                    onClick={() => deleteDraftMut.mutate()}
                    disabled={deleteDraftMut.isPending}
                    className="inline-flex items-center gap-1 rounded-xl border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Delete Draft</span>
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Email dispatch bar */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMut.mutate();
            }}
            className="flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <input
              type="email"
              value={sendEmail}
              onChange={(e) => setSendEmail(e.target.value)}
              required
              placeholder="Customer email for quotation dispatch"
              className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={sendMut.isPending}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white"
            >
              <Mail className="h-3.5 w-3.5" />
              <span>Send Quotation Email</span>
            </button>
          </form>

          {/* Items Table */}
          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Description</th>
                  <th className="px-4 py-2.5 text-right">Qty</th>
                  <th className="px-4 py-2.5 text-right">Rate</th>
                  <th className="px-4 py-2.5 text-right">Discount</th>
                  <th className="px-4 py-2.5 text-right">Taxable</th>
                  <th className="px-4 py-2.5 text-right">Tax</th>
                  <th className="px-4 py-2.5 text-right">Line Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {q.items.map((it) => (
                  <tr key={it.id}>
                    <td className="px-4 py-2.5">{it.description}</td>
                    <td className="px-4 py-2.5 text-right font-mono">{it.quantity}</td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      {formatCurrency(it.unit_rate, settings, q.currency_code)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-emerald-700">
                      {formatCurrency(it.discount_amount, settings, q.currency_code)}
                      {it.discount_percent && Number(it.discount_percent) > 0
                        ? ` (${it.discount_percent}%)`
                        : ""}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      {formatCurrency(it.taxable_value, settings, q.currency_code)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono">
                      {formatCurrency(it.tax_amount, settings, q.currency_code)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-bold">
                      {formatCurrency(it.line_total, settings, q.currency_code)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <HtmlPdfPreviewFrame
            title={`Quotation PDF (${q.quotation_number})`}
            pdfPath={`/api/v1/lab/billing/quotations/${q.id}/pdf`}
            sha256={q.pdf_hash_sha256}
          />
        </div>
      ) : null}
    </BillingShell>
  );
}
