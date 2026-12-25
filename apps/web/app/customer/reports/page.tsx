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
        <div className="min-h-screen bg-canvas flex items-center justify-center text-sm text-ink-muted">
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
    <div className="min-h-screen bg-canvas text-ink">
      <header className="h-[52px] bg-surface border-b border-line px-6 flex items-center">
        <div className="max-w-7xl w-full mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2.5 text-xs">
            <Link
              href="/customer/dashboard"
              className="inline-flex items-center gap-1.5 font-medium text-ink-muted hover:text-ink transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Dashboard
            </Link>
            <span className="text-line-strong">/</span>
            <span className="font-semibold text-ink">Test Reports</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded text-[10px] font-mono font-semibold uppercase tracking-wider bg-surface-muted text-ink-muted">
              CLIENT PORTAL
            </span>
            <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded text-[10px] font-mono font-semibold border border-line-strong text-ink">
              ISO/IEC 17025
            </span>
            <Link
              href="/customer/billing"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-line-strong bg-surface text-ink text-xs font-medium hover:bg-surface-muted/60 transition-colors"
            >
              <Receipt className="w-3.5 h-3.5 text-ink-muted" /> Invoices &amp; Receipts
            </Link>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-6 space-y-5">
        {/* Stitch Page Header Row */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h1 className="text-[22px] font-bold tracking-tight text-ink flex items-center gap-2">
              Test Reports
            </h1>
            <p className="text-[13px] text-ink-muted mt-0.5">
              Download NABL-accredited ULR certificates and verify digital signatures for your
              consignments.
            </p>
          </div>
          <Link
            href="/customer/verify"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-line-strong bg-surface text-ink text-[13px] font-medium hover:bg-surface-muted/60 transition-colors shrink-0"
          >
            <ShieldCheck className="w-4 h-4 text-primary" /> Verify ULR Code
          </Link>
        </div>

        {/* Unified 4-Col Hairline Metric Strip (derived strictly from loaded reports) */}
        <section className="bg-surface border border-line rounded-xl overflow-hidden grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-line">
          <div className="p-4">
            <div className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-muted">
              Total Reports
            </div>
            <div className="mt-1.5 flex items-baseline justify-between gap-2">
              <span className="text-[22px] font-bold text-ink tabular-nums">{reports.length}</span>
              <span className="text-[11px] font-mono text-ink-subtle">LOADED</span>
            </div>
          </div>
          <div className="p-4">
            <div className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-muted">
              Released
            </div>
            <div className="mt-1.5 flex items-baseline justify-between gap-2">
              <span className="text-[22px] font-bold text-ink tabular-nums">
                {reports.filter((r) => r.status === "RELEASED").length}
              </span>
              <span className="px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-status-success-tint text-status-success-ink">
                RELEASED
              </span>
            </div>
          </div>
          <div className="p-4">
            <div className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-muted">
              Pending Receipt
            </div>
            <div className="mt-1.5 flex items-baseline justify-between gap-2">
              <span className="text-[22px] font-bold text-ink tabular-nums">
                {reports.filter((r) => !r.is_acknowledged && r.status === "RELEASED").length}
              </span>
              <span className="text-[11px] text-status-warning-ink font-medium">AWAITING ACK</span>
            </div>
          </div>
          <div className="p-4">
            <div className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-muted">
              Acknowledged
            </div>
            <div className="mt-1.5 flex items-baseline justify-between gap-2">
              <span className="text-[22px] font-bold text-ink tabular-nums">
                {reports.filter((r) => r.is_acknowledged).length}
              </span>
              <span className="text-[11px] font-mono text-ink-subtle">CONFIRMED</span>
            </div>
          </div>
        </section>

        {errorMsg && (
          <div className="rounded-lg border border-status-error/25 bg-status-error-tint px-4 py-3 text-sm text-status-error-ink">
            {errorMsg}
          </div>
        )}
        {statusMsg && (
          <div className="rounded-lg border border-status-success/25 bg-status-success-tint px-4 py-3 text-sm text-status-success-ink">
            {statusMsg}
          </div>
        )}

        {/* Search & Dynamic Filters */}
        <section className="bg-surface rounded-xl border border-line p-3.5 grid grid-cols-1 md:grid-cols-5 gap-3">
          <div className="relative md:col-span-2">
            <Search className="w-4 h-4 text-ink-subtle absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ULR, report number, sample code..."
              className="w-full pl-9 pr-3 py-1.5 text-[13px] border border-line-strong rounded-lg text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/10"
            />
          </div>
          <input
            type="text"
            value={testName}
            onChange={(e) => setTestName(e.target.value)}
            placeholder="Filter by test name..."
            className="px-3 py-1.5 text-[13px] border border-line-strong rounded-lg text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/10"
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-1.5 text-[13px] border border-line-strong rounded-lg bg-surface text-ink focus:outline-none focus:border-primary"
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
              className="w-full px-2 py-2 text-xs border border-line rounded-lg"
            />
            <input
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              aria-label="To date"
              className="w-full px-2 py-2 text-xs border border-line rounded-lg"
            />
          </div>
        </section>

        {/* Reports Table */}
        <section className="bg-white rounded-xl border border-line overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-canvas border-b border-line text-xs uppercase text-ink-muted">
                <tr>
                  <th className="px-4 py-3">Report &amp; ULR</th>
                  <th className="px-4 py-3">Sample / Tests</th>
                  <th className="px-4 py-3">Issued Date</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Receipt</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {loading ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-ink-muted">
                      Loading your released reports...
                    </td>
                  </tr>
                ) : reports.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-ink-muted">
                      No released reports match your current filters.
                    </td>
                  </tr>
                ) : (
                  reports.map((rep) => (
                    <tr key={rep.report_id} className="hover:bg-surface-subtle">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-ink">
                          {rep.revision_number_label || rep.report_number}
                        </div>
                        <div className="text-xs font-mono text-ink-muted">{rep.ulr_number}</div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="text-xs font-medium text-ink">
                          {rep.sample_code || "Sample Linked"}
                        </div>
                        <div className="text-xs text-ink-muted truncate max-w-xs">
                          {rep.test_names.join(", ") || "Authorized Test Results"}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-ink-muted">
                        {rep.released_at ? new Date(rep.released_at).toLocaleDateString() : "-"}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold ${
                            rep.status === "RELEASED"
                              ? "bg-status-success-tint text-status-success-ink"
                              : "bg-status-error-tint text-status-error-ink"
                          }`}
                        >
                          {rep.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {rep.is_acknowledged ? (
                          <span className="inline-flex items-center gap-1 text-status-success-ink font-medium">
                            <CheckCircle2 className="w-3.5 h-3.5" /> Acknowledged
                          </span>
                        ) : (
                          <span className="text-ink-muted">Pending Confirmation</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => openReportDetail(rep.report_id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-line text-xs font-medium hover:bg-surface-muted/80"
                          >
                            <Eye className="w-3.5 h-3.5" /> View
                          </button>
                          {rep.can_download && (
                            <button
                              type="button"
                              disabled={busyId === rep.report_id}
                              onClick={() => handleDownloadPdf(rep.report_id)}
                              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-primary text-white text-xs font-semibold hover:bg-primary-700 disabled:opacity-50"
                            >
                              <Download className="w-3.5 h-3.5" /> PDF
                            </button>
                          )}
                          <Link
                            href={`/customer/verify?ulr=${encodeURIComponent(rep.ulr_number)}`}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-line-strong text-xs font-medium text-ink-muted hover:text-primary hover:bg-status-info-tint transition-colors"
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
          <div className="fixed inset-0 z-50 bg-ink/50 flex items-center justify-center p-4">
            <div className="bg-surface rounded-xl border border-line max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden">
              <div className="px-5 py-4 border-b border-line flex items-center justify-between">
                <div>
                  <h2 className="font-bold text-ink">
                    {selectedDetail
                      ? `${selectedDetail.revision_number_label || selectedDetail.report_number} (${
                          selectedDetail.ulr_number
                        })`
                      : "Loading Certificate..."}
                  </h2>
                  {selectedDetail && (
                    <p className="text-xs text-ink-muted">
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
                  className="p-1.5 rounded-lg hover:bg-surface-muted/80 text-ink-muted"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              {detailLoading || !selectedDetail ? (
                <div className="p-8 text-center text-sm text-ink-muted">
                  Loading authorized certificate snapshot...
                </div>
              ) : (
                <>
                  {selectedDetail.status === "WITHDRAWN" && (
                    <div className="bg-status-error-tint border-b border-status-error/25 px-5 py-3 text-xs text-status-error-ink flex items-center gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0" />
                      <span>
                        <strong>Notice:</strong> This report was formally withdrawn (
                        {selectedDetail.withdrawal_reason || "No reason specified"}).
                      </span>
                    </div>
                  )}

                  <div className="flex-1 overflow-y-auto p-5 bg-surface-muted">
                    <div
                      className="bg-white rounded-lg border border-line p-6"
                      dangerouslySetInnerHTML={{ __html: selectedDetail.html_content }}
                    />
                  </div>

                  <div className="px-5 py-4 border-t border-line bg-canvas flex flex-wrap items-center justify-between gap-3">
                    <div className="text-xs text-ink-muted space-y-0.5">
                      <div>
                        <strong>Signatories:</strong>{" "}
                        {selectedDetail.signatories
                          .map((s) => `${s.full_name}${s.designation ? ` (${s.designation})` : ""}`)
                          .join(", ") || "Authorized Laboratory Signatory"}
                      </div>
                      {selectedDetail.pdf_hash_sha256 && (
                        <div className="font-mono text-[11px] text-ink-muted">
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
                            className="px-2.5 py-1.5 text-xs border border-line-strong rounded-lg"
                          />
                          <button
                            type="button"
                            disabled={busyId === selectedDetail.report_id}
                            onClick={() => handleAcknowledge(selectedDetail.report_id)}
                            className="px-3 py-1.5 rounded-lg bg-status-success text-white text-xs font-semibold hover:opacity-90 transition-opacity"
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
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary text-white text-xs font-semibold hover:bg-primary-700"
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
