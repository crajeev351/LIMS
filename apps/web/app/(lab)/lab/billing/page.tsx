"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUpRight,
  BarChart3,
  BookOpen,
  CreditCard,
  FileText,
  Receipt,
  Scale,
  Wallet,
} from "lucide-react";
import { api } from "@/services/api";
import { BillingShell } from "@/components/billing/BillingShell";
import {
  formatCurrency,
  formatDate,
  resolveColorClasses,
  useBillingMetadata,
} from "@/hooks/useBillingMetadata";

interface DashboardKpiData {
  as_of_date: string;
  currency_code: string;
  financial_year_label: string;
  month_start_date: string;
  fy_start_date: string;
  total_billed_this_month: string;
  total_billed_fy: string;
  total_tax_billed_fy: string;
  total_collected_this_month: string;
  total_collected_fy: string;
  total_credit_notes_fy: string;
  total_debit_notes_fy: string;
  total_refunds_fy: string;
  net_ledger_receivables: string;
  total_open_invoice_outstanding: string;
  total_overdue_amount: string;
  total_advance_balance: string;
  pending_payments_count: number;
  pending_approvals_count: number;
  approved_expenses_fy: string;
  monthly_revenue_trend: Array<{
    month_key: string;
    billed_gross: string;
    debit_notes: string;
    credit_notes: string;
    net_revenue: string;
    collected: string;
    expenses: string;
  }>;
  payment_method_breakdown: Array<{
    payment_method_code: string;
    payment_count: number;
    total_amount: string;
  }>;
  ageing_buckets: Array<{
    bucket_code: string;
    label: string;
    color_code: string;
    invoice_count: number;
    amount: string;
  }>;
}

