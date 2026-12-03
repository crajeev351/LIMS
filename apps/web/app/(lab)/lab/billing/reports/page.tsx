"use client";

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, Mail, Play } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { formatCurrency, useBillingMetadata, usePermissions } from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";

interface ReportResult {
  report_code: string;
  report_name: string;
  category: string;
  currency_code: string;
  columns: Array<{ key: string; label: string; data_type: string }>;
  rows: Array<Record<string, unknown>>;
  summary: Record<string, unknown>;
  row_count: number;
}

export default function FinancialReportsPage() {
  const { metadata, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();

  const [reportCode, setReportCode] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [emailTo, setEmailTo] = useState("");

  const reportsList = metadata?.financial_reports || [];
  const activeReportCode = reportCode || reportsList[0]?.report_code || "";

  const reportQ = useQuery<ReportResult>({
    queryKey: ["billing-financial-report", activeReportCode, dateFrom, dateTo],
    queryFn: () =>
      api.get<ReportResult>(`/api/v1/lab/billing/reports/${activeReportCode}`, {
        params: { date_from: dateFrom || undefined, date_to: dateTo || undefined },
      }),
    enabled: Boolean(activeReportCode),
  });

  const emailMut = useMutation({
    mutationFn: () =>
      api.post(`/api/v1/lab/billing/reports/${activeReportCode}/email`, {
        recipient_email: emailTo.trim(),
        export_format: "PDF",
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      }),
    onSuccess: () => toastSuccess("Financial report emailed."),
    onError: (err) => toastError(err instanceof Error ? err.message : "Email dispatch failed"),
  });

  const handleDownloadExport = async (fmt: "PDF" | "XLSX" | "CSV") => {
    try {
      const res = await api.downloadBlob(`/api/v1/lab/billing/reports/${activeReportCode}/export`, {
        format: fmt,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      const url = URL.createObjectURL(res.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = res.filename || `${activeReportCode}.${fmt.toLowerCase()}`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Export failed");
    }
  };

  const result = reportQ.data;

  return (
    <BillingShell
      title="Financial Reports"
      subtitle="All 14 configurable financial, GST, collections, and revenue analytics reports."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
    >
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-5">
        <select
          value={activeReportCode}
          onChange={(e) => setReportCode(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold md:col-span-2"
        >
          {reportsList.map((r) => (
            <option key={r.report_code} value={r.report_code}>
              {r.name} ({r.category})
            </option>
          ))}
        </select>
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
        <button
          type="button"
          onClick={() => void reportQ.refetch()}
          className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
        >
          <Play className="h-3.5 w-3.5" />
          <span>Run Report</span>
        </button>
      </div>

      {hasPermission("Billing:export:all") && activeReportCode && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap gap-2">
            {(["PDF", "XLSX", "CSV"] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() => void handleDownloadExport(fmt)}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Export {fmt}</span>
              </button>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              emailMut.mutate();
            }}
            className="flex flex-wrap gap-2"
          >
            <input
              type="email"
              value={emailTo}
              onChange={(e) => setEmailTo(e.target.value)}
              required
              placeholder="Recipient email"
              className="rounded-xl border border-slate-300 px-3 py-1.5 text-xs"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded-xl bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white"
            >
              <Mail className="h-3.5 w-3.5" />
              <span>Email Report</span>
            </button>
          </form>
        </div>
      )}

      {result && (
        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 text-xs font-bold text-slate-900">
            {result.report_name} ({result.row_count} rows)
          </div>
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
              <tr>
                {result.columns.map((c) => (
                  <th key={c.key} className="px-3 py-2">
                    {c.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {result.rows.map((row, i) => (
                <tr key={i}>
                  {result.columns.map((c) => {
                    const val = row[c.key];
                    return (
                      <td key={c.key} className="px-3 py-2 font-mono">
                        {c.data_type === "money"
                          ? formatCurrency(String(val ?? 0), settings, result.currency_code)
                          : String(val ?? "—")}
                      </td>
                    );
                  })}
                </tr>
              ))}
              {result.rows.length === 0 && (
                <tr>
                  <td
                    colSpan={result.columns.length || 1}
                    className="px-3 py-6 text-center text-slate-400"
                  >
                    No matching records for the selected period.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </BillingShell>
  );
}
