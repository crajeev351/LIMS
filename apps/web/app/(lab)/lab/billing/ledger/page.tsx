"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Mail, Plus } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import {
  formatCurrency,
  formatDate,
  useBillingMetadata,
  usePermissions,
} from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { CustomerSelector } from "@/components/billing/CustomerSelector";
import { HtmlPdfPreviewFrame } from "@/components/billing/HtmlPdfPreviewFrame";

interface StatementResponse {
  customer_id: string;
  customer_name: string;
  currency_code: string;
  opening_balance_brought_forward: string;
  period_total_debit: string;
  period_total_credit: string;
  closing_balance: string;
  current_advance_balance: string;
  entries: Array<{
    id: string;
    transaction_date: string;
    entry_type: string;
    source_document_number?: string | null;
    particulars: string;
    debit_amount: string;
    credit_amount: string;
    running_balance: string;
  }>;
}

interface OpeningBalanceRow {
  id: string;
  as_of_date: string;
  balance_side: string;
  amount: string;
  currency_code: string;
  status: string;
}

export default function CustomerLedgerPage() {
  return (
    <Suspense
      fallback={<div className="p-8 text-center text-xs text-slate-500">Loading ledger...</div>}
    >
      <CustomerLedgerContent />
    </Suspense>
  );
}