export default function AccountsDashboardPage() {
  const { settings } = useBillingMetadata();

  const kpiQ = useQuery<DashboardKpiData>({
    queryKey: ["billing-dashboard-kpis"],
    queryFn: () => api.get<DashboardKpiData>("/api/v1/lab/billing/dashboard/kpis"),
  });

  const kpis = kpiQ.data;
  const currency = kpis?.currency_code || settings?.currency_code;

  return (
    <BillingShell
      title="Accounts & Billing Dashboard"
      subtitle={
        kpis
          ? `Financial Year ${kpis.financial_year_label} • As of ${formatDate(
              kpis.as_of_date,
              settings
            )}`
          : "Live accounts receivables, collections, ageing, and FY analytics"
      }
      actions={
        <div className="flex flex-wrap gap-2">
          <Link
            href="/lab/billing/invoices/new"
            className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-blue-700"
          >
            <FileText className="h-4 w-4" />
            <span>New Tax Invoice</span>
          </Link>
          <Link
            href="/lab/billing/payments/new"
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-bold text-white hover:bg-slate-800"
          >
            <CreditCard className="h-4 w-4" />
            <span>Record Payment</span>
          </Link>
        </div>
      }
    >
      {kpiQ.isLoading ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
          Loading financial metrics...
        </div>
      ) : kpis ? (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] font-bold uppercase text-slate-500">
                Billed This Month
              </div>
              <div className="mt-1 text-2xl font-bold text-slate-900">
                {formatCurrency(kpis.total_billed_this_month, settings, currency)}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                FY Total: {formatCurrency(kpis.total_billed_fy, settings, currency)}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] font-bold uppercase text-slate-500">
                Collected This Month
              </div>
              <div className="mt-1 text-2xl font-bold text-emerald-700">
                {formatCurrency(kpis.total_collected_this_month, settings, currency)}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                FY Collected: {formatCurrency(kpis.total_collected_fy, settings, currency)}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] font-bold uppercase text-slate-500">Open Outstanding</div>
              <div className="mt-1 text-2xl font-bold text-blue-700">
                {formatCurrency(kpis.total_open_invoice_outstanding, settings, currency)}
              </div>
              <div className="mt-1 text-[11px] text-rose-600">
                Overdue: {formatCurrency(kpis.total_overdue_amount, settings, currency)}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-[11px] font-bold uppercase text-slate-500">Pending Queue</div>
              <div className="mt-1 flex items-baseline gap-3">
                <span className="text-2xl font-bold text-amber-700">
                  {kpis.pending_payments_count}
                </span>
                <span className="text-xs text-slate-600">Payments to verify</span>
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                Pending approvals: {kpis.pending_approvals_count} • Advances:{" "}
                {formatCurrency(kpis.total_advance_balance, settings, currency)}
              </div>
            </div>
          </div>

          {/* Quick Navigation Grid */}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
            {[
              { href: "/lab/billing/quotations", label: "Quotations", icon: FileText },
              { href: "/lab/billing/invoices", label: "Invoice Register", icon: Receipt },
              {
                href: "/lab/billing/payments/verification",
                label: "Verify Payments",
                icon: CreditCard,
              },
              { href: "/lab/billing/ledger", label: "Customer Ledger", icon: BookOpen },
              { href: "/lab/billing/outstanding", label: "Ageing & Follow-up", icon: Scale },
              { href: "/lab/billing/reports", label: "14 Financial Reports", icon: BarChart3 },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-3.5 py-3 text-xs font-semibold text-slate-800 shadow-2xs transition hover:border-blue-300 hover:bg-blue-50/40"
                >
                  <span className="inline-flex items-center gap-2">
                    <Icon className="h-4 w-4 text-blue-600" />
                    <span>{item.label}</span>
                  </span>
                  <ArrowUpRight className="h-3.5 w-3.5 text-slate-400" />
                </Link>
              );
            })}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* Ageing Buckets */}
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-bold text-slate-900">Receivables Ageing</h2>
                <Link
                  href="/lab/billing/outstanding"
                  className="text-xs font-semibold text-blue-700 hover:underline"
                >
                  Manage Overdue
                </Link>
              </div>
              <div className="space-y-2.5">
                {kpis.ageing_buckets.map((b) => {
                  const colors = resolveColorClasses(b.color_code);
                  return (
                    <div
                      key={b.bucket_code}
                      className={`flex items-center justify-between rounded-xl border px-3 py-2 text-xs ${colors.bg} ${colors.border}`}
                    >
                      <div>
                        <span className={`font-bold ${colors.text}`}>{b.label}</span>
                        <span className="ml-2 text-[11px] text-slate-500">
                          ({b.invoice_count} invoices)
                        </span>
                      </div>
                      <span className={`font-mono font-bold ${colors.text}`}>
                        {formatCurrency(b.amount, settings, currency)}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Payment Method Breakdown & FY Summary */}
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-bold text-slate-900">
                  Payment Mix &amp; FY Adjustments
                </h2>
                <Wallet className="h-4 w-4 text-slate-400" />
              </div>
              <div className="space-y-2">
                {kpis.payment_method_breakdown.map((pm) => (
                  <div
                    key={pm.payment_method_code}
                    className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                  >
                    <span className="font-semibold text-slate-800">
                      {pm.payment_method_code} ({pm.payment_count})
                    </span>
                    <span className="font-mono font-bold text-slate-900">
                      {formatCurrency(pm.total_amount, settings, currency)}
                    </span>
                  </div>
                ))}
                {kpis.payment_method_breakdown.length === 0 && (
                  <p className="py-4 text-center text-xs text-slate-400">
                    No verified payments yet.
                  </p>
                )}
              </div>
              <div className="mt-4 grid grid-cols-3 gap-2 border-t border-slate-100 pt-3 text-xs">
                <div>
                  <div className="text-[10px] font-bold uppercase text-slate-400">Credit Notes</div>
                  <div className="font-mono font-semibold text-slate-800">
                    {formatCurrency(kpis.total_credit_notes_fy, settings, currency)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] font-bold uppercase text-slate-400">Refunds</div>
                  <div className="font-mono font-semibold text-slate-800">
                    {formatCurrency(kpis.total_refunds_fy, settings, currency)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] font-bold uppercase text-slate-400">
                    Expenses (FY)
                  </div>
                  <div className="font-mono font-semibold text-slate-800">
                    {formatCurrency(kpis.approved_expenses_fy, settings, currency)}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Monthly Trend Table */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-bold text-slate-900">
              Monthly Revenue vs Collections
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Month</th>
                    <th className="px-3 py-2 text-right">Billed</th>
                    <th className="px-3 py-2 text-right">Credit Notes</th>
                    <th className="px-3 py-2 text-right">Net Revenue</th>
                    <th className="px-3 py-2 text-right">Collected</th>
                    <th className="px-3 py-2 text-right">Expenses</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {kpis.monthly_revenue_trend.map((pt) => (
                    <tr key={pt.month_key}>
                      <td className="px-3 py-2 font-mono font-semibold">{pt.month_key}</td>
                      <td className="px-3 py-2 text-right font-mono">
                        {formatCurrency(pt.billed_gross, settings, currency)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono text-rose-700">
                        {formatCurrency(pt.credit_notes, settings, currency)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono font-semibold">
                        {formatCurrency(pt.net_revenue, settings, currency)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono text-emerald-700">
                        {formatCurrency(pt.collected, settings, currency)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono">
                        {formatCurrency(pt.expenses, settings, currency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : null}
    </BillingShell>
  );
}
