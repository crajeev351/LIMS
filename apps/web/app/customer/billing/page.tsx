"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Download, ExternalLink, FileText, Receipt, ShieldCheck } from "lucide-react";
import { api } from "@/services/api";

const CUSTOMER_ACCESS_TOKEN_KEY = "lims_customer_access_token";

interface CustomerInvoiceRow {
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
  derived_payment_status: string;
}

interface CustomerReceiptRow {
  id: string;
  payment_date: string;
  amount: string;
  currency_code: string;
  payment_method_code: string;
  payment_reference?: string | null;
  is_advance: boolean;
  receipt?: {
    id: string;
    receipt_number: string;
    receipt_date: string;
  } | null;
}

export default function CustomerPortalBillingPage() {
  const router = useRouter();
  const [invoices, setInvoices] = useState<CustomerInvoiceRow[]>([]);
  const [receipts, setReceipts] = useState<CustomerReceiptRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const ensureAuth = useCallback((): string | null => {
    if (typeof window === "undefined") return null;
    const token =
      window.localStorage.getItem(CUSTOMER_ACCESS_TOKEN_KEY) ||
      window.sessionStorage.getItem(CUSTOMER_ACCESS_TOKEN_KEY);
    if (!token) {
      router.replace("/customer/login");
      return null;
    }
    api.setAccessToken(token);
    return token;
  }, [router]);

  const loadBilling = useCallback(async () => {
    const token = ensureAuth();
    if (!token) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const [invData, recData] = await Promise.all([
        api.get<CustomerInvoiceRow[]>("/api/v1/customer-portal/invoices"),
        api.get<CustomerReceiptRow[]>("/api/v1/customer-portal/receipts"),
      ]);
      setInvoices(Array.isArray(invData) ? invData : []);
      setReceipts(Array.isArray(recData) ? recData : []);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load invoices & receipts.");
    } finally {
      setLoading(false);
    }
  }, [ensureAuth]);

  useEffect(() => {
    void loadBilling();
  }, [loadBilling]);

  const handleOpenPdf = async (path: string, filename: string, id: string, download = false) => {
    const token = ensureAuth();
    if (!token) return;
    setBusyId(id);
    setErrorMsg(null);
    try {
      const blob = await api.downloadCustomerPortalReportPdfBlob(path);
      const url = window.URL.createObjectURL(blob);
      if (download) {
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
      } else {
        window.open(url, "_blank", "noopener,noreferrer");
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load PDF document.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="h-[52px] bg-surface border-b border-line px-6 flex items-center">
        <div className="max-w-7xl w-full mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link
              href="/customer/dashboard"
              className="inline-flex items-center gap-1.5 text-[13px] font-medium text-ink-muted hover:text-ink transition-colors"
            >
              <ArrowLeft className="w-4 h-4" /> Dashboard
            </Link>
            <span className="text-line-strong">/</span>
            <h1 className="text-sm font-semibold text-ink flex items-center gap-2">
              <Receipt className="w-4 h-4 text-ink-muted" /> Billing &amp; Receipts
            </h1>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/customer/reports"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-line-strong bg-surface text-ink text-xs font-medium hover:bg-surface-muted/60 transition-colors"
            >
              <FileText className="w-3.5 h-3.5 text-ink-muted" /> Released Reports
            </Link>
            <Link
              href="/customer/verify"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-primary/25 bg-status-info-tint text-primary text-xs font-medium hover:bg-primary/10 transition-colors"
            >
              <ShieldCheck className="w-3.5 h-3.5" /> Verify ULR
            </Link>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-6 space-y-5">
        {errorMsg && (
          <div className="rounded-lg border border-status-error/25 bg-status-error-tint px-4 py-3 text-sm text-status-error-ink">
            {errorMsg}
          </div>
        )}

        {/* GST Tax Invoices */}
        <section className="bg-surface rounded-xl border border-line overflow-hidden">
          <div className="px-5 py-3.5 border-b border-line flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink">GST Tax Invoices</h2>
            <span className="text-xs text-ink-muted tabular-nums">
              {invoices.length} invoice(s)
            </span>
          </div>
          {loading ? (
            <div className="p-8 text-center text-sm text-ink-muted">Loading tax invoices...</div>
          ) : invoices.length === 0 ? (
            <div className="p-8 text-center text-sm text-ink-muted">
              No issued GST tax invoices found for your customer account yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[13px] tabular-nums">
                <thead className="bg-surface-muted border-b border-line text-left text-[11px] font-semibold uppercase tracking-[0.03em] text-ink-muted">
                  <tr>
                    <th className="px-4 py-2.5">Invoice #</th>
                    <th className="px-4 py-2.5">Invoice Date</th>
                    <th className="px-4 py-2.5">Due Date</th>
                    <th className="px-4 py-2.5 text-right">Total</th>
                    <th className="px-4 py-2.5 text-right">Outstanding</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5 text-right">PDF</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {invoices.map((inv) => {
                    const num = inv.invoice_number || inv.draft_reference;
                    const fname = `${num.replace(/\//g, "_")}.pdf`;
                    const path = `/api/v1/customer-portal/invoices/${inv.id}/pdf`;
                    return (
                      <tr key={inv.id} className="hover:bg-surface-subtle transition-colors">
                        <td className="px-4 py-3 font-mono text-xs font-semibold text-primary">
                          {num}
                        </td>
                        <td className="px-4 py-3 text-ink-muted">{inv.invoice_date}</td>
                        <td className="px-4 py-3 text-ink-muted">{inv.due_date}</td>
                        <td className="px-4 py-3 text-right font-mono font-semibold text-ink">
                          {inv.currency_code} {Number(inv.total_amount).toFixed(2)}
                        </td>
                        <td className="px-4 py-3 text-right font-mono font-semibold text-ink">
                          {inv.currency_code} {Number(inv.outstanding_amount).toFixed(2)}
                        </td>
                        <td className="px-4 py-3">
                          <span className="inline-flex px-2 py-0.5 rounded-md text-[11px] font-medium bg-surface-muted text-ink-muted">
                            {inv.derived_payment_status || inv.status}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={busyId === inv.id}
                              onClick={() => void handleOpenPdf(path, fname, inv.id, false)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-line-strong bg-surface text-ink text-xs font-medium hover:bg-surface-muted/60 transition-colors"
                            >
                              <ExternalLink className="w-3 h-3 text-ink-muted" /> View
                            </button>
                            <button
                              type="button"
                              disabled={busyId === inv.id}
                              onClick={() => void handleOpenPdf(path, fname, inv.id, true)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-primary text-white text-xs font-medium hover:bg-primary-700 disabled:opacity-50 transition-colors"
                            >
                              <Download className="w-3 h-3" /> PDF
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Payment Receipts */}
        <section className="bg-surface rounded-xl border border-line overflow-hidden">
          <div className="px-5 py-3.5 border-b border-line flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink">Official Payment Receipts</h2>
            <span className="text-xs text-ink-muted tabular-nums">
              {receipts.length} receipt(s)
            </span>
          </div>
          {loading ? (
            <div className="p-8 text-center text-sm text-ink-muted">
              Loading payment receipts...
            </div>
          ) : receipts.length === 0 ? (
            <div className="p-8 text-center text-sm text-ink-muted">
              No verified payment receipts found for your customer account yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-[13px] tabular-nums">
                <thead className="bg-surface-muted border-b border-line text-left text-[11px] font-semibold uppercase tracking-[0.03em] text-ink-muted">
                  <tr>
                    <th className="px-4 py-2.5">Receipt #</th>
                    <th className="px-4 py-2.5">Date</th>
                    <th className="px-4 py-2.5">Method &amp; Ref</th>
                    <th className="px-4 py-2.5 text-right">Amount Paid</th>
                    <th className="px-4 py-2.5 text-right">PDF</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {receipts.map((pay) => {
                    const rcpNo = pay.receipt?.receipt_number || pay.id.slice(0, 8);
                    const fname = `${rcpNo.replace(/\//g, "_")}.pdf`;
                    const path = `/api/v1/customer-portal/receipts/${pay.id}/pdf`;
                    return (
                      <tr key={pay.id} className="hover:bg-surface-subtle transition-colors">
                        <td className="px-4 py-3 font-mono text-xs font-semibold text-status-success-ink">
                          {rcpNo}
                        </td>
                        <td className="px-4 py-3 text-ink-muted">
                          {pay.receipt?.receipt_date || pay.payment_date}
                        </td>
                        <td className="px-4 py-3 text-ink-muted">
                          {pay.payment_method_code}
                          {pay.payment_reference ? ` • ${pay.payment_reference}` : ""}
                        </td>
                        <td className="px-4 py-3 text-right font-mono font-semibold">
                          {pay.currency_code} {Number(pay.amount).toFixed(2)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={busyId === pay.id}
                              onClick={() => void handleOpenPdf(path, fname, pay.id, false)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-line text-xs font-medium hover:bg-surface-muted/80"
                            >
                              <ExternalLink className="w-3.5 h-3.5" /> View
                            </button>
                            <button
                              type="button"
                              disabled={busyId === pay.id}
                              onClick={() => void handleOpenPdf(path, fname, pay.id, true)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-status-success-ink text-white text-xs font-semibold hover:bg-status-success-ink disabled:opacity-50"
                            >
                              <Download className="w-3.5 h-3.5" /> Receipt PDF
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
