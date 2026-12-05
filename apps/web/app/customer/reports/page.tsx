"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  FileText,
  Receipt,
  Search,
  ShieldCheck,
  X,
  AlertTriangle,
} from "lucide-react";
import type {
  CustomerReportDetailResponse,
  CustomerReportListItem,
  PortalDeliveryMetadataOptionsResponse,
} from "@lims/shared-types";
import { api } from "@/services/api";

const CUSTOMER_ACCESS_TOKEN_KEY = "lims_customer_access_token";

export default function CustomerPortalReportsPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-slate-50 flex items-center justify-center text-sm text-slate-500">
          Loading customer reports...
        </div>
      }
    >
      <CustomerPortalReportsContent />
    </Suspense>
  );
}

function CustomerPortalReportsContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialReportId = searchParams.get("reportId");

  const [reports, setReports] = useState<CustomerReportListItem[]>([]);
  const [meta, setMeta] = useState<PortalDeliveryMetadataOptionsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Dynamic filters
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [testName, setTestName] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  // Active report modal / acknowledgement state
  const [selectedDetail, setSelectedDetail] = useState<CustomerReportDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [ackRemarks, setAckRemarks] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  const ensureAuth = useCallback((): string | null => {
    if (typeof window === "undefined") return null;
    const token =
      window.sessionStorage.getItem(CUSTOMER_ACCESS_TOKEN_KEY) ||
      window.localStorage.getItem(CUSTOMER_ACCESS_TOKEN_KEY);
    if (!token) {
      router.replace("/customer/login");
      return null;
    }
    api.setAccessToken(token);
    return token;
  }, [router]);

  const loadReports = useCallback(async () => {
    const token = ensureAuth();
    if (!token) return;

    setLoading(true);
    setErrorMsg(null);
    try {
      const [metaData, listData] = await Promise.all([
        api.getCustomerPortalDeliveryMetadata(),
        api.listCustomerPortalReports({
          search: search.trim() || undefined,
          status: statusFilter || undefined,
          test_name: testName.trim() || undefined,
          from_date: fromDate || undefined,
          to_date: toDate || undefined,
          page: 1,
          page_size: 50,
        }),
      ]);
      setMeta(metaData);
      setReports(listData.items);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load customer reports.");
    } finally {
      setLoading(false);
    }
  }, [ensureAuth, search, statusFilter, testName, fromDate, toDate]);

  useEffect(() => {
    void loadReports();
  }, [loadReports]);

  const openReportDetail = useCallback(
    async (reportId: string) => {
      const token = ensureAuth();
      if (!token) return;
      setDetailLoading(true);
      setErrorMsg(null);
      try {
        const detail = await api.getCustomerPortalReportDetail(reportId);
        setSelectedDetail(detail);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Failed to open certificate preview.");
      } finally {
        setDetailLoading(false);
      }
    },
    [ensureAuth]
  );

  useEffect(() => {
    if (initialReportId) {
      void openReportDetail(initialReportId);
    }
  }, [initialReportId, openReportDetail]);

  const handleDownloadPdf = async (reportId: string) => {
    const token = ensureAuth();
    if (!token) return;
    setBusyId(reportId);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const dl = await api.getCustomerPortalReportDownload(reportId);
      if (dl.download_url && dl.storage_mode === "PRESIGNED_S3") {
        window.open(dl.download_url, "_blank", "noopener,noreferrer");
      } else {
        const blob = await api.downloadCustomerPortalReportPdfBlob(dl.inline_pdf_path);
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = dl.filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.URL.revokeObjectURL(url);
      }
      setStatusMsg(`Downloaded ${dl.filename} (signed link valid for ${dl.expires_in_seconds}s).`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to download PDF report.");
    } finally {
      setBusyId(null);
    }
  };

  const handleAcknowledge = async (reportId: string) => {
    const token = ensureAuth();
    if (!token) return;
    setBusyId(reportId);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.acknowledgeCustomerPortalReport(reportId, {
        remarks: ackRemarks.trim() || undefined,
      });
      setStatusMsg(
        `Receipt confirmed for ${res.report_number} at ${new Date(
          res.acknowledged_at
        ).toLocaleString()}.`
      );
      setAckRemarks("");
      await loadReports();
      if (selectedDetail?.report_id === reportId) {
        await openReportDetail(reportId);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to acknowledge report receipt.");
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
              <FileText className="w-5 h-5 text-blue-700" /> Released Test Reports &amp;
              Certificates
            </h1>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/customer/billing"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-800 text-xs font-semibold hover:bg-emerald-100"
            >
              <Receipt className="w-4 h-4" /> Invoices &amp; Receipts
            </Link>
            <Link
              href="/customer/verify"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-blue-200 bg-blue-50 text-blue-800 text-xs font-semibold hover:bg-blue-100"
            >
              <ShieldCheck className="w-4 h-4" /> Verify Certificate by ULR
            </Link>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-6 space-y-5">
        {errorMsg && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            {errorMsg}
          </div>
        )}
        {statusMsg && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
            {statusMsg}
          </div>
        )}

        {/* Search & Dynamic Filters */}
        <section className="bg-white rounded-xl border border-slate-200 p-4 grid grid-cols-1 md:grid-cols-5 gap-3">
          <div className="relative md:col-span-2">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ULR, report number, sample code..."
              className="w-full pl-9 pr-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600"
            />
          </div>
          <input
            type="text"
            value={testName}
            onChange={(e) => setTestName(e.target.value)}
            placeholder="Filter by test name..."
            className="px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600"
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
          >
            <option value="">All Portal Statuses</option>
            {(meta?.portal_visible_statuses || []).map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
          <div className="flex items-center gap-2">
            <input
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              aria-label="From date"
              className="w-full px-2 py-2 text-xs border border-slate-200 rounded-lg"
            />
            <input
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              aria-label="To date"
              className="w-full px-2 py-2 text-xs border border-slate-200 rounded-lg"
            />
          </div>
        </section>

        {/* Reports Table */}
        <section className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-600">
                <tr>
                  <th className="px-4 py-3">Report &amp; ULR</th>
                  <th className="px-4 py-3">Sample / Tests</th>
                  <th className="px-4 py-3">Issued Date</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Receipt</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loading ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                      Loading your released reports...
                    </td>
                  </tr>
                ) : reports.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                      No released reports match your current filters.
                    </td>
                  </tr>
                ) : (
                  reports.map((rep) => (
                    <tr key={rep.report_id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-slate-900">
                          {rep.revision_number_label || rep.report_number}
                        </div>
                        <div className="text-xs font-mono text-slate-500">{rep.ulr_number}</div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="text-xs font-medium text-slate-800">
                          {rep.sample_code || "Sample Linked"}
                        </div>
                        <div className="text-xs text-slate-500 truncate max-w-xs">
                          {rep.test_names.join(", ") || "Authorized Test Results"}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {rep.released_at ? new Date(rep.released_at).toLocaleDateString() : "-"}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold ${
                            rep.status === "RELEASED"
                              ? "bg-emerald-100 text-emerald-800"
                              : "bg-red-100 text-red-800"
                          }`}
                        >
                          {rep.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {rep.is_acknowledged ? (
                          <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                            <CheckCircle2 className="w-3.5 h-3.5" /> Acknowledged
                          </span>
                        ) : (
                          <span className="text-slate-500">Pending Confirmation</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => openReportDetail(rep.report_id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-medium hover:bg-slate-100"
                          >
                            <Eye className="w-3.5 h-3.5" /> View
                          </button>
                          {rep.can_download && (
                            <button
                              type="button"
                              disabled={busyId === rep.report_id}
                              onClick={() => handleDownloadPdf(rep.report_id)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-blue-700 text-white text-xs font-semibold hover:bg-blue-800 disabled:opacity-50"
                            >
                              <Download className="w-3.5 h-3.5" /> PDF
                            </button>
                          )}
                          <Link
                            href={`/customer/verify?ulr=${encodeURIComponent(rep.ulr_number)}`}
                            className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-slate-200 text-xs text-slate-600 hover:text-blue-700"
                          >
                            <ExternalLink className="w-3.5 h-3.5" /> Verify
                          </Link>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        {/* Certificate Viewer Modal */}
        {(selectedDetail || detailLoading) && (
          <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden shadow-xl">
              <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
                <div>
                  <h2 className="font-bold text-slate-900">
                    {selectedDetail
                      ? `${selectedDetail.revision_number_label || selectedDetail.report_number} (${
                          selectedDetail.ulr_number
                        })`
                      : "Loading Certificate..."}
                  </h2>
                  {selectedDetail && (
                    <p className="text-xs text-slate-500">
                      Issued by {selectedDetail.laboratory_name}
                      {selectedDetail.nabl_accreditation_number
                        ? ` · Accreditation: ${selectedDetail.nabl_accreditation_number}`
                        : ""}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedDetail(null)}
                  className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-500"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              {detailLoading || !selectedDetail ? (
                <div className="p-8 text-center text-sm text-slate-500">
                  Loading authorized certificate snapshot...
                </div>
              ) : (
                <>
                  {selectedDetail.status === "WITHDRAWN" && (
                    <div className="bg-red-50 border-b border-red-200 px-5 py-3 text-xs text-red-800 flex items-center gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0" />
                      <span>
                        <strong>Notice:</strong> This report was formally withdrawn (
                        {selectedDetail.withdrawal_reason || "No reason specified"}).
                      </span>
                    </div>
                  )}

                  <div className="flex-1 overflow-y-auto p-5 bg-slate-100">
                    <div
                      className="bg-white rounded-lg border border-slate-200 p-6 shadow-sm"
                      dangerouslySetInnerHTML={{ __html: selectedDetail.html_content }}
                    />
                  </div>

                  <div className="px-5 py-4 border-t border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-3">
                    <div className="text-xs text-slate-600 space-y-0.5">
                      <div>
                        <strong>Signatories:</strong>{" "}
                        {selectedDetail.signatories
                          .map((s) => `${s.full_name}${s.designation ? ` (${s.designation})` : ""}`)
                          .join(", ") || "Authorized Laboratory Signatory"}
                      </div>
                      {selectedDetail.pdf_hash_sha256 && (
                        <div className="font-mono text-[11px] text-slate-500">
                          SHA-256: {selectedDetail.pdf_hash_sha256}
                        </div>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {!selectedDetail.is_acknowledged && selectedDetail.can_download && (
                        <>
                          <input
                            type="text"
                            value={ackRemarks}
                            onChange={(e) => setAckRemarks(e.target.value)}
                            placeholder="Optional receipt notes..."
                            className="px-2.5 py-1.5 text-xs border border-slate-300 rounded-lg"
                          />
                          <button
                            type="button"
                            disabled={busyId === selectedDetail.report_id}
                            onClick={() => handleAcknowledge(selectedDetail.report_id)}
                            className="px-3 py-1.5 rounded-lg bg-emerald-700 text-white text-xs font-semibold hover:bg-emerald-800"
                          >
                            Confirm Receipt
                          </button>
                        </>
                      )}
                      {selectedDetail.can_download && (
                        <button
                          type="button"
                          disabled={busyId === selectedDetail.report_id}
                          onClick={() => handleDownloadPdf(selectedDetail.report_id)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-blue-700 text-white text-xs font-semibold hover:bg-blue-800"
                        >
                          <Download className="w-3.5 h-3.5" /> Download PDF
                        </button>
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