function CustomerLedgerContent() {
  const searchParams = useSearchParams();
  const { metadata, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [customerId, setCustomerId] = useState(searchParams.get("customerId") || "");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [entryType, setEntryType] = useState("");
  const [emailTo, setEmailTo] = useState("");

  const [obSide, setObSide] = useState("DEBIT");
  const [obAmount, setObAmount] = useState("");
  const [obDate, setObDate] = useState("");
  const [obRemarks, setObRemarks] = useState("");

  const statementQ = useQuery<StatementResponse>({
    queryKey: ["billing-customer-ledger", customerId, dateFrom, dateTo, entryType],
    queryFn: () =>
      api.get<StatementResponse>(`/api/v1/lab/billing/ledger/customers/${customerId}/statement`, {
        params: {
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
          entry_type: entryType || undefined,
        },
      }),
    enabled: Boolean(customerId),
  });

  const obQ = useQuery<OpeningBalanceRow[]>({
    queryKey: ["billing-opening-balances", customerId],
    queryFn: () =>
      api.get<OpeningBalanceRow[]>("/api/v1/lab/billing/ledger/opening-balances", {
        params: customerId ? { customer_id: customerId } : undefined,
      }),
    enabled: Boolean(customerId),
  });

  const createObMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/ledger/opening-balances", {
        customer_id: customerId,
        as_of_date: obDate,
        balance_side: obSide,
        amount: obAmount,
        remarks: obRemarks.trim(),
      }),
    onSuccess: () => {
      toastSuccess("Opening balance submitted for approval.");
      setObAmount("");
      setObRemarks("");
      void qc.invalidateQueries({ queryKey: ["billing-opening-balances", customerId] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Opening balance failed"),
  });

  const decideObMut = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: "APPROVE" | "REJECT" }) =>
      api.post(`/api/v1/lab/billing/ledger/opening-balances/${id}/decide`, {
        decision,
        reason: "Reviewed via Ledger UI",
      }),
    onSuccess: () => {
      toastSuccess("Opening balance decision applied.");
      void qc.invalidateQueries({ queryKey: ["billing-opening-balances", customerId] });
      void qc.invalidateQueries({ queryKey: ["billing-customer-ledger", customerId] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Decision failed"),
  });

  const emailMut = useMutation({
    mutationFn: () =>
      api.post(`/api/v1/lab/billing/ledger/customers/${customerId}/statement/send`, {
        recipient_email: emailTo.trim(),
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      }),
    onSuccess: () => toastSuccess("Customer ledger statement emailed."),
    onError: (err) => toastError(err instanceof Error ? err.message : "Email dispatch failed"),
  });

  const handleExportXlsx = async () => {
    try {
      const res = await api.downloadBlob(
        `/api/v1/lab/billing/ledger/customers/${customerId}/statement/xlsx`,
        { date_from: dateFrom || undefined, date_to: dateTo || undefined }
      );
      const url = URL.createObjectURL(res.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = res.filename || "customer-statement.xlsx";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Excel export failed");
    }
  };

  const stmt = statementQ.data;
  const txnTypes = metadata?.ledger_transaction_types || [];

  return (
    <BillingShell
      title="Customer Financial Ledger"
      subtitle="Chronological immutable ledger statement with running balance and maker-checker opening balances."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
    >
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-4">
        <CustomerSelector value={customerId} onChange={setCustomerId} />
        <input
          type="date"
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
          className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
        />
        <input
          type="date"
          value={dateTo}
          onChange={(e) => setDateTo(e.target.value)}
          className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
        />
        <select
          value={entryType}
          onChange={(e) => setEntryType(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
        >
          <option value="">All Entry Types</option>
          {txnTypes.map((t) => (
            <option key={t.code} value={t.code}>
              {t.display_name} ({t.normal_side})
            </option>
          ))}
        </select>
      </div>

      {stmt && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">Brought Forward</div>
              <div className="mt-1 font-mono text-base font-bold">
                {formatCurrency(stmt.opening_balance_brought_forward, settings, stmt.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">Period Debit</div>
              <div className="mt-1 font-mono text-base font-bold">
                {formatCurrency(stmt.period_total_debit, settings, stmt.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">Period Credit</div>
              <div className="mt-1 font-mono text-base font-bold text-emerald-700">
                {formatCurrency(stmt.period_total_credit, settings, stmt.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="text-[10px] font-bold uppercase text-slate-500">Closing Balance</div>
              <div className="mt-1 font-mono text-base font-bold text-blue-700">
                {formatCurrency(stmt.closing_balance, settings, stmt.currency_code)}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <button
              type="button"
              onClick={() => void handleExportXlsx()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Export Excel Statement</span>
            </button>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                emailMut.mutate();
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                type="email"
                value={emailTo}
                onChange={(e) => setEmailTo(e.target.value)}
                required
                placeholder="Send statement PDF to email"
                className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs"
              />
              <button
                type="submit"
                disabled={emailMut.isPending}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white"
              >
                <Mail className="h-3.5 w-3.5" />
                <span>Email Statement</span>
              </button>
            </form>
          </div>

          <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Date</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5">Document</th>
                  <th className="px-4 py-2.5">Particulars</th>
                  <th className="px-4 py-2.5 text-right">Debit</th>
                  <th className="px-4 py-2.5 text-right">Credit</th>
                  <th className="px-4 py-2.5 text-right">Running Balance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {stmt.entries.map((row) => (
                  <tr key={row.id}>
                    <td className="px-4 py-2">{formatDate(row.transaction_date, settings)}</td>
                    <td className="px-4 py-2 font-semibold">{row.entry_type}</td>
                    <td className="px-4 py-2 font-mono">{row.source_document_number || "—"}</td>
                    <td className="px-4 py-2">{row.particulars}</td>
                    <td className="px-4 py-2 text-right font-mono">
                      {formatCurrency(row.debit_amount, settings, stmt.currency_code)}
                    </td>
                    <td className="px-4 py-2 text-right font-mono text-emerald-700">
                      {formatCurrency(row.credit_amount, settings, stmt.currency_code)}
                    </td>
                    <td className="px-4 py-2 text-right font-mono font-bold">
                      {formatCurrency(row.running_balance, settings, stmt.currency_code)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Maker-Checker Opening Balances */}
          <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="text-sm font-bold text-slate-900">
              Opening Balance Entries (Maker-Checker)
            </h2>
            {hasPermission("Billing:create:all") && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  createObMut.mutate();
                }}
                className="grid grid-cols-1 gap-2 sm:grid-cols-5"
              >
                <input
                  type="date"
                  value={obDate}
                  onChange={(e) => setObDate(e.target.value)}
                  required
                  className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
                />
                <select
                  value={obSide}
                  onChange={(e) => setObSide(e.target.value)}
                  className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                >
                  <option value="DEBIT">DEBIT</option>
                  <option value="CREDIT">CREDIT</option>
                </select>
                <input
                  type="number"
                  step="0.01"
                  value={obAmount}
                  onChange={(e) => setObAmount(e.target.value)}
                  required
                  placeholder="Amount"
                  className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
                />
                <input
                  type="text"
                  value={obRemarks}
                  onChange={(e) => setObRemarks(e.target.value)}
                  required
                  placeholder="Migration note"
                  className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
                />
                <button
                  type="submit"
                  className="inline-flex items-center justify-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>Submit OB</span>
                </button>
              </form>
            )}
            <div className="space-y-2">
              {(obQ.data || []).map((ob) => (
                <div
                  key={ob.id}
                  className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                >
                  <span>
                    {formatDate(ob.as_of_date, settings)} • {ob.balance_side} •{" "}
                    <strong>{formatCurrency(ob.amount, settings, ob.currency_code)}</strong> •
                    Status: <strong>{ob.status}</strong>
                  </span>
                  {ob.status === "PENDING_APPROVAL" && hasPermission("Billing:approve:all") && (
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => decideObMut.mutate({ id: ob.id, decision: "APPROVE" })}
                        className="rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => decideObMut.mutate({ id: ob.id, decision: "REJECT" })}
                        className="rounded-lg bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <HtmlPdfPreviewFrame
            title="Customer Ledger Statement PDF"
            pdfPath={`/api/v1/lab/billing/ledger/customers/${customerId}/statement/pdf`}
            params={{ date_from: dateFrom || undefined, date_to: dateTo || undefined }}
          />
        </div>
      )}
    </BillingShell>
  );
}
