"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  BarChart3,
  Calculator,
  CheckCircle2,
  ClipboardCheck,
  Eye,
  FileCheck2,
  FlaskConical,
  History,
  RefreshCw,
  RotateCcw,
  Search,
  Shield,
  ShieldCheck,
  Unlock,
  X,
} from "lucide-react";
import type {
  FieldDiff,
  ReportTemplateItem,
  VersionDiffResponse,
  VersionSectionDiff,
} from "@lims/shared-types";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { LabGuard } from "@/modules/auth/LabGuard";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { getLabNavItemsForRole, getLabRoleCategory } from "@/modules/lab/navigation";
import { api } from "@/services/api";

interface ReviewQueueItem {
  datasheet_id: string;
  test_record_id: string;
  test_id_number: string;
  template_name: string;
  version_number: number;
  status: string;
  submitted_by_user_id: string;
  submitted_by_email: string | null;
  submitted_at: string;
  requires_supervisor_approval: boolean;
  test_name?: string | null;
  test_code?: string | null;
  sample_reference?: string | null;
  customer_name?: string | null;
  technician_name?: string | null;
  formula_name?: string | null;
  formula_expression?: string | null;
  calculated_result?: string | null;
  calculated_unit?: string | null;
  field_values_summary?: Array<{
    parameter_id: string;
    value: string;
    unit_symbol?: string;
    is_calculated?: boolean;
  }>;
  observations_count?: number;
  return_remarks?: string | null;
  approval_remarks?: string | null;
  approved_at?: string | null;
  job_card_id?: string | null;
  job_card_number?: string | null;
  existing_report_id?: string | null;
  existing_report_number?: string | null;
}

// L8.4 Version comparison types
interface VersionSummary {
  id: string;
  datasheet_record_id: string;
  version_number: number;
  field_values_snapshot: Record<string, any>[];
  observations_snapshot: Record<string, any>[];
  calculations_snapshot: Record<string, any> | null;
  validation_snapshot: Record<string, any> | null;
  submitted_by_user_id: string;
  submitted_at: string;
  submission_remarks: string | null;
}

interface ReviewQueueResponse {
  items: ReviewQueueItem[];
  total_count: number;
  page: number;
  page_size: number;
}

interface ReviewDetailPayload {
  datasheet_id: string;
  test_record_id: string;
  execution_id: string;
  test_id_number: string;
  test_name?: string | null;
  test_code?: string | null;
  sample_reference?: string | null;
  customer_name?: string | null;
  status: string;
  version: number;
  is_locked: boolean;
  template_name: string;
  formula_code?: string | null;
  formula_name?: string | null;
  formula_expression?: string | null;
  output_unit_symbol?: string | null;
  calculated_result?: string | null;
  parameters: Array<Record<string, any>>;
  field_values: Array<Record<string, any>>;
  observations: Array<Record<string, any>>;
  submission_history: Array<{
    id: string;
    action: string;
    from_status?: string | null;
    to_status: string;
    action_by_email?: string | null;
    action_timestamp: string;
    reason_title?: string | null;
    remarks?: string | null;
  }>;
  submitted_at?: string | null;
  approved_at?: string | null;
}

