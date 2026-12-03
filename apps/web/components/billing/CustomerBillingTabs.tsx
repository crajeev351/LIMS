"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, ExternalLink, ShieldAlert, Wallet } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import {
  formatCurrency,
  formatDate,
  useBillingMetadata,
  usePermissions,
} from "@/hooks/useBillingMetadata";
import { BillingStatusPill } from "./BillingStatusPill";
import { StepUpConfirmModal } from "./StepUpConfirmModal";

interface CustomerCreditSummary {
  customer_id: string;
  customer_code: string;
  customer_name: string;
  billing_name?: string | null;
  state_code?: string | null;
  currency_code: string;
  payment_term_code?: string | null;
  effective_credit_days: number;
  credit_limit?: string | null;
  credit_period_days_override?: number | null;
  credit_hold_status: string;
  outstanding_balance: string;
  overdue_balance: string;
  advance_balance: string;
  open_pending_inward_value: string;
  total_exposure: string;
  available_credit?: string | null;
  is_credit_limit_exceeded: boolean;
  policy_action: string;
}

interface CustomerInvoiceTabRow {
  id: string;
  invoice_number?: string | null;
  draft_reference: string;
  invoice_date: string;
  due_date: string;
  currency_code: string;
  total_amount: string;
  paid_amount: string;
  outstanding_amount: string;
  status: string;
  is_locked: boolean;
}

interface CustomerPaymentTabRow {
  id: string;
  payment_date: string;
  amount: string;
  currency_code: string;
  payment_method_code: string;
  payment_reference?: string | null;
  is_advance: boolean;
  status: string;
}

interface CustomerLedgerTabRow {
  id: string;
  transaction_date: string;
  entry_type: string;
  source_document_number?: string | null;
  particulars: string;
  currency_code: string;
  debit_amount: string;
  credit_amount: string;
  running_balance: string;
}

interface CustomerBillingTabsProps {
  customerId: string;
}

