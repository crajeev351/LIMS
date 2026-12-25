"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Archive,
  Download,
  FileDiff,
  GitBranch,
  History,
  Lock,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabNavItemsForRole, getLabRoleDisplayName } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import type { ReportRegisterEntry, ReportVersionCompareResponse } from "@lims/shared-types";

export default function LabReportRegisterArchivePage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center text-xs text-ink-muted">
          Loading Report Register &amp; Archive...
        </div>
      }
    >
      <LabReportRegisterArchiveContent />
    </Suspense>
  );
}

function LabReportRegisterArchiveContent() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const searchParams = useSearchParams();
  const initialReportId = searchParams.get("reportId") || "";

  const [searchText, setSearchText] = useState("");
  const [archiveFilter, setArchiveFilter] = useState("");
  const [includeArchived, setIncludeArchived] = useState(true);
  const [selectedReportId, setSelectedReportId] = useState(initialReportId);
  const [revisionReason, setRevisionReason] = useState("");
  const [retentionPolicyCode, setRetentionPolicyCode] = useState("");
  const [archiveStatusChoice, setArchiveStatusChoice] = useState("");
  const [archiveReason, setArchiveReason] = useState("");
  const [compareA, setCompareA] = useState("");
  const [compareB, setCompareB] = useState("");
  const [comparison, setComparison] = useState<ReportVersionCompareResponse | null>(null);
  const [deliveryEmail, setDeliveryEmail] = useState("");
  const [isBusy, setIsBusy] = useState(false);

  const { data: meta } = useQuery({
    queryKey: ["lab", "reports", "archival-metadata"],
    queryFn: () => api.getArchivalMetadataOptions(),
  });

  const {
    data: registerResp,
    isLoading: isRegLoading,
    refetch: refetchRegister,
  } = useQuery({
    queryKey: ["lab", "reports", "register", searchText, archiveFilter, includeArchived],
    queryFn: () =>
      api.searchReportRegister({
        search: searchText.trim() || undefined,
        archive_status: archiveFilter || undefined,
        include_archived: includeArchived,
        page: 1,
        page_size: 50,
      }),
  });

  const entries = useMemo(() => registerResp?.items || [], [registerResp]);
  const selectedEntry = useMemo<ReportRegisterEntry | null>(() => {
    if (!entries.length) return null;
    if (selectedReportId) {
      const found = entries.find((e) => e.report_id === selectedReportId);
      if (found) return found;
    }
    return entries[0] ?? null;
  }, [entries, selectedReportId]);

  const { data: versionHistory, refetch: refetchVersions } = useQuery({
    queryKey: ["lab", "reports", "versions-history", selectedEntry?.report_id],
    queryFn: () => api.getReportVersionHistory(selectedEntry!.report_id),
    enabled: Boolean(selectedEntry?.report_id),
  });

  const { data: deliveryHistory, refetch: refetchDeliveryHistory } = useQuery({
    queryKey: ["lab", "reports", "delivery-history", selectedEntry?.report_id],
    queryFn: () => api.getReportDeliveryHistory(selectedEntry!.report_id),
    enabled: Boolean(selectedEntry?.report_id),
  });

  const { data: auditTrail, refetch: refetchAuditTrail } = useQuery({
    queryKey: ["lab", "reports", "audit-trail", selectedEntry?.report_id],
    queryFn: () => api.getReportAuditTrail(selectedEntry!.report_id),
    enabled: Boolean(selectedEntry?.report_id),
  });

  useEffect(() => {
    if (!meta) return;
    if (!retentionPolicyCode && meta.default_retention_policy_code) {
      setRetentionPolicyCode(meta.default_retention_policy_code);
    }
    if (!archiveStatusChoice && meta.archive_statuses[1]) {
      setArchiveStatusChoice(meta.archive_statuses[1].code);
    }
  }, [meta, retentionPolicyCode, archiveStatusChoice]);

  useEffect(() => {
    setComparison(null);
    const vers = versionHistory?.versions || [];
    if (vers.length >= 2 && vers[0] && vers[1]) {
      setCompareB(vers[0].version_id);
      setCompareA(vers[1].version_id);
    } else if (vers[0]) {
      setCompareB(vers[0].version_id);
      setCompareA(vers[0].version_id);
    }
  }, [versionHistory]);

  const refreshAll = async () => {
    await Promise.all([refetchRegister(), selectedEntry ? refetchVersions() : Promise.resolve()]);
  };

  const handleCreateRevision = async () => {
    if (!selectedEntry) return;
    if (revisionReason.trim().length < 5) {
      toastError("Provide a controlled revision justification (at least 5 characters)");
      return;
    }
    setIsBusy(true);
    try {
      await api.createControlledReportRevision(selectedEntry.report_id, revisionReason.trim());
      setRevisionReason("");
      await refreshAll();
      toastSuccess("Controlled revision generated (requires fresh signature)");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to create controlled revision");
    } finally {
      setIsBusy(false);
    }
  };

  const handleUpdateRetention = async () => {
    if (!selectedEntry) return;
    setIsBusy(true);
    try {
      await api.updateReportRetention(selectedEntry.report_id, {
        retention_policy_code: retentionPolicyCode || undefined,
        archive_status: archiveStatusChoice || undefined,
        change_reason: archiveReason.trim() || undefined,
      });
      setArchiveReason("");
      await refreshAll();
      toastSuccess("Updated archival & retention status");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to update retention/archival");
    } finally {
      setIsBusy(false);
    }
  };

  const handleCompare = async () => {
    if (!selectedEntry || !compareA || !compareB) return;
    try {
      const res = await api.compareReportVersions(selectedEntry.report_id, compareA, compareB);
      setComparison(res);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Comparison failed");
    }
  };

  const handleDispatchDelivery = async () => {
    if (!selectedEntry) return;
    setIsBusy(true);
    try {
      await api.sendReportToCustomer(selectedEntry.report_id, {
        channels: ["EMAIL", "CUSTOMER_PORTAL"],
        recipient_email: deliveryEmail.trim() || undefined,
        remarks: "Dispatched from Lab Report Register",
      });
      await refetchDeliveryHistory();
      toastSuccess("Dispatched report to Customer Portal & Email");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to dispatch report");
    } finally {
      setIsBusy(false);
    }
  };

  const handleExportAudit = async (format: "json" | "csv") => {
    if (!selectedEntry) return;
    setIsBusy(true);
    try {
      const { blob, filename, bundleSha256 } = await api.downloadReportAuditExport(
        selectedEntry.report_id,
        format
      );
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      await refetchAuditTrail();
      toastSuccess(
        `Exported ${format.toUpperCase()} compliance audit dossier${
          bundleSha256 ? ` (SHA-256 ${bundleSha256.slice(0, 12)}...)` : ""
        }`
      );
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to export compliance dossier");
    } finally {
      setIsBusy(false);
    }
  };

  useEffect(() => {
    if (initialReportId) {
      setSelectedReportId(initialReportId);
    }
  }, [initialReportId]);

  const navItems = getLabNavItemsForRole(user?.role, user?.roleName);
  const roleLabel = getLabRoleDisplayName(user?.role, user?.roleName);

  const handleDownloadPdf = async (versionId: string) => {
    setIsBusy(true);
    try {
      const pdfInfo = await api.getReportVersionPdfDownload(versionId);
      window.open(pdfInfo.download_url, "_blank", "noopener,noreferrer");
      toastSuccess(`Opened PDF download (${pdfInfo.filename})`);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to fetch PDF link");
    } finally {
      setIsBusy(false);
    }
  };

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Workspace"}
        navItems={navItems}
        userFullName={user?.fullName || "Report Manager"}
        userEmail={user?.email || ""}
        userRole={roleLabel}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="text-[22px] font-bold text-ink tracking-[-0.02em]">
                Report Register &amp; Release
              </h1>
              <p className="text-[13px] text-ink-muted mt-0.5">
                Audit released ULR certificates, issue controlled revisions, and track Customer
                Portal &amp; Email delivery.
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <span className="inline-flex items-center px-2.5 py-1 rounded-md text-[11px] font-semibold bg-status-success-tint text-status-success-ink border border-status-success/20 tabular-nums">
                {entries.length} REPORTS
              </span>
              <button
                type="button"
                onClick={refreshAll}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-ink bg-white border border-line-strong rounded-lg hover:bg-surface-muted/60 transition-colors"
              >
                <RefreshCw className="w-3.5 h-3.5 text-ink-muted" />
                Refresh
              </button>
            </div>
          </div>

          {/* Search & Filter Bar */}
          <div className="bg-white border border-line rounded-xl p-3 flex flex-wrap items-center gap-3">
            <div className="flex-1 min-w-[220px] relative">
              <Search className="w-3.5 h-3.5 text-ink-subtle absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search by Report ID, ULR number, or customer name..."
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                className="w-full pl-8 pr-3 py-1.5 rounded-lg border border-line-strong text-[13px] text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/10"
              />
            </div>
            <select
              value={archiveFilter}
              onChange={(e) => setArchiveFilter(e.target.value)}
              className="rounded-lg border border-line-strong px-2.5 py-1.5 text-xs text-ink bg-white focus:outline-none focus:border-primary"
            >
              <option value="">All Archive States</option>
              {(meta?.archive_statuses || []).map((st) => (
                <option key={st.code} value={st.code}>
                  {st.label}
                </option>
              ))}
            </select>
            <label className="inline-flex items-center gap-1.5 text-xs text-ink-muted cursor-pointer">
              <input
                type="checkbox"
                checked={includeArchived}
                onChange={(e) => setIncludeArchived(e.target.checked)}
                className="rounded border-line-strong text-primary"
              />
              Include Archived / Hold
            </label>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Register Inventory */}
            <div className="lg:col-span-5 bg-white border border-line rounded-xl overflow-hidden h-fit">
              <div className="px-4 py-3 border-b border-line flex items-center justify-between">
                <h2 className="text-sm font-semibold text-ink">
                  Released Reports ({entries.length})
                </h2>
              </div>
              {isRegLoading ? (
                <p className="text-xs text-ink-subtle py-8 text-center">Searching register...</p>
              ) : entries.length === 0 ? (
                <p className="text-xs text-ink-subtle py-8 text-center">
                  No reports matched your filter.
                </p>
              ) : (
                <div className="divide-y divide-line max-h-[680px] overflow-y-auto">
                  {entries.map((item) => {
                    const isSelected = selectedEntry?.report_id === item.report_id;
                    return (
                      <button
                        key={item.report_id}
                        type="button"
                        onClick={() => setSelectedReportId(item.report_id)}
                        className={`w-full text-left px-4 py-3.5 transition-colors duration-100 ${
                          isSelected
                            ? "bg-status-info-tint border-l-2 border-l-[#003EED]"
                            : "hover:bg-canvas"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p
                              className={`font-mono text-xs font-semibold truncate ${
                                isSelected ? "text-primary" : "text-ink"
                              }`}
                            >
                              {item.current_revision_label || item.report_number}
                            </p>
                            <p className="text-[13px] font-semibold text-ink truncate mt-0.5">
                              {item.customer_name || "Customer"}
                            </p>
                            <p className="font-mono text-[11px] text-ink-muted truncate mt-0.5">
                              {item.ulr_number}
                            </p>
                          </div>
                          <div className="flex flex-col items-end gap-1 shrink-0">
                            <span
                              className={`px-2 py-0.5 text-[10px] font-semibold rounded-md border ${
                                item.status === "RELEASED"
                                  ? "bg-status-success-tint text-status-success-ink border-status-success/20"
                                  : "bg-surface-muted text-ink-muted border-line"
                              }`}
                            >
                              {item.status}
                            </span>
                            <span className="px-2 py-0.5 text-[10px] font-medium rounded-md bg-surface-muted text-ink-muted">
                              v{item.current_version_number ?? 1} · {item.archive_status}
                            </span>
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Revision Lineage & Archival Controls */}
            <div className="lg:col-span-7 space-y-6">
              {!selectedEntry ? (
                <div className="bg-white border border-line rounded-xl p-12 text-center text-sm text-ink-muted">
                  Select a report to view its revision history, compare versions, or manage archival
                  retention.
                </div>
              ) : (
                <>
                  {/* Controlled Revision & Archival Controls */}
                  <div className="bg-white border border-line rounded-xl p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                      <div>
                        <h2 className="text-base font-bold text-ink">{selectedEntry.ulr_number}</h2>
                        <p className="text-xs text-ink-muted">
                          Policy: {selectedEntry.retention_policy_code} · Sample Expiry:{" "}
                          {selectedEntry.sample_retention_expiry_date || "N/A"} · Retain Until:{" "}
                          {selectedEntry.retention_until_date || "Calculated on archive"}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        {selectedEntry.current_version_id && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              void handleDownloadPdf(selectedEntry.current_version_id!)
                            }
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-primary text-white text-xs font-semibold hover:bg-primary-700 disabled:opacity-50"
                          >
                            <Download className="w-3.5 h-3.5" /> Download PDF
                          </button>
                        )}
                        {selectedEntry.archive_status === "LEGAL_HOLD" && (
                          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-status-error-tint text-status-error-ink border border-status-error/25">
                            <Lock className="w-3 h-3" /> LEGAL HOLD
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Create Controlled Revision (Flat Stitch card) */}
                    <div className="border border-line bg-canvas rounded-xl p-4 space-y-2.5">
                      <div className="flex items-center justify-between">
                        <h3 className="text-xs font-semibold text-ink flex items-center gap-1.5">
                          <GitBranch className="w-3.5 h-3.5 text-ink-muted" />
                          Controlled Revision ({meta?.revision_suffix_pattern || "-R{n}"})
                        </h3>
                        <span className="font-mono text-[11px] text-ink-subtle">
                          ISO/IEC 17025 §7.8.8
                        </span>
                      </div>
                      <div className="flex flex-col sm:flex-row gap-2">
                        <input
                          type="text"
                          placeholder="Mandatory reason for controlled revision..."
                          value={revisionReason}
                          onChange={(e) => setRevisionReason(e.target.value)}
                          className="flex-1 rounded-lg border border-line-strong bg-white px-3 py-1.5 text-xs text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary"
                        />
                        <button
                          type="button"
                          onClick={handleCreateRevision}
                          disabled={isBusy}
                          className="px-3.5 py-1.5 text-xs font-medium bg-white text-ink border border-line-strong rounded-lg hover:border-primary hover:text-primary disabled:opacity-50 transition-colors"
                        >
                          Issue Revision
                        </button>
                      </div>
                    </div>

                    {/* Customer Delivery & Notification Audit (L8.11) */}
                    {selectedEntry.status === "RELEASED" && (
                      <div className="border border-line bg-white rounded-xl p-4 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h3 className="text-xs font-semibold text-ink flex items-center gap-1.5">
                            <Send className="w-3.5 h-3.5 text-ink-muted" />
                            Delivery &amp; Dispatch Status ({deliveryHistory?.total || 0})
                          </h3>
                          <span className="text-[11px] text-ink-muted">
                            Auto-published on release
                          </span>
                        </div>
                        <div className="flex flex-col sm:flex-row gap-2">
                          <input
                            type="email"
                            placeholder="Optional override recipient email..."
                            value={deliveryEmail}
                            onChange={(e) => setDeliveryEmail(e.target.value)}
                            className="flex-1 rounded-lg border border-line-strong px-3 py-1.5 text-xs text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary"
                          />
                          <button
                            type="button"
                            onClick={handleDispatchDelivery}
                            disabled={isBusy}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-white text-primary border border-primary/30 rounded-lg hover:bg-status-info-tint disabled:opacity-50 transition-colors"
                          >
                            <Send className="w-3 h-3" /> Send / Resend Notification
                          </button>
                        </div>
                        {(deliveryHistory?.items.length || 0) > 0 && (
                          <div className="space-y-1.5 max-h-36 overflow-y-auto pt-1">
                            {deliveryHistory!.items.map((dl) => (
                              <div
                                key={dl.id}
                                className="flex items-center justify-between text-[11px] px-2.5 py-1.5 rounded bg-canvas border border-line"
                              >
                                <span className="font-medium text-ink">
                                  {dl.delivery_channel}
                                  {dl.recipient_address ? ` -> ${dl.recipient_address}` : ""}
                                </span>
                                <span
                                  className={`px-1.5 py-0.5 rounded font-semibold ${
                                    dl.delivery_status === "ACKNOWLEDGED" ||
                                    dl.delivery_status === "SENT"
                                      ? "bg-status-success-tint text-status-success-ink"
                                      : "bg-status-warning-tint text-status-warning-ink"
                                  }`}
                                >
                                  {dl.delivery_status}
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Retention & Archival Management */}
                    <div className="border border-line rounded-xl p-4 space-y-3">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted flex items-center gap-1.5">
                        <Archive className="w-3.5 h-3.5 text-primary" />
                        Retention Schedule &amp; Archival Status
                      </h3>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        <select
                          value={retentionPolicyCode}
                          onChange={(e) => setRetentionPolicyCode(e.target.value)}
                          className="rounded-lg border border-line px-2.5 py-1.5 text-xs"
                        >
                          {(meta?.retention_policies || []).map((pol) => (
                            <option key={pol.code} value={pol.code}>
                              {pol.label}
                            </option>
                          ))}
                        </select>
                        <select
                          value={archiveStatusChoice}
                          onChange={(e) => setArchiveStatusChoice(e.target.value)}
                          className="rounded-lg border border-line px-2.5 py-1.5 text-xs"
                        >
                          {(meta?.archive_statuses || []).map((st) => (
                            <option key={st.code} value={st.code}>
                              {st.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="flex flex-col sm:flex-row gap-2">
                        <input
                          type="text"
                          placeholder="Archival / legal hold justification..."
                          value={archiveReason}
                          onChange={(e) => setArchiveReason(e.target.value)}
                          className="flex-1 rounded-lg border border-line px-3 py-1.5 text-xs"
                        />
                        <button
                          type="button"
                          onClick={handleUpdateRetention}
                          disabled={isBusy}
                          className="px-4 py-1.5 text-xs font-semibold bg-primary text-white rounded-lg hover:bg-primary-700 disabled:opacity-50"
                        >
                          Apply Archival Policy
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Version Lineage & Side-by-Side Comparison */}
                  <div className="bg-white border border-line rounded-xl p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-sm font-bold text-ink flex items-center gap-1.5">
                        <History className="w-4 h-4 text-primary" />
                        Immutable Revision Lineage ({versionHistory?.versions.length || 0})
                      </h3>
                      {(versionHistory?.versions.length || 0) >= 2 && (
                        <div className="flex items-center gap-2">
                          <select
                            value={compareA}
                            onChange={(e) => setCompareA(e.target.value)}
                            className="rounded border border-line px-2 py-1 text-xs"
                          >
                            {(versionHistory?.versions || []).map((v) => (
                              <option key={v.version_id} value={v.version_id}>
                                v{v.version_number} ({v.status})
                              </option>
                            ))}
                          </select>
                          <span className="text-xs text-ink-subtle">vs</span>
                          <select
                            value={compareB}
                            onChange={(e) => setCompareB(e.target.value)}
                            className="rounded border border-line px-2 py-1 text-xs"
                          >
                            {(versionHistory?.versions || []).map((v) => (
                              <option key={v.version_id} value={v.version_id}>
                                v{v.version_number} ({v.status})
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            onClick={handleCompare}
                            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium bg-ink text-white rounded hover:bg-ink"
                          >
                            <FileDiff className="w-3 h-3" /> Compare
                          </button>
                        </div>
                      )}
                    </div>

                    <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                      {(versionHistory?.versions || []).map((v) => (
                        <div
                          key={v.version_id}
                          className="p-3 rounded-lg border border-line bg-canvas text-xs flex flex-col gap-1"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-ink">
                              v{v.version_number} —{" "}
                              {v.revision_number_label || selectedEntry.report_number}
                            </span>
                            <div className="flex items-center gap-1.5">
                              {v.is_superseded && (
                                <span className="px-1.5 py-0.5 rounded bg-status-warning-tint text-status-warning-ink text-[10px] font-semibold">
                                  SUPERSEDED
                                </span>
                              )}
                              <span className="px-1.5 py-0.5 rounded bg-surface-muted text-ink text-[10px] font-semibold">
                                {v.status}
                              </span>
                            </div>
                          </div>
                          {v.amendment_reason && (
                            <p className="text-ink-muted">Reason: {v.amendment_reason}</p>
                          )}
                          {v.pdf_hash_sha256 && (
                            <p className="font-mono text-[10px] text-ink-subtle truncate">
                              PDF SHA-256: {v.pdf_hash_sha256}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>

                    {comparison && (
                      <div className="border-t border-line pt-3 space-y-2 text-xs">
                        <p className="font-semibold text-ink">
                          Comparison Diff (HTML Changed: {comparison.html_changed ? "Yes" : "No"} ·
                          Snapshot Changed: {comparison.snapshot_changed ? "Yes" : "No"})
                        </p>
                        <div className="overflow-x-auto">
                          <table className="w-full text-left border border-line">
                            <thead className="bg-canvas text-[11px] text-ink-muted">
                              <tr>
                                <th className="p-2 border-b">Field</th>
                                <th className="p-2 border-b">
                                  v{comparison.version_a.version_number}
                                </th>
                                <th className="p-2 border-b">
                                  v{comparison.version_b.version_number}
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              {[...comparison.metadata_diffs, ...comparison.test_result_diffs].map(
                                (d) => (
                                  <tr
                                    key={d.field}
                                    className={
                                      d.changed ? "bg-status-warning-tint/50 font-medium" : ""
                                    }
                                  >
                                    <td className="p-2 border-b">{d.field}</td>
                                    <td className="p-2 border-b font-mono text-[11px]">
                                      {String(d.version_a_value ?? "-")}
                                    </td>
                                    <td className="p-2 border-b font-mono text-[11px]">
                                      {String(d.version_b_value ?? "-")}
                                    </td>
                                  </tr>
                                )
                              )}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* ISO/IEC 17025 Audit Trail & Tamper-Evident Export (L8.13) */}
                  <div className="bg-white border border-line rounded-xl p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="text-sm font-bold text-ink flex items-center gap-1.5">
                          <ShieldCheck className="w-4 h-4 text-status-success-ink" />
                          ISO/IEC 17025 Compliance Audit Trail ({auditTrail?.total_events || 0}{" "}
                          events)
                        </h3>
                        {auditTrail && (
                          <p className="text-[11px] font-mono text-ink-muted mt-0.5 truncate max-w-xl">
                            {auditTrail.hash_chain_algorithm} Bundle Seal:{" "}
                            {auditTrail.bundle_sha256}
                          </p>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleExportAudit("json")}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-primary text-white text-xs font-semibold hover:bg-primary-700 disabled:opacity-50"
                        >
                          <Download className="w-3.5 h-3.5" /> Export JSON
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleExportAudit("csv")}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-line bg-white text-ink text-xs font-semibold hover:bg-surface-subtle disabled:opacity-50"
                        >
                          <Download className="w-3.5 h-3.5" /> Export CSV
                        </button>
                      </div>
                    </div>

                    {(auditTrail?.timeline.length || 0) > 0 && (
                      <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                        {auditTrail!.timeline.map((ev) => (
                          <div
                            key={`${ev.sequence}-${ev.event_hash}`}
                            className="p-2.5 rounded-lg border border-line bg-canvas text-xs space-y-1"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-ink">
                                #{ev.sequence} [{ev.category}] {ev.summary}
                              </span>
                              <span className="text-[11px] text-ink-muted shrink-0">
                                {new Date(ev.timestamp).toLocaleString()}
                              </span>
                            </div>
                            <div className="flex items-center justify-between text-[10px] text-ink-muted font-mono">
                              <span>
                                Actor: {ev.actor_name || "System"} · Source: {ev.source_table}
                              </span>
                              <span>Hash: {ev.event_hash.slice(0, 14)}...</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
