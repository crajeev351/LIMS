"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  ArrowRight,
  Ban,
  CheckCircle2,
  ClipboardCheck,
  FileCheck2,
  History,
  Lock,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Undo2,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import {
  getLabNavItemsForRole,
  getLabRoleCategory,
  getLabRoleDisplayName,
} from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import type { ReleaseQueueItem } from "@lims/shared-types";

export default function LabReportReleaseQueuePage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center text-xs text-slate-500">
          Loading Report Approval &amp; Release Queue...
        </div>
      }
    >
      <LabReportReleaseQueueContent />
    </Suspense>
  );
}

function LabReportReleaseQueueContent() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const searchParams = useSearchParams();
  const initialReportId = searchParams.get("reportId") || "";

  const [statusFilter, setStatusFilter] = useState<string>("");
  const [selectedReportId, setSelectedReportId] = useState<string>(initialReportId);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Release checklist & action inputs
  const [checklist, setChecklist] = useState<Record<string, boolean>>({});
  const [releaseRemarks, setReleaseRemarks] = useState<string>("");
  const [rejectionCode, setRejectionCode] = useState<string>("");
  const [rejectionText, setRejectionText] = useState<string>("");
  const [withdrawalReason, setWithdrawalReason] = useState<string>("");

  const {
    data: metadata,
    isLoading: isMetaLoading,
    refetch: refetchMeta,
  } = useQuery({
    queryKey: ["lab", "reports", "release-metadata"],
    queryFn: () => api.getReleaseWorkflowMetadata(),
  });

  const {
    data: queueResp,
    isLoading: isQueueLoading,
    refetch: refetchQueue,
  } = useQuery({
    queryKey: ["lab", "reports", "release-queue", statusFilter],
    queryFn: () =>
      api.listReportReleaseQueue({
        status: statusFilter || undefined,
      }),
  });

  const { data: readyJobsResp, refetch: refetchReadyJobs } = useQuery({
    queryKey: ["lab", "reports", "ready-job-cards-pending"],
    queryFn: () => api.listReadyJobCardsForReport({ pending_only: true }),
  });

  const { data: templatesResp } = useQuery({
    queryKey: ["lab", "report-templates", "for-release-gen"],
    queryFn: () => api.listLabReportTemplates({ page_size: 50 }),
  });

  const readyJobsPending = useMemo(() => readyJobsResp?.items || [], [readyJobsResp]);
  const defaultTemplateId = useMemo(
    () =>
      templatesResp?.items?.find((t) => t.status === "ACTIVE" || t.is_active)?.id ||
      templatesResp?.items?.[0]?.id ||
      "",
    [templatesResp]
  );

  const queueItems = useMemo(() => queueResp?.items || [], [queueResp]);
  useEffect(() => {
    if (initialReportId) {
      setSelectedReportId(initialReportId);
    }
  }, [initialReportId]);
  const selectedItem = useMemo<ReleaseQueueItem | null>(() => {
    if (!queueItems.length) return null;
    if (selectedReportId) {
      const found = queueItems.find((i) => i.report_id === selectedReportId);
      if (found) return found;
    }
    return queueItems[0] ?? null;
  }, [queueItems, selectedReportId]);

  const { data: historyResp, refetch: refetchHistory } = useQuery({
    queryKey: ["lab", "reports", "workflow-history", selectedItem?.report_id],
    queryFn: () => api.getReportWorkflowHistory(selectedItem!.report_id),
    enabled: Boolean(selectedItem?.report_id),
  });

  useEffect(() => {
    if (!metadata) return;
    if (!rejectionCode && metadata.rejection_reasons[0]) {
      setRejectionCode(metadata.rejection_reasons[0].code);
    }
    const nextChecklist: Record<string, boolean> = {};
    for (const item of metadata.release_checklist_items) {
      nextChecklist[item.code] = checklist[item.code] ?? false;
    }
    setChecklist((prev) => (Object.keys(prev).length ? prev : nextChecklist));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [metadata]);

  const refreshAll = async () => {
    await Promise.all([
      refetchQueue(),
      refetchMeta(),
      refetchReadyJobs(),
      selectedItem ? refetchHistory() : Promise.resolve(),
    ]);
  };

  const toggleSegregationFlag = async (
    field: "require_releaser_distinct_from_generator" | "require_releaser_distinct_from_signatory"
  ) => {
    if (!metadata) return;
    const nextValue = !metadata.segregation_policy[field];
    setIsSubmitting(true);
    try {
      await api.updateReleaseWorkflowPolicy({
        [field]: nextValue,
        change_reason: `Toggled ${field} to ${nextValue} from Release Queue`,
      });
      await refetchMeta();
      toastSuccess("Release segregation policy updated");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to update release policy");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleQuickGenerate = async (jobCardId: string) => {
    if (!defaultTemplateId) {
      toastError("No active Report Template configured. Create one in Report Templates first.");
      return;
    }
    setIsSubmitting(true);
    try {
      const gen = await api.generateTestReport({
        job_card_id: jobCardId,
        template_id: defaultTemplateId,
      });
      await refreshAll();
      setSelectedReportId(gen.report_id);
      toastSuccess(`Generated ${gen.report_number} (${gen.ulr_number})`);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to generate report");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmitForSignatory = async () => {
    if (!selectedItem) return;
    setIsSubmitting(true);
    try {
      await api.submitReportForSignatory(selectedItem.report_id, {
        remarks: "Submitted via Approval & Release Queue",
      });
      await refreshAll();
      toastSuccess("Submitted report for Authorized Signatory review");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to submit for signatory");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmitForRelease = async () => {
    if (!selectedItem) return;
    setIsSubmitting(true);
    try {
      await api.submitReportForRelease(selectedItem.report_id, {
        remarks: "Submitted for final release approval",
      });
      await refreshAll();
      toastSuccess("Submitted signed report to Final Release Queue");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to queue for final release");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleApproveRelease = async () => {
    if (!selectedItem) return;
    setIsSubmitting(true);
    try {
      await api.approveAndReleaseReport(selectedItem.report_id, {
        release_remarks: releaseRemarks.trim() || null,
        checklist_confirmations: checklist,
      });
      setReleaseRemarks("");
      await refreshAll();
      toastSuccess("Official test report approved and released (locked)");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Final release failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRejectReport = async () => {
    if (!selectedItem) return;
    setIsSubmitting(true);
    try {
      await api.rejectReport(selectedItem.report_id, {
        reason_code: rejectionCode || null,
        reason_text: rejectionText.trim() || null,
      });
      setRejectionText("");
      await refreshAll();
      toastSuccess("Report rejected with audit justification");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Rejection failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleWithdrawReport = async () => {
    if (!selectedItem) return;
    if (withdrawalReason.trim().length < 5) {
      toastError("Provide a formal withdrawal reason (at least 5 characters)");
      return;
    }
    setIsSubmitting(true);
    try {
      await api.withdrawReport(selectedItem.report_id, withdrawalReason.trim());
      setWithdrawalReason("");
      await refreshAll();
      toastSuccess("Released report formally withdrawn with immutable audit record");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Withdrawal failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  const stateBadgeStyle = (stateCode: string) => {
    const color = metadata?.workflow_states.find((s) => s.state_code === stateCode)?.color_code;
    switch (color) {
      case "emerald":
        return "bg-emerald-50 text-emerald-700 border-emerald-200";
      case "amber":
        return "bg-amber-50 text-amber-700 border-amber-200";
      case "blue":
        return "bg-blue-50 text-blue-700 border-blue-200";
      case "purple":
        return "bg-purple-50 text-purple-700 border-purple-200";
      case "rose":
        return "bg-rose-50 text-rose-700 border-rose-200";
      case "orange":
        return "bg-orange-50 text-orange-700 border-orange-200";
      default:
        return "bg-slate-100 text-slate-700 border-slate-200";
    }
  };

  const navItems = getLabNavItemsForRole(user?.role, user?.roleName);
  const roleLabel = getLabRoleDisplayName(user?.role, user?.roleName);
  const isLabAdmin = getLabRoleCategory(user?.role, user?.roleName) === "ADMIN";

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
              <h1 className="text-2xl font-bold text-slate-900 tracking-tight flex items-center gap-2">
                <ClipboardCheck className="w-6 h-6 text-[#003EED]" />
                Report Approval &amp; Release Queue
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Simple step-by-step release flow: Generate PDF, get Authorized Signatory signature,
                confirm checklist, and release to Customer Portal.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Link
                href={
                  selectedItem
                    ? `/lab/reports/preview?reportId=${selectedItem.report_id}`
                    : "/lab/reports/preview"
                }
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-[#003EED] bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100"
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                Open Preview &amp; Sign
              </Link>
              <button
                type="button"
                onClick={refreshAll}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-lg hover:bg-slate-50"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh
              </button>
            </div>
          </div>

          {/* Pending Report Generation Banner */}
          {readyJobsPending.length > 0 && (
            <div className="bg-blue-50/70 border border-blue-200 rounded-xl p-4 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-xs font-bold uppercase tracking-wider text-blue-900 flex items-center gap-1.5">
                  <FileCheck2 className="w-4 h-4 text-[#003EED]" />
                  Verified Job Cards Ready to Generate Official Report ({readyJobsPending.length})
                </h2>
                <span className="text-[11px] text-blue-700">1-Click PDF Generation</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
                {readyJobsPending.slice(0, 6).map((jc) => (
                  <div
                    key={jc.job_card_id}
                    className="bg-white border border-blue-200/80 rounded-lg p-3 flex items-center justify-between gap-2 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="font-mono font-bold text-slate-900 truncate">
                        {jc.job_card_number}
                      </p>
                      <p className="text-[11px] text-slate-500 truncate">
                        {jc.customer_name || jc.test_names.join(", ") || "Verified tests ready"}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={isSubmitting}
                      onClick={() => void handleQuickGenerate(jc.job_card_id)}
                      className="px-2.5 py-1.5 rounded-lg bg-emerald-600 text-white text-[11px] font-semibold hover:bg-emerald-700 disabled:opacity-50 shrink-0"
                    >
                      Generate
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Dynamic Workflow State Filter Pills */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setStatusFilter("")}
              className={`px-3 py-1.5 rounded-full text-xs font-medium border transition ${
                statusFilter === ""
                  ? "bg-[#003EED] text-white border-[#003EED]"
                  : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
              }`}
            >
              All ({Object.values(queueResp?.status_counts || {}).reduce((a, b) => a + b, 0)})
            </button>
            {(metadata?.workflow_states || []).map((st) => {
              const count = queueResp?.status_counts[st.state_code] || 0;
              return (
                <button
                  key={st.state_code}
                  type="button"
                  onClick={() => setStatusFilter(st.state_code)}
                  className={`px-3 py-1.5 rounded-full text-xs font-medium border transition ${
                    statusFilter === st.state_code
                      ? "bg-[#003EED] text-white border-[#003EED]"
                      : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {st.display_name} ({count})
                </button>
              );
            })}
          </div>

          {/* Queue & Control Workbench */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Queue List */}
            <div className="lg:col-span-5 bg-white border border-slate-200 rounded-xl p-4 space-y-3 h-fit">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Reports Queue ({queueItems.length})
              </h2>
              {isMetaLoading || isQueueLoading ? (
                <p className="text-xs text-slate-400 py-8 text-center">Loading queue...</p>
              ) : queueItems.length === 0 ? (
                <p className="text-xs text-slate-400 py-8 text-center">
                  No reports match this workflow stage.
                </p>
              ) : (
                <div className="space-y-2 max-h-[680px] overflow-y-auto pr-1">
                  {queueItems.map((item) => {
                    const isSelected = selectedItem?.report_id === item.report_id;
                    return (
                      <button
                        key={item.report_id}
                        type="button"
                        onClick={() => setSelectedReportId(item.report_id)}
                        className={`w-full text-left p-3 rounded-xl border transition ${
                          isSelected
                            ? "border-[#003EED] bg-blue-50/40 ring-1 ring-[#003EED]/20"
                            : "border-slate-200 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-slate-900 truncate">
                              {item.ulr_number}
                            </p>
                            <p className="text-xs text-slate-600 truncate">
                              {item.customer_name || "Customer"} · {item.report_number}
                            </p>
                          </div>
                          <span
                            className={`px-2 py-0.5 text-[10px] font-semibold rounded-full border shrink-0 ${stateBadgeStyle(
                              item.status
                            )}`}
                          >
                            {item.status}
                          </span>
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                          <span>v{item.current_version_number ?? 1}</span>
                          {item.job_card_number && <span>{item.job_card_number}</span>}
                          <span>Sig: {item.verification_status}</span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Action & Audit Panel */}
            <div className="lg:col-span-7 space-y-6">
              {!selectedItem ? (
                <div className="bg-white border border-slate-200 rounded-xl p-12 text-center text-sm text-slate-500">
                  Select a report to inspect verification status, execute workflow transitions, or
                  view full release audit history.
                </div>
              ) : (
                <>
                  {/* Selected Summary & Segregation Policy */}
                  <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                      <div>
                        <h2 className="text-base font-bold text-slate-900">
                          {selectedItem.ulr_number}
                        </h2>
                        <p className="text-xs text-slate-500">
                          {selectedItem.report_number} · v{selectedItem.current_version_number ?? 1}
                          {selectedItem.signatory_name
                            ? ` · Signatory: ${selectedItem.signatory_name}`
                            : ""}
                        </p>
                      </div>
                      <span
                        className={`px-2.5 py-1 text-xs font-semibold rounded-full border ${stateBadgeStyle(
                          selectedItem.status
                        )}`}
                      >
                        {selectedItem.status}
                      </span>
                    </div>

                    {/* Segregation Guard Summary */}
                    {metadata && (
                      <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs text-slate-600 flex flex-wrap items-center justify-between gap-3">
                        <div className="flex flex-wrap items-center gap-3">
                          <span className="font-semibold text-slate-800">Active Policy:</span>
                          <span>
                            Generator != Releaser:{" "}
                            {metadata.segregation_policy.require_releaser_distinct_from_generator
                              ? "Enforced"
                              : "Optional"}
                          </span>
                          <span>
                            Signatory != Releaser:{" "}
                            {metadata.segregation_policy.require_releaser_distinct_from_signatory
                              ? "Enforced"
                              : "Optional"}
                          </span>
                          <span>
                            Crypto Check:{" "}
                            {metadata.segregation_policy
                              .require_cryptographic_verification_before_release
                              ? "Mandatory"
                              : "Optional"}
                          </span>
                        </div>
                        {isLabAdmin && (
                          <button
                            type="button"
                            disabled={isSubmitting}
                            onClick={() =>
                              void toggleSegregationFlag("require_releaser_distinct_from_generator")
                            }
                            className="px-2.5 py-1 text-[11px] font-semibold rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                          >
                            {metadata.segregation_policy.require_releaser_distinct_from_generator
                              ? "Allow Generator Release"
                              : "Enforce Generator != Releaser"}
                          </button>
                        )}
                      </div>
                    )}

                    {/* Stage Routing Buttons */}
                    {(selectedItem.status === "DRAFT" ||
                      selectedItem.status === "PENDING_SIGNATORY") && (
                      <div className="flex flex-wrap items-center gap-2">
                        {selectedItem.status === "DRAFT" && (
                          <button
                            type="button"
                            onClick={handleSubmitForSignatory}
                            disabled={isSubmitting}
                            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-amber-600 text-white rounded-lg hover:bg-amber-700 disabled:opacity-50"
                          >
                            <Send className="w-3.5 h-3.5" />
                            Send to Authorized Signatory
                          </button>
                        )}
                        <Link
                          href={`/lab/reports/preview?reportId=${selectedItem.report_id}`}
                          className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-[#003EED] text-white rounded-lg hover:bg-[#0031C4]"
                        >
                          <ShieldCheck className="w-3.5 h-3.5" />
                          Open Preview &amp; Sign →
                        </Link>
                      </div>
                    )}

                    {selectedItem.status === "RELEASED" && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-xs text-emerald-900">
                        <span className="font-semibold">
                          Report officially released and published to Customer Portal.
                        </span>
                        <Link
                          href={`/lab/reports/register?reportId=${selectedItem.report_id}`}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-700 text-white font-semibold hover:bg-emerald-800"
                        >
                          Download / Resend / Revisions <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                      </div>
                    )}

                    {selectedItem.status === "SIGNED" && (
                      <button
                        type="button"
                        onClick={handleSubmitForRelease}
                        disabled={isSubmitting}
                        className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-purple-600 text-white rounded-lg hover:bg-purple-700 disabled:opacity-50"
                      >
                        <Send className="w-3.5 h-3.5" />
                        Queue for Final Release Review
                      </button>
                    )}

                    {/* Final Release Checklist & Approval */}
                    {(selectedItem.status === "PENDING_RELEASE" ||
                      (selectedItem.status === "SIGNED" &&
                        metadata?.segregation_policy.allow_direct_release_from_signed)) && (
                      <div className="border border-emerald-200 bg-emerald-50/40 rounded-xl p-4 space-y-3">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-900 flex items-center gap-1.5">
                          <CheckCircle2 className="w-4 h-4 text-emerald-700" />
                          Final Release Verification Checklist
                        </h3>
                        <div className="space-y-2">
                          {(metadata?.release_checklist_items || []).map((chk) => (
                            <label
                              key={chk.code}
                              className="flex items-start gap-2 text-xs text-slate-700 cursor-pointer"
                            >
                              <input
                                type="checkbox"
                                checked={Boolean(checklist[chk.code])}
                                onChange={(e) =>
                                  setChecklist({ ...checklist, [chk.code]: e.target.checked })
                                }
                                className="mt-0.5 rounded border-slate-300 text-emerald-700"
                              />
                              <span>
                                {chk.label}
                                {chk.is_required ? " *" : ""}
                              </span>
                            </label>
                          ))}
                        </div>
                        <input
                          type="text"
                          placeholder="Final approval remarks..."
                          value={releaseRemarks}
                          onChange={(e) => setReleaseRemarks(e.target.value)}
                          className="w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs"
                        />
                        <button
                          type="button"
                          onClick={handleApproveRelease}
                          disabled={isSubmitting}
                          className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-emerald-700 text-white rounded-lg hover:bg-emerald-800 disabled:opacity-50"
                        >
                          <Lock className="w-3.5 h-3.5" />
                          Approve &amp; Officially Release Report
                        </button>
                      </div>
                    )}

                    {/* Pre-release Rejection */}
                    {!["RELEASED", "REJECTED", "WITHDRAWN"].includes(selectedItem.status) && (
                      <div className="border border-rose-200 bg-rose-50/30 rounded-xl p-4 space-y-2.5">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-rose-900 flex items-center gap-1.5">
                          <Ban className="w-3.5 h-3.5 text-rose-700" />
                          Reject Prior to Release
                        </h3>
                        <select
                          value={rejectionCode}
                          onChange={(e) => setRejectionCode(e.target.value)}
                          className="w-full rounded-lg border border-rose-200 bg-white px-2.5 py-1.5 text-xs"
                        >
                          {(metadata?.rejection_reasons || []).map((r) => (
                            <option key={r.code} value={r.code}>
                              {r.title}
                            </option>
                          ))}
                        </select>
                        <input
                          type="text"
                          placeholder="Detailed rejection explanation..."
                          value={rejectionText}
                          onChange={(e) => setRejectionText(e.target.value)}
                          className="w-full rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs"
                        />
                        <button
                          type="button"
                          onClick={handleRejectReport}
                          disabled={isSubmitting}
                          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold bg-rose-600 text-white rounded-lg hover:bg-rose-700 disabled:opacity-50"
                        >
                          <ShieldAlert className="w-3.5 h-3.5" />
                          Reject Report Version
                        </button>
                      </div>
                    )}

                    {/* Post-release Withdrawal */}
                    {selectedItem.status === "RELEASED" && (
                      <div className="border border-orange-200 bg-orange-50/40 rounded-xl p-4 space-y-2.5">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-orange-900 flex items-center gap-1.5">
                          <Undo2 className="w-3.5 h-3.5 text-orange-700" />
                          Withdraw / Recall Released Report
                        </h3>
                        <input
                          type="text"
                          placeholder="Mandatory audit justification for recalling released report..."
                          value={withdrawalReason}
                          onChange={(e) => setWithdrawalReason(e.target.value)}
                          className="w-full rounded-lg border border-orange-200 bg-white px-3 py-1.5 text-xs"
                        />
                        <button
                          type="button"
                          onClick={handleWithdrawReport}
                          disabled={isSubmitting}
                          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold bg-orange-600 text-white rounded-lg hover:bg-orange-700 disabled:opacity-50"
                        >
                          Withdraw Official Report
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Chronological Workflow History */}
                  <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
                    <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                      <History className="w-4 h-4 text-[#003EED]" />
                      Approval &amp; Release Audit Trail
                    </h3>
                    {!historyResp?.audit_events.length ? (
                      <p className="text-xs text-slate-400 py-4 text-center">
                        No workflow transitions logged yet.
                      </p>
                    ) : (
                      <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
                        {historyResp.audit_events.map((ev) => (
                          <div
                            key={ev.id}
                            className="p-2.5 rounded-lg border border-slate-200 bg-slate-50/70 text-xs"
                          >
                            <div className="flex items-center justify-between font-semibold text-slate-800">
                              <span>{ev.action}</span>
                              <span className="text-[11px] font-normal text-slate-500">
                                {new Date(ev.created_at).toLocaleString()}
                              </span>
                            </div>
                            {ev.actor_email && (
                              <p className="text-[11px] text-slate-500 mt-0.5">
                                By: {ev.actor_email}
                              </p>
                            )}
                            {ev.change_reason && (
                              <p className="text-slate-700 mt-1">{ev.change_reason}</p>
                            )}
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