export function CustomerBillingTabs({ customerId }: CustomerBillingTabsProps) {
  const { settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<"invoices" | "payments" | "ledger" | "credit">("invoices");
  const [creditLimitInput, setCreditLimitInput] = useState("");
  const [creditDaysInput, setCreditDaysInput] = useState("");
  const [holdStatusInput, setHoldStatusInput] = useState("NONE");
  const [confirmSaveCredit, setConfirmSaveCredit] = useState(false);

  const summaryQ = useQuery<CustomerCreditSummary>({
    queryKey: ["customer-credit-summary", customerId],
    queryFn: () =>
      api.get<CustomerCreditSummary>(`/api/v1/lab/customers/${customerId}/credit-summary`),
    enabled: Boolean(customerId),
  });

  const invoicesQ = useQuery<CustomerInvoiceTabRow[]>({
    queryKey: ["customer-invoices-tab", customerId],
    queryFn: () => api.get<CustomerInvoiceTabRow[]>(`/api/v1/lab/customers/${customerId}/invoices`),
    enabled: Boolean(customerId) && tab === "invoices",
  });

  const paymentsQ = useQuery<CustomerPaymentTabRow[]>({
    queryKey: ["customer-payments-tab", customerId],
    queryFn: () => api.get<CustomerPaymentTabRow[]>(`/api/v1/lab/customers/${customerId}/payments`),
    enabled: Boolean(customerId) && tab === "payments",
  });

  const ledgerQ = useQuery<CustomerLedgerTabRow[]>({
    queryKey: ["customer-ledger-tab", customerId],
    queryFn: () => api.get<CustomerLedgerTabRow[]>(`/api/v1/lab/customers/${customerId}/ledger`),
    enabled: Boolean(customerId) && tab === "ledger",
  });

  const updateCreditMut = useMutation({
    mutationFn: (reason: string) =>
      api.patch(`/api/v1/lab/billing/credit/customers/${customerId}`, {
        credit_limit: creditLimitInput.trim() ? creditLimitInput.trim() : null,
        credit_period_days_override: creditDaysInput.trim() ? Number(creditDaysInput.trim()) : null,
        credit_hold_status: holdStatusInput,
        reason,
      }),
    onSuccess: () => {
      toastSuccess("Customer credit controls updated.");
      void queryClient.invalidateQueries({ queryKey: ["customer-credit-summary", customerId] });
    },
    onError: (err) =>
      toastError(err instanceof Error ? err.message : "Failed to update credit settings"),
  });

  const handleDownloadStatement = async (fmt: "pdf" | "xlsx") => {
    try {
      const res = await api.downloadBlob(
        `/api/v1/lab/billing/ledger/customers/${customerId}/statement/${fmt}`
      );
      const url = URL.createObjectURL(res.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = res.filename || `statement.${fmt}`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Statement export failed");
    }
  };

  const summary = summaryQ.data;

  return (
    <div className="space-y-4">
      {summary && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Outstanding</div>
            <div className="mt-1 text-base font-bold text-slate-900">
              {formatCurrency(summary.outstanding_balance, settings, summary.currency_code)}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Overdue</div>
            <div className="mt-1 text-base font-bold text-rose-700">
              {formatCurrency(summary.overdue_balance, settings, summary.currency_code)}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] font-semibold uppercase text-slate-500">Advance Credit</div>
            <div className="mt-1 text-base font-bold text-emerald-700">
              {formatCurrency(summary.advance_balance, settings, summary.currency_code)}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] font-semibold uppercase text-slate-500">
              Available Credit
            </div>
            <div className="mt-1 text-base font-bold text-blue-700">
              {summary.available_credit != null
                ? formatCurrency(summary.available_credit, settings, summary.currency_code)
                : "Unlimited"}
            </div>
          </div>
        </div>
      )}

      {summary?.is_credit_limit_exceeded && (
        <div className="flex items-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900">
          <ShieldAlert className="h-4 w-4 text-amber-700" />
          <span>
            Credit limit threshold exceeded ({summary.policy_action}). Hold status:{" "}
            {summary.credit_hold_status}
          </span>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["invoices", "Invoices"],
              ["payments", "Payments"],
              ["ledger", "Ledger Statement"],
              ["credit", "Credit Controls"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                tab === key
                  ? "bg-slate-900 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleDownloadStatement("pdf")}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-3.5 w-3.5" />
            <span>PDF Statement</span>
          </button>
          <button
            type="button"
            onClick={() => void handleDownloadStatement("xlsx")}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-3.5 w-3.5" />
            <span>Excel Statement</span>
          </button>
        </div>
      </div>

      {tab === "invoices" && (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Invoice #</th>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Due Date</th>
                <th className="px-3 py-2 text-right">Total</th>
                <th className="px-3 py-2 text-right">Outstanding</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(invoicesQ.data || []).map((row) => (
                <tr key={row.id}>
                  <td className="px-3 py-2 font-mono font-semibold text-slate-900">
                    {row.invoice_number || row.draft_reference}
                  </td>
                  <td className="px-3 py-2">{formatDate(row.invoice_date, settings)}</td>
                  <td className="px-3 py-2">{formatDate(row.due_date, settings)}</td>
                  <td className="px-3 py-2 text-right font-mono">
                    {formatCurrency(row.total_amount, settings, row.currency_code)}
                  </td>
                  <td className="px-3 py-2 text-right font-mono font-semibold">
                    {formatCurrency(row.outstanding_amount, settings, row.currency_code)}
                  </td>
                  <td className="px-3 py-2">
                    <BillingStatusPill workflowCode="TAX_INVOICE" stateCode={row.status} />
                  </td>
                  <td className="px-3 py-2">
                    <Link
                      href={`/lab/billing/invoices/${row.id}`}
                      className="inline-flex items-center gap-1 font-semibold text-blue-700 hover:underline"
                    >
                      <span>Open</span>
                      <ExternalLink className="h-3 w-3" />
                    </Link>
                  </td>
                </tr>
              ))}
              {!invoicesQ.isLoading && (invoicesQ.data || []).length === 0 && (
                <tr>
                  <td colSpan={7} className="px-3 py-6 text-center text-slate-400">
                    No invoices recorded for this customer.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {tab === "payments" && (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Method</th>
                <th className="px-3 py-2">Reference</th>
                <th className="px-3 py-2 text-right">Amount</th>
                <th className="px-3 py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(paymentsQ.data || []).map((row) => (
                <tr key={row.id}>
                  <td className="px-3 py-2">{formatDate(row.payment_date, settings)}</td>
                  <td className="px-3 py-2 font-semibold">{row.payment_method_code}</td>
                  <td className="px-3 py-2 font-mono">{row.payment_reference || "—"}</td>
                  <td className="px-3 py-2 text-right font-mono font-semibold">
                    {formatCurrency(row.amount, settings, row.currency_code)}
                  </td>
                  <td className="px-3 py-2">
                    <BillingStatusPill workflowCode="PAYMENT" stateCode={row.status} />
                  </td>
                </tr>
              ))}
              {!paymentsQ.isLoading && (paymentsQ.data || []).length === 0 && (
                <tr>
                  <td colSpan={5} className="px-3 py-6 text-center text-slate-400">
                    No payments recorded for this customer.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {tab === "ledger" && (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Document</th>
                <th className="px-3 py-2">Particulars</th>
                <th className="px-3 py-2 text-right">Debit</th>
                <th className="px-3 py-2 text-right">Credit</th>
                <th className="px-3 py-2 text-right">Balance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(ledgerQ.data || []).map((row) => (
                <tr key={row.id}>
                  <td className="px-3 py-2">{formatDate(row.transaction_date, settings)}</td>
                  <td className="px-3 py-2 font-semibold">{row.entry_type}</td>
                  <td className="px-3 py-2 font-mono">{row.source_document_number || "—"}</td>
                  <td className="px-3 py-2">{row.particulars}</td>
                  <td className="px-3 py-2 text-right font-mono">
                    {formatCurrency(row.debit_amount, settings, row.currency_code)}
                  </td>
                  <td className="px-3 py-2 text-right font-mono">
                    {formatCurrency(row.credit_amount, settings, row.currency_code)}
                  </td>
                  <td className="px-3 py-2 text-right font-mono font-bold">
                    {formatCurrency(row.running_balance, settings, row.currency_code)}
                  </td>
                </tr>
              ))}
              {!ledgerQ.isLoading && (ledgerQ.data || []).length === 0 && (
                <tr>
                  <td colSpan={7} className="px-3 py-6 text-center text-slate-400">
                    No ledger postings yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {tab === "credit" && (
        <div className="space-y-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-bold text-slate-900">
              <Wallet className="h-4 w-4 text-blue-700" />
              <span>Credit Limit &amp; Hold Controls</span>
            </div>
            <Link
              href={`/lab/billing/ledger?customerId=${customerId}`}
              className="text-xs font-semibold text-blue-700 hover:underline"
            >
              Open Full Customer Ledger
            </Link>
          </div>
          {summary && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                  Credit Limit ({summary.currency_code})
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={creditLimitInput || summary.credit_limit || ""}
                  onChange={(e) => setCreditLimitInput(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                  Credit Period Days Override
                </label>
                <input
                  type="number"
                  value={creditDaysInput || String(summary.credit_period_days_override ?? "")}
                  onChange={(e) => setCreditDaysInput(e.target.value)}
                  placeholder={String(summary.effective_credit_days)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                  Hold Status
                </label>
                <select
                  value={holdStatusInput || summary.credit_hold_status}
                  onChange={(e) => setHoldStatusInput(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                >
                  <option value="NONE">NONE</option>
                  <option value="SOFT_HOLD">SOFT_HOLD</option>
                  <option value="HARD_HOLD">HARD_HOLD</option>
                </select>
              </div>
            </div>
          )}
          {hasPermission("Billing:edit:all") && (
            <button
              type="button"
              onClick={() => setConfirmSaveCredit(true)}
              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              Update Credit Settings
            </button>
          )}
          <StepUpConfirmModal
            isOpen={confirmSaveCredit}
            onClose={() => setConfirmSaveCredit(false)}
            onConfirm={async ({ reason }) => {
              await updateCreditMut.mutateAsync(reason || "Updated credit settings");
            }}
            title="Update Customer Credit Controls"
            description="Changing credit limits or hold statuses affects future inward checks."
            confirmText="Save Credit Controls"
          />
        </div>
      )}
    </div>
  );
}