export default function DatasheetReviewQueuePage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getStateMeta, getReasonsByCategory } = useTestingMetadata();

  const roleCategory = getLabRoleCategory(user?.role);
  const isAdmin = roleCategory === "ADMIN";

  const [statusFilter, setStatusFilter] = useState<string>(isAdmin ? "ALL" : "SUBMITTED");
  const [queueData, setQueueData] = useState<ReviewQueueResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [filterText, setFilterText] = useState("");

  // Inspect Modal
  const [inspectDetail, setInspectDetail] = useState<ReviewDetailPayload | null>(null);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [datasheetVersions, setDatasheetVersions] = useState<VersionSummary[]>([]);
  const [isLoadingVersions, setIsLoadingVersions] = useState(false);
  const [versionCompareModal, setVersionCompareModal] = useState<{
    open: boolean;
    versionA: number | null;
    versionB: number | null;
    diffData: VersionDiffResponse | null;
    loading: boolean;
    versionLabelA?: string;
    versionLabelB?: string;
  }>({
    open: false,
    versionA: null,
    versionB: null,
    diffData: null,
    loading: false,
  });

  // Approve Modal
  const [approveTargetId, setApproveTargetId] = useState<string | null>(null);
  const [approveRemarks, setApproveRemarks] = useState("");
  const [isApproving, setIsApproving] = useState(false);

  // Return for Correction Modal
  const [showReturnModal, setShowReturnModal] = useState(false);
  const [activeDatasheetId, setActiveDatasheetId] = useState<string | null>(null);
  const [returnReasonId, setReturnReasonId] = useState("");
  const [returnRemarks, setReturnRemarks] = useState("");
  const [isSubmittingReturn, setIsSubmittingReturn] = useState(false);

  // Reopen Modal
  const [showReopenModal, setShowReopenModal] = useState(false);
  const [reopenReasonId, setReopenReasonId] = useState("");
  const [reopenRemarks, setReopenRemarks] = useState("");
  const [isSubmittingReopen, setIsSubmittingReopen] = useState(false);

  // Quality Verification & Report Generation state
  const [verifyingId, setVerifyingId] = useState<string | null>(null);
  const [reportTemplates, setReportTemplates] = useState<ReportTemplateItem[]>([]);
  const [generateModalItem, setGenerateModalItem] = useState<ReviewQueueItem | null>(null);
  const [selectedTemplateId, setSelectedTemplateId] = useState<string>("");
  const [isGeneratingReport, setIsGeneratingReport] = useState(false);

  const returnReasons = getReasonsByCategory("RETURN_FOR_CORRECTION");
  const reopenReasons = getReasonsByCategory("REOPEN");

  useEffect(() => {
    setStatusFilter(roleCategory === "ADMIN" ? "ALL" : "SUBMITTED");
  }, [roleCategory]);

  const loadQueue = async (targetStatus?: string) => {
    try {
      setIsLoading(true);
      const effectiveStatus = targetStatus ?? statusFilter;
      const res = (await api.get(
        `/api/v1/lab/datasheets/module8/review-queue?page=1&page_size=50&status=${encodeURIComponent(
          effectiveStatus
        )}`
      )) as ReviewQueueResponse;
      setQueueData(res);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load review queue");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadQueue(statusFilter);
  }, [statusFilter]);

  const openInspector = async (datasheetId: string) => {
    try {
      setIsLoadingDetail(true);
      const detail = (await api.get(
        `/api/v1/lab/datasheets/${datasheetId}/review-detail`
      )) as ReviewDetailPayload;
      setInspectDetail(detail);

      // Load versions for comparison (L8.4)
      setIsLoadingVersions(true);
      try {
        const versionsRes = (await api.get(
          `/api/v1/lab/datasheets/${datasheetId}/versions`
        )) as VersionSummary[];
        setDatasheetVersions(versionsRes || []);
      } catch {
        // Versions might not be available for all datasheets
        setDatasheetVersions([]);
      }
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load datasheet details");
    } finally {
      setIsLoadingDetail(false);
      setIsLoadingVersions(false);
    }
  };

  // L8.4 Version comparison
  const loadVersionComparison = async (datasheetId: string, versionA: number, versionB: number) => {
    try {
      const diff = (await api.get(
        `/api/v1/lab/datasheets/${datasheetId}/versions/${versionA}/compare/${versionB}`
      )) as VersionDiffResponse;
      return diff;
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load version comparison");
      return null;
    }
  };

  const openVersionCompare = (versionANumber: number, versionBNumber: number) => {
    const versionAData = datasheetVersions.find((v) => v.version_number === versionANumber);
    const versionBData = datasheetVersions.find((v) => v.version_number === versionBNumber);

    const versionALabel = versionAData
      ? getVersionDisplayLabel(versionAData)
      : `v${versionANumber}`;
    const versionBLabel = versionBData
      ? getVersionDisplayLabel(versionBData)
      : `v${versionBNumber}`;

    setVersionCompareModal({
      open: true,
      versionA: versionANumber,
      versionB: versionBNumber,
      diffData: null,
      loading: true,
      versionLabelA: versionALabel,
      versionLabelB: versionBLabel,
    });

    if (inspectDetail?.datasheet_id) {
      loadVersionComparison(inspectDetail.datasheet_id, versionANumber, versionBNumber).then(
        (diff) => {
          setVersionCompareModal((prev) => ({
            ...prev,
            diffData: diff || null,
            loading: false,
          }));
        }
      );
    }
  };

  // Helper to get display names for versions
  const getVersionDisplayLabel = (v: VersionSummary) => {
    const dateStr = v.submitted_at ? new Date(v.submitted_at).toLocaleDateString() : "No date";
    return `v${v.version_number} (${dateStr})`;
  };

  const handleApprove = async () => {
    const targetId = approveTargetId || inspectDetail?.datasheet_id;
    if (!targetId) return;
    try {
      setIsApproving(true);
      await api.post(`/api/v1/lab/datasheets/${targetId}/approve`, {
        remarks:
          approveRemarks.trim() || "Verified and forwarded to Lab Admin for report generation",
      });
      toastSuccess("Datasheet Approved", "Forwarded to Lab Admin's Ready-for-Report queue.");
      setApproveTargetId(null);
      setApproveRemarks("");
      setInspectDetail(null);
      loadQueue(statusFilter);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to approve datasheet");
    } finally {
      setIsApproving(false);
    }
  };

  const handleReturn = async () => {
    if (!activeDatasheetId || !returnRemarks.trim()) {
      toastError("Please provide specific correction feedback for the technician.");
      return;
    }
    try {
      setIsSubmittingReturn(true);
      await api.post(`/api/v1/lab/datasheets/${activeDatasheetId}/return`, {
        reason_id: returnReasonId || undefined,
        remarks: returnRemarks.trim(),
      });
      toastSuccess(
        "Returned to Technician",
        "Datasheet unlocked so the technician can re-test and resubmit."
      );
      setShowReturnModal(false);
      setReturnReasonId("");
      setReturnRemarks("");
      setActiveDatasheetId(null);
      setInspectDetail(null);
      loadQueue(statusFilter);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to return datasheet");
    } finally {
      setIsSubmittingReturn(false);
    }
  };

  const handleReopen = async () => {
    if (!activeDatasheetId || !reopenReasonId || !reopenRemarks) {
      toastError("Please select a reason and provide detailed justification");
      return;
    }
    try {
      setIsSubmittingReopen(true);
      await api.post(`/api/v1/lab/datasheets/${activeDatasheetId}/reopen`, {
        reason_id: reopenReasonId,
        remarks: reopenRemarks,
      });
      toastSuccess("Datasheet reopened for amendment");
      setShowReopenModal(false);
      setReopenReasonId("");
      setReopenRemarks("");
      setActiveDatasheetId(null);
      loadQueue(statusFilter);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to reopen datasheet");
    } finally {
      setIsSubmittingReopen(false);
    }
  };

  const handleVerifyDatasheet = async (datasheetId: string) => {
    try {
      setVerifyingId(datasheetId);
      await api.verifyDatasheetForReport(
        datasheetId,
        "Verified technical calculations and records for report generation"
      );
      toastSuccess(
        "Quality Verification Complete",
        "Datasheet is now verified and ready to generate the Official Test Report."
      );
      setInspectDetail(null);
      loadQueue(statusFilter);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Quality verification failed");
    } finally {
      setVerifyingId(null);
    }
  };

  const openGenerateReportModal = async (item: ReviewQueueItem) => {
    if (!item.job_card_id) {
      toastError("This test is not linked to a Job Card yet.");
      return;
    }
    setGenerateModalItem(item);
    try {
      const resp = await api.listLabReportTemplates({ page_size: 100 });
      const activeList = (resp.items || []).filter((t) => t.status === "ACTIVE" || t.is_active);
      const listToUse = activeList.length > 0 ? activeList : resp.items || [];
      setReportTemplates(listToUse);
      if (listToUse[0]) {
        setSelectedTemplateId(listToUse[0].id);
      }
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load report templates");
    }
  };

  const handleGenerateReport = async () => {
    if (!generateModalItem?.job_card_id || !selectedTemplateId) {
      toastError("Choose a Report Template before generating.");
      return;
    }
    try {
      setIsGeneratingReport(true);
      const result = await api.generateTestReport({
        job_card_id: generateModalItem.job_card_id,
        template_id: selectedTemplateId,
      });
      toastSuccess(
        `Generated ${result.report_number}`,
        `ULR ${result.ulr_number} created cleanly. Open Report Preview & Signing next.`
      );
      setGenerateModalItem(null);
      loadQueue(statusFilter);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Report generation failed");
    } finally {
      setIsGeneratingReport(false);
    }
  };

  const filteredItems = (queueData?.items || []).filter((item) => {
    if (!filterText) return true;
    const q = filterText.toLowerCase();
    return (
      item.test_id_number.toLowerCase().includes(q) ||
      (item.test_name || "").toLowerCase().includes(q) ||
      (item.sample_reference || "").toLowerCase().includes(q) ||
      (item.customer_name || "").toLowerCase().includes(q) ||
      (item.technician_name || item.submitted_by_email || "").toLowerCase().includes(q)
    );
  });

  const navItems = getLabNavItemsForRole(user?.role, user?.roleName);

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={navItems}
        userFullName={user?.fullName || "Reviewer"}
        userEmail={user?.email || "reviewer@imperium.local"}
        userRole={user?.role || "Manager"}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white p-5 rounded-xl border border-[#EDF0F3] shadow-2xs">
            <div>
              <h1 className="text-lg font-bold text-[#1A202C] flex items-center gap-2">
                <ClipboardCheck className="w-5 h-5 text-[#003EED]" />
                {isAdmin
                  ? "Datasheet Review, Verification & Report Hand-Off"
                  : "Technical Review & Verification Queue"}
              </h1>
              <p className="text-xs text-[#718096] mt-0.5">
                Follow the 4-step workflow: Review submitted readings, verify calculations, generate
                official test reports, then preview and sign.
              </p>
            </div>
            <div className="flex items-center gap-2 self-start sm:self-auto">
              <Link
                href="/lab/reports/preview"
                className="px-3 py-1.5 text-xs font-semibold text-[#003EED] bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 inline-flex items-center gap-1.5"
              >
                Reports Preview &amp; Sign
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
              <button
                type="button"
                onClick={() => loadQueue(statusFilter)}
                disabled={isLoading}
                className="px-3 py-1.5 text-xs font-medium border border-[#EDF0F3] rounded-lg text-[#4A5568] hover:bg-[#F8FAFC] flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>
            </div>
          </div>

          {/* Simple 4-Step Workflow Strip */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-xs">
            {[
              {
                step: "1. Pending Review",
                filter: "SUBMITTED",
                desc: "Inspect & approve or return",
              },
              { step: "2. Quality Verify", filter: "APPROVED", desc: "Confirm for report output" },
              {
                step: "3. Generate Report",
                filter: "QUALITY_VERIFIED",
                desc: "Create official PDF draft",
              },
              {
                step: "4. Returned Rework",
                filter: "RETURNED_FOR_CORRECTION",
                desc: "Awaiting technician fix",
              },
            ].map((s) => (
              <button
                key={s.step}
                type="button"
                onClick={() => setStatusFilter(s.filter)}
                className={`text-left p-3 rounded-xl border transition ${
                  statusFilter === s.filter
                    ? "bg-blue-50/70 border-[#003EED] text-[#003EED]"
                    : "bg-white border-[#EDF0F3] text-slate-700 hover:bg-slate-50"
                }`}
              >
                <div className="font-bold">{s.step}</div>
                <div className="text-[11px] opacity-75 mt-0.5">{s.desc}</div>
              </button>
            ))}
          </div>

          {/* Workflow Status Tabs + Search */}
          <div className="bg-white p-3.5 rounded-xl border border-[#EDF0F3] shadow-2xs flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {[
                { key: "SUBMITTED", label: "Pending Review" },
                { key: "APPROVED", label: "Approved (Needs Verify)" },
                { key: "QUALITY_VERIFIED", label: "Ready for Report" },
                { key: "RETURNED_FOR_CORRECTION", label: "Returned" },
                { key: "ALL", label: "All Datasheets" },
              ].map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setStatusFilter(tab.key)}
                  className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition-colors ${
                    statusFilter === tab.key
                      ? "bg-[#003EED] text-white shadow-2xs"
                      : "bg-[#F8FAFC] text-[#4A5568] hover:bg-[#EDF0F3]"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="relative w-full md:w-72">
              <Search className="w-3.5 h-3.5 text-[#A0AEC0] absolute left-3 top-2.5" />
              <input
                type="text"
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                placeholder="Search Test ID, sample, client, tech..."
                className="w-full pl-8 pr-3 py-1.5 text-xs border border-[#EDF0F3] rounded-lg bg-[#F8FAFC]"
              />
            </div>
          </div>

          {/* Table */}
          <div className="bg-white rounded-xl border border-[#EDF0F3] shadow-2xs overflow-x-auto">
            {isLoading ? (
              <div className="p-8 text-center text-xs text-[#718096]">Loading datasheets...</div>
            ) : filteredItems.length === 0 ? (
              <div className="p-10 text-center text-xs text-[#718096]">
                No datasheets found under the selected filter.
              </div>
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#EDF0F3] bg-[#F8FAFC] text-2xs text-[#718096] uppercase">
                    <th className="p-3 font-semibold">Test & Sample</th>
                    <th className="p-3 font-semibold">Formula & Result</th>
                    <th className="p-3 font-semibold">Technician</th>
                    <th className="p-3 font-semibold">Status</th>
                    <th className="p-3 font-semibold text-right">Manager / Admin Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF0F3]">
                  {filteredItems.map((item) => {
                    const statusMeta = getStateMeta(item.status, "DATASHEET");
                    return (
                      <tr key={item.datasheet_id} className="hover:bg-[#F8FAFC]/60">
                        <td className="p-3">
                          <div className="font-mono font-bold text-xs text-[#1A202C]">
                            {item.test_id_number}
                          </div>
                          <div className="text-xs font-semibold text-[#2D3748]">
                            {item.test_name || item.template_name}
                          </div>
                          <div className="text-3xs text-[#718096] mt-0.5">
                            {item.sample_reference ? `Sample: ${item.sample_reference}` : ""}
                            {item.customer_name ? ` • ${item.customer_name}` : ""}
                          </div>
                        </td>

                        <td className="p-3">
                          {item.calculated_result ? (
                            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-50 border border-emerald-200">
                              <span className="font-mono text-xs font-bold text-emerald-800">
                                {item.calculated_result}
                                {item.calculated_unit ? ` ${item.calculated_unit}` : ""}
                              </span>
                            </div>
                          ) : (
                            <span className="text-xs text-[#718096]">Manual / Pending Calc</span>
                          )}
                          {item.formula_name && (
                            <div className="text-3xs text-[#718096] mt-1 font-mono">
                              {item.formula_name}
                            </div>
                          )}
                        </td>

                        <td className="p-3 text-xs text-[#4A5568]">
                          <div className="font-medium">
                            {item.technician_name || item.submitted_by_email || "Technician"}
                          </div>
                          <div className="text-3xs text-[#718096]">
                            v{item.version_number} •{" "}
                            {item.submitted_at ? new Date(item.submitted_at).toLocaleString() : "-"}
                          </div>
                        </td>

                        <td className="p-3">
                          <span
                            className="inline-flex px-2.5 py-0.5 rounded-full text-3xs font-semibold"
                            style={{
                              backgroundColor: `${statusMeta.colorCode}15`,
                              color: statusMeta.colorCode,
                            }}
                          >
                            {item.status === "APPROVED"
                              ? "Approved — Ready for Report"
                              : statusMeta.displayName}
                          </span>
                          {item.return_remarks && item.status === "RETURNED_FOR_CORRECTION" && (
                            <div className="text-3xs text-amber-700 mt-1 max-w-[200px] truncate">
                              Note: {item.return_remarks}
                            </div>
                          )}
                        </td>

                        <td className="p-3 text-right">
                          <div className="flex flex-wrap items-center justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => openInspector(item.datasheet_id)}
                              className="px-2.5 py-1.5 text-2xs font-semibold bg-slate-100 text-slate-800 rounded-lg hover:bg-slate-200 inline-flex items-center gap-1"
                            >
                              <Eye className="w-3.5 h-3.5" />
                              Inspect
                            </button>

                            {item.status === "SUBMITTED" && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setApproveTargetId(item.datasheet_id);
                                    setApproveRemarks("");
                                  }}
                                  className="px-2.5 py-1.5 text-2xs font-semibold bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 inline-flex items-center gap-1"
                                >
                                  <CheckCircle2 className="w-3.5 h-3.5" />
                                  Approve & Send to Admin
                                </button>

                                <button
                                  type="button"
                                  onClick={() => {
                                    setActiveDatasheetId(item.datasheet_id);
                                    setReturnReasonId("");
                                    setReturnRemarks("");
                                    setShowReturnModal(true);
                                  }}
                                  className="px-2.5 py-1.5 text-2xs font-semibold bg-amber-50 text-amber-700 border border-amber-200 rounded-lg hover:bg-amber-100 inline-flex items-center gap-1"
                                >
                                  <RotateCcw className="w-3.5 h-3.5" />
                                  Return
                                </button>
                              </>
                            )}

                            {item.status === "APPROVED" && (
                              <button
                                type="button"
                                onClick={() => handleVerifyDatasheet(item.datasheet_id)}
                                disabled={verifyingId === item.datasheet_id}
                                className="px-2.5 py-1.5 text-2xs font-bold bg-[#003EED] text-white rounded-lg hover:bg-[#0031C4] inline-flex items-center gap-1 disabled:opacity-50"
                              >
                                <ShieldCheck className="w-3.5 h-3.5" />
                                {verifyingId === item.datasheet_id
                                  ? "Verifying..."
                                  : "Verify for Report"}
                              </button>
                            )}

                            {item.status === "QUALITY_VERIFIED" &&
                              (item.existing_report_id ? (
                                <Link
                                  href={`/lab/reports/preview?reportId=${item.existing_report_id}`}
                                  className="px-2.5 py-1.5 text-2xs font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg hover:bg-emerald-100 inline-flex items-center gap-1"
                                >
                                  <FileCheck2 className="w-3.5 h-3.5" />
                                  {item.existing_report_number || "Open Report"} →
                                </Link>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => openGenerateReportModal(item)}
                                  className="px-2.5 py-1.5 text-2xs font-bold bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 inline-flex items-center gap-1"
                                >
                                  <FileCheck2 className="w-3.5 h-3.5" />
                                  Generate Report
                                </button>
                              ))}

                            {item.status === "SUBMITTED" || item.status === "APPROVED" ? (
                              <button
                                type="button"
                                onClick={() => {
                                  setActiveDatasheetId(item.datasheet_id);
                                  setShowReopenModal(true);
                                }}
                                className="px-2 py-1.5 text-2xs font-medium text-blue-700 hover:bg-blue-50 rounded-lg inline-flex items-center gap-1"
                                title="Reopen for revision"
                              >
                                <Unlock className="w-3.5 h-3.5" />
                              </button>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        </div>

        {/* Datasheet Inspector Modal */}
        {(inspectDetail || isLoadingDetail) && (
          <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-3xl w-full max-h-[90vh] flex flex-col shadow-2xl border border-slate-200 overflow-hidden">
              <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between shrink-0">
                <div>
                  <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                    <FlaskConical className="w-5 h-5 text-[#003EED]" />
                    Datasheet Inspection {inspectDetail ? `• ${inspectDetail.test_id_number}` : ""}
                  </h3>
                  {inspectDetail && (
                    <p className="text-xs text-slate-500 mt-0.5">
                      {inspectDetail.test_name || inspectDetail.template_name} • Sample{" "}
                      {inspectDetail.sample_reference || "-"} • Client{" "}
                      {inspectDetail.customer_name || "-"}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  {isLoadingVersions && (
                    <RefreshCw className="w-4 h-4 animate-spin text-slate-400" />
                  )}
                  {datasheetVersions.length > 1 && (
                    <button
                      type="button"
                      onClick={() => {
                        const sorted = [...datasheetVersions].sort(
                          (a, b) => b.version_number - a.version_number
                        );
                        if (sorted.length >= 2 && sorted[0] && sorted[1]) {
                          openVersionCompare(sorted[1].version_number, sorted[0].version_number);
                        }
                      }}
                      className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg"
                      title="Compare versions (side-by-side diff)"
                    >
                      <History className="w-5 h-5" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setInspectDetail(null)}
                    className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>
              </div>

              <div className="p-6 overflow-y-auto space-y-5 flex-1">
                {isLoadingDetail || !inspectDetail ? (
                  <div className="py-12 text-center text-xs text-slate-500">
                    Loading full datasheet parameters & calculation trail...
                  </div>
                ) : (
                  <>
                    {/* Formula & Computed Outcome Banner */}
                    {(inspectDetail.formula_expression || inspectDetail.calculated_result) && (
                      <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                        <div>
                          <div className="text-xs font-bold text-emerald-900">
                            Formula:{" "}
                            {inspectDetail.formula_name ||
                              inspectDetail.formula_code ||
                              "Linked Formula"}
                          </div>
                          {inspectDetail.formula_expression && (
                            <div className="font-mono text-xs text-emerald-700 mt-1">
                              {inspectDetail.formula_expression}
                            </div>
                          )}
                        </div>
                        <div className="text-right">
                          <div className="text-2xs font-bold uppercase text-emerald-700">
                            Computed Result
                          </div>
                          <div className="text-xl font-black font-mono text-emerald-900">
                            {inspectDetail.calculated_result || "Not Evaluated"}{" "}
                            {inspectDetail.output_unit_symbol || ""}
                          </div>
                        </div>
                      </div>
                    )}

                    {/* Parameters Grid */}
                    <div>
                      <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2.5">
                        Recorded Parameter Measurements
                      </h4>
                      <div className="border border-slate-200 rounded-xl divide-y divide-slate-100">
                        {inspectDetail.parameters.length === 0 ? (
                          <div className="p-4 text-xs text-slate-400">
                            No parameter schema recorded.
                          </div>
                        ) : (
                          inspectDetail.parameters.map((param) => {
                            const pId = String(param.id || param.parameter_id);
                            const fv = inspectDetail.field_values.find(
                              (v) =>
                                v.parameter_id === pId ||
                                v.parameter_id?.toLowerCase() === pId.toLowerCase()
                            );
                            const displayVal = fv
                              ? fv.numeric_value ??
                                fv.text_value ??
                                (fv.boolean_value !== null && fv.boolean_value !== undefined
                                  ? String(fv.boolean_value)
                                  : "—")
                              : "—";
                            return (
                              <div
                                key={pId}
                                className="px-4 py-2.5 flex items-center justify-between text-xs"
                              >
                                <div>
                                  <span className="font-semibold text-slate-800">
                                    {param.label || param.name || pId}
                                  </span>
                                  <span className="ml-2 font-mono text-2xs text-slate-400">
                                    ({pId})
                                  </span>
                                </div>
                                <div className="font-mono font-bold text-slate-900">
                                  {displayVal}{" "}
                                  <span className="text-slate-500 font-normal">
                                    {fv?.unit_symbol || param.unit_symbol || param.unit || ""}
                                  </span>
                                </div>
                              </div>
                            );
                          })
                        )}
                      </div>
                    </div>

                    {/* Submission & Audit Trail */}
                    {inspectDetail.submission_history.length > 0 && (
                      <div>
                        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2.5">
                          Review & Audit Timeline
                        </h4>
                        <div className="space-y-2">
                          {inspectDetail.submission_history.map((h) => (
                            <div
                              key={h.id}
                              className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs flex items-start justify-between gap-3"
                            >
                              <div>
                                <div className="font-bold text-slate-800">
                                  {h.action} ({h.from_status || "NONE"} → {h.to_status})
                                </div>
                                {h.remarks && <p className="text-slate-600 mt-0.5">{h.remarks}</p>}
                                <div className="text-2xs text-slate-400 mt-1">
                                  By {h.action_by_email || "System"}
                                </div>
                              </div>
                              <div className="text-2xs text-slate-400 shrink-0">
                                {new Date(h.action_timestamp).toLocaleString()}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>

              {inspectDetail && inspectDetail.status === "SUBMITTED" && (
                <div className="px-6 py-4 bg-slate-50 border-t border-slate-200 flex items-center justify-end gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      setActiveDatasheetId(inspectDetail.datasheet_id);
                      setReturnReasonId("");
                      setReturnRemarks("");
                      setShowReturnModal(true);
                    }}
                    className="px-4 py-2 text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-300 rounded-lg hover:bg-amber-100 inline-flex items-center gap-1.5"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    Return to Technician
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setApproveTargetId(inspectDetail.datasheet_id);
                      setApproveRemarks("");
                    }}
                    className="px-4 py-2 text-xs font-bold bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 inline-flex items-center gap-1.5 shadow-sm"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Approve & Forward to Lab Admin
                  </button>
                </div>
              )}
              {inspectDetail && inspectDetail.status === "APPROVED" && (
                <div className="px-6 py-4 bg-slate-50 border-t border-slate-200 flex items-center justify-end gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleVerifyDatasheet(inspectDetail.datasheet_id)}
                    disabled={verifyingId === inspectDetail.datasheet_id}
                    className="px-4 py-2 text-xs font-bold bg-[#003EED] text-white rounded-lg hover:bg-[#0031C4] inline-flex items-center gap-1.5 shadow-sm disabled:opacity-50"
                  >
                    <ShieldCheck className="w-3.5 h-3.5" />
                    {verifyingId === inspectDetail.datasheet_id
                      ? "Verifying..."
                      : "Verify for Official Report"}
                  </button>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Generate Official Test Report Modal */}
        {generateModalItem && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#003EED]">
                <FileCheck2 className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">
                  Generate Official Test Report
                </h3>
              </div>
              <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs space-y-1">
                <div>
                  <span className="text-slate-500">Job Card:</span>{" "}
                  <span className="font-mono font-bold text-slate-900">
                    {generateModalItem.job_card_number || generateModalItem.job_card_id}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">Test:</span>{" "}
                  <span className="font-semibold text-slate-800">
                    {generateModalItem.test_name || generateModalItem.template_name}
                  </span>
                </div>
                {generateModalItem.customer_name && (
                  <div>
                    <span className="text-slate-500">Customer:</span>{" "}
                    <span className="font-medium text-slate-800">
                      {generateModalItem.customer_name}
                    </span>
                  </div>
                )}
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                  Report Template
                </label>
                <select
                  value={selectedTemplateId}
                  onChange={(e) => setSelectedTemplateId(e.target.value)}
                  className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                >
                  {reportTemplates.map((tpl) => (
                    <option key={tpl.id} value={tpl.id}>
                      {tpl.name} ({tpl.code})
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setGenerateModalItem(null)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleGenerateReport}
                  disabled={isGeneratingReport || !selectedTemplateId}
                  className="px-4 py-2 text-xs font-bold bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 disabled:opacity-50"
                >
                  {isGeneratingReport ? "Generating PDF..." : "Generate Report PDF"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Approve Confirmation Modal */}
        {approveTargetId && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-emerald-700">
                <CheckCircle2 className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">Approve & Send to Lab Admin</h3>
              </div>
              <p className="text-xs text-[#718096]">
                Confirm technical verification of observations and calculated result. This marks the
                test completed and makes it visible to Lab Admin for Report Generation.
              </p>

              <div>
                <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                  Manager Verification Remarks{" "}
                  <span className="text-slate-400 font-normal">(Optional)</span>
                </label>
                <textarea
                  rows={2}
                  value={approveRemarks}
                  onChange={(e) => setApproveRemarks(e.target.value)}
                  placeholder="Optional technical review sign-off remarks..."
                  className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setApproveTargetId(null)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleApprove}
                  disabled={isApproving}
                  className="px-4 py-2 text-xs font-bold bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 disabled:opacity-50"
                >
                  {isApproving ? "Approving..." : "Confirm & Forward"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Return for Correction Modal */}
        {showReturnModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#D97706]">
                <RotateCcw className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">
                  Return Datasheet to Technician
                </h3>
              </div>
              <p className="text-xs text-[#718096]">
                Unlock this datasheet and send it back to the technician workbench so they can
                re-enter parameter values and resubmit.
              </p>

              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Return Reason <span className="text-slate-400 font-normal">(Optional)</span>
                  </label>
                  <select
                    value={returnReasonId}
                    onChange={(e) => setReturnReasonId(e.target.value)}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  >
                    <option value="">Auto-select default return reason...</option>
                    {returnReasons.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title} ({r.code})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Specific Correction Instructions <span className="text-red-500">*</span>
                  </label>
                  <textarea
                    rows={3}
                    value={returnRemarks}
                    onChange={(e) => setReturnRemarks(e.target.value)}
                    placeholder="Provide clear instructions on which parameter readings need re-testing..."
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowReturnModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleReturn}
                  disabled={isSubmittingReturn}
                  className="px-4 py-2 text-xs font-semibold bg-[#D97706] text-white rounded-lg hover:bg-[#B45309]"
                >
                  {isSubmittingReturn ? "Returning..." : "Return to Technician"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Reopen Modal */}
        {showReopenModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#003EED]">
                <Unlock className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">
                  Reopen Approved/Submitted Datasheet
                </h3>
              </div>
              <p className="text-xs text-[#718096]">
                Supervisor authorization to reopen unlocks the datasheet for formal revision and
                appends an audit event.
              </p>

              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Reopening Reason <span className="text-red-500">*</span>
                  </label>
                  <select
                    value={reopenReasonId}
                    onChange={(e) => setReopenReasonId(e.target.value)}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  >
                    <option value="">Select reopening reason...</option>
                    {reopenReasons.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title} ({r.code})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Supervisor Justification <span className="text-red-500">*</span>
                  </label>
                  <textarea
                    rows={3}
                    value={reopenRemarks}
                    onChange={(e) => setReopenRemarks(e.target.value)}
                    placeholder="Document audit finding, customer request, or calculation error..."
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowReopenModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleReopen}
                  disabled={isSubmittingReopen}
                  className="px-4 py-2 text-xs font-semibold bg-[#003EED] text-white rounded-lg hover:bg-[#0031C4]"
                >
                  {isSubmittingReopen ? "Reopening..." : "Reopen Datasheet"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Version Comparison Modal (L8.4) */}
        {versionCompareModal.open && (
          <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-4xl w-full max-h-[90vh] flex flex-col shadow-2xl border border-slate-200 overflow-hidden">
              {/* Modal Header */}
              <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between shrink-0">
                <div>
                  <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                    <History className="w-5 h-5 text-[#003EED]" />
                    Version Comparison
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {versionCompareModal.versionLabelA} → {versionCompareModal.versionLabelB}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    setVersionCompareModal((prev) => ({
                      ...prev,
                      open: false,
                      diffData: null,
                    }))
                  }
                  className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              {/* Modal Body */}
              <div className="p-6 overflow-y-auto space-y-5 flex-1">
                {versionCompareModal.loading ? (
                  <div className="py-12 text-center text-xs text-slate-500">
                    <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-[#003EED]" />
                    Computing version differences...
                  </div>
                ) : !versionCompareModal.diffData ? (
                  <div className="py-12 text-center text-xs text-slate-500">
                    No comparison data available.
                  </div>
                ) : (
                  <>
                    {/* Version Info Header */}
                    <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-4">
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
                        <div>
                          <span className="text-xs font-medium text-emerald-700">
                            Version A (Original)
                          </span>
                          <div className="font-bold text-emerald-900">
                            v{versionCompareModal.versionA}
                            <div className="text-xs text-emerald-700">
                              {new Date(
                                versionCompareModal.diffData.version_a_timestamp
                              ).toLocaleString()}
                            </div>
                          </div>
                        </div>
                        <div>
                          <span className="text-xs font-medium text-emerald-700">
                            Version B (Updated)
                          </span>
                          <div className="font-bold text-emerald-900">
                            v{versionCompareModal.versionB}
                            <div className="text-xs text-emerald-700">
                              {new Date(
                                versionCompareModal.diffData.version_b_timestamp
                              ).toLocaleString()}
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>

                    {/* Summary Stats */}
                    <div className="bg-[#EDF0F3]/30 rounded-lg p-3">
                      <div className="flex flex-wrap gap-4 text-xs">
                        <div>
                          <span className="font-semibold text-[#1A202C]">Total Changes: </span>
                          <span className="text-[#003EED]">
                            {versionCompareModal.diffData.summary?.total_changes || 0}
                          </span>
                        </div>
                        <div>
                          <span className="font-semibold text-[#1A202C]">Field Values: </span>
                          <span className="text-[#003EED]">
                            {versionCompareModal.diffData.summary?.field_values_changes || 0}
                          </span>
                        </div>
                        <div>
                          <span className="font-semibold text-[#1A202C]">Observations: </span>
                          <span className="text-[#003EED]">
                            {versionCompareModal.diffData.summary?.observations_changes || 0}
                          </span>
                        </div>
                        <div>
                          <span className="font-semibold text-[#1A202C]">Calculations: </span>
                          <span className="text-[#003EED]">
                            {versionCompareModal.diffData.summary?.calculations_changes || 0}
                          </span>
                        </div>
                        <div>
                          <span className="font-semibold text-[#1A202C]">Validation: </span>
                          <span className="text-[#003EED]">
                            {versionCompareModal.diffData.summary?.validation_changes || 0}
                          </span>
                        </div>
                      </div>
                    </div>

                    {/* Diff Sections */}
                    {renderDiffSectionContent(
                      "field_values_diff",
                      versionCompareModal.diffData.field_values_diff,
                      "Field Values"
                    )}
                    {renderDiffSectionContent(
                      "observations_diff",
                      versionCompareModal.diffData.observations_diff,
                      "Observations"
                    )}
                    {renderDiffSectionContent(
                      "calculations_diff",
                      versionCompareModal.diffData.calculations_diff,
                      "Calculations"
                    )}
                    {renderDiffSectionContent(
                      "validation_diff",
                      versionCompareModal.diffData.validation_diff,
                      "Validation"
                    )}
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}

// Helper function to render diff sections (L8.4)
function renderDiffSectionContent(
  key: string,
  section: VersionSectionDiff | undefined,
  sectionTitle: string
): React.ReactElement | null {
  if (!section) return null;

  const allItems = [
    ...section.added.map((d: FieldDiff) => ({ ...d, _changeType: "ADDED" as const })),
    ...section.removed.map((d: FieldDiff) => ({ ...d, _changeType: "REMOVED" as const })),
    ...section.modified.map((d: FieldDiff) => ({ ...d, _changeType: d.diff_type })),
  ];

  if (allItems.length === 0) return null;

  const getSectionIcon = (key: string) => {
    switch (key) {
      case "field_values_diff":
        return <Calculator className="w-4 h-4" />;
      case "observations_diff":
        return <Eye className="w-4 h-4" />;
      case "calculations_diff":
        return <BarChart3 className="w-4 h-4" />;
      case "validation_diff":
        return <Shield className="w-4 h-4" />;
      default:
        return <AlertCircle className="w-4 h-4" />;
    }
  };

  const getSeverityColor = (severity: string) => {
    switch (severity) {
      case "INFO":
        return "bg-blue-50 border-blue-200 text-blue-700";
      case "WARNING":
        return "bg-amber-50 border-amber-200 text-amber-700";
      case "CRITICAL":
        return "bg-red-50 border-red-200 text-red-700";
      default:
        return "bg-gray-50 border-gray-200 text-gray-700";
    }
  };

  const formatValue = (value: any): string => {
    if (value === null) return "null";
    if (value === undefined) return "undefined";
    if (typeof value === "object") return JSON.stringify(value, null, 2);
    return String(value);
  };

  const changeTypeLabel = (type: string, changeType: string) => {
    if (changeType === "MODIFIED") return "Modified";
    if (type === "ADDED") return "Added";
    if (type === "REMOVED") return "Removed";
    return changeType;
  };

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm">
      <div className="p-4 sm:p-6 border-b border-slate-200">
        <h3 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
          {getSectionIcon(key)}
          {sectionTitle}
        </h3>
      </div>
      <div className="p-4 sm:p-6">
        <div className="space-y-3">
          {allItems.map((item, idx) => (
            <div
              key={`${key}-${idx}-${item.field_path}`}
              className={`rounded-lg border p-3 text-xs ${getSeverityColor(item.severity)}`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex-1">
                  <div className="font-medium mb-1.5">
                    <span
                      className={
                        item.severity === "INFO"
                          ? "text-blue-700"
                          : item.severity === "WARNING"
                            ? "text-amber-700"
                            : "text-red-700"
                      }
                    >
                      [{item.severity}] {changeTypeLabel(item._changeType, item.diff_type)}
                    </span>
                  </div>
                  {item.field_path && (
                    <div className="font-mono text-2xs text-slate-600 mb-2">{item.field_path}</div>
                  )}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
                    {item.version_a_value !== undefined && (
                      <div>
                        <span className="opacity-70">Version A:</span>
                        <pre className="mt-0.5 whitespace-pre-wrap break-all bg-slate-50 p-2 rounded">
                          {formatValue(item.version_a_value)}
                        </pre>
                      </div>
                    )}
                    {item.version_b_value !== undefined && (
                      <div>
                        <span className="opacity-70">Version B:</span>
                        <pre className="mt-0.5 whitespace-pre-wrap break-all bg-slate-50 p-2 rounded">
                          {formatValue(item.version_b_value)}
                        </pre>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
