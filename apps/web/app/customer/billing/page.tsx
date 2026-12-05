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
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b border-slate-200 px-6 py-4">
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link
              href="/customer/dashboard"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
            >
              <ArrowLeft className="w-4 h-4" /> Dashboard
            </Link>
            <span className="text-slate-300">/</span>
            <h1 className="text-lg font-bold text-slate-900 flex items-center gap-2">
              <Receipt className="w-5 h-5 text-blue-700" /> GST Tax Invoices &amp; Payment Receipts
            </h1>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/customer/reports"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-blue-200 bg-blue-50 text-blue-800 text-xs font-semibold hover:bg-blue-100"
            >
              <FileText className="w-4 h-4" /> Released Reports
            </Link>
            <Link
              href="/customer/verify"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-100 text-slate-700 text-xs font-semibold hover:bg-slate-200"
            >
              <ShieldCheck className="w-4 h-4" /> Verify ULR
            </Link>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-6 space-y-6">
        {errorMsg && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            {errorMsg}
          </div>
        )}

        {/* GST Tax Invoices */}
        <section className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">GST Tax Invoices</h2>
            <span className="text-xs text-slate-500">{invoices.length} invoice(s)</span>
          </div>
          {loading ? (
            <div className="p-8 text-center text-sm text-slate-500">Loading tax invoices...</div>
          ) : invoices.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">
              No issued GST tax invoices found for your customer account yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 border-b border-slate-200 text-left text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Invoice #</th>
                    <th className="px-4 py-3">Invoice Date</th>
                    <th className="px-4 py-3">Due Date</th>
                    <th className="px-4 py-3 text-right">Total</th>
                    <th className="px-4 py-3 text-right">Outstanding</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">PDF</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {invoices.map((inv) => {
                    const num = inv.invoice_number || inv.draft_reference;
                    const fname = `${num.replace(/\//g, "_")}.pdf`;
                    const path = `/api/v1/customer-portal/invoices/${inv.id}/pdf`;
                    return (
                      <tr key={inv.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3 font-mono font-bold text-slate-900">{num}</td>
                        <td className="px-4 py-3 text-slate-600">{inv.invoice_date}</td>
                        <td className="px-4 py-3 text-slate-600">{inv.due_date}</td>
                        <td className="px-4 py-3 text-right font-mono font-semibold">
                          {inv.currency_code} {Number(inv.total_amount).toFixed(2)}
                        </td>
                        <td className="px-4 py-3 text-right font-mono font-semibold text-blue-700">
                          {inv.currency_code} {Number(inv.outstanding_amount).toFixed(2)}
                        </td>
                        <td className="px-4 py-3">
                          <span className="inline-flex px-2 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-700">
                            {inv.derived_payment_status || inv.status}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={busyId === inv.id}
                              onClick={() => void handleOpenPdf(path, fname, inv.id, false)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-200 text-xs font-medium hover:bg-slate-100"
                            >
                              <ExternalLink className="w-3.5 h-3.5" /> View
                            </button>
                            <button
                              type="button"
                              disabled={busyId === inv.id}
                              onClick={() => void handleOpenPdf(path, fname, inv.id, true)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-blue-700 text-white text-xs font-semibold hover:bg-blue-800 disabled:opacity-50"
                            >
                              <Download className="w-3.5 h-3.5" /> PDF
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
        <section className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">Official Payment Receipts</h2>
            <span className="text-xs text-slate-500">{receipts.length} receipt(s)</span>
          </div>
          {loading ? (
            <div className="p-8 text-center text-sm text-slate-500">
              Loading payment receipts...
            </div>
          ) : receipts.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">
              No verified payment receipts found for your customer account yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 border-b border-slate-200 text-left text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Receipt #</th>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Method &amp; Ref</th>
                    <th className="px-4 py-3 text-right">Amount Paid</th>
                    <th className="px-4 py-3 text-right">PDF</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {receipts.map((pay) => {
                    const rcpNo = pay.receipt?.receipt_number || pay.id.slice(0, 8);
                    const fname = `${rcpNo.replace(/\//g, "_")}.pdf`;
                    const path = `/api/v1/customer-portal/receipts/${pay.id}/pdf`;
                    return (
                      <tr key={pay.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3 font-mono font-bold text-emerald-700">{rcpNo}</td>
                        <td className="px-4 py-3 text-slate-600">
                          {pay.receipt?.receipt_date || pay.payment_date}
                        </td>
                        <td className="px-4 py-3 text-slate-700">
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
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-200 text-xs font-medium hover:bg-slate-100"
                            >
                              <ExternalLink className="w-3.5 h-3.5" /> View
                            </button>
                            <button
                              type="button"
                              disabled={busyId === pay.id}
                              onClick={() => void handleOpenPdf(path, fname, pay.id, true)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800 disabled:opacity-50"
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
