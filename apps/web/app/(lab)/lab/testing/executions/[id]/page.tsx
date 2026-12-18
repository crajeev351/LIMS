"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertOctagon,
  AlertTriangle,
  ArrowLeft,
  Camera,
  CheckCircle2,
  Clock,
  Cpu,
  FileSpreadsheet,
  History,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  Repeat,
  Sigma,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabRoleCategory, labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface TestExecutionEvent {
  id: string;
  from_status?: string | null;
  to_status: string;
  event_type: string;
  reason_text?: string | null;
  created_at: string;
}

interface TestExecutionDetail {
  id: string;
  test_record_id: string;
  job_card_id: string;
  technician_id: string;
  status: string;
  started_at?: string | null;
  paused_at?: string | null;
  completed_at?: string | null;
  total_pause_duration_minutes: number;
  remarks?: string | null;
  events?: TestExecutionEvent[];
  datasheet_id?: string | null;
}

export default function TestExecutionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getStateMeta, getReasonsByCategory } = useTestingMetadata();

  const [execution, setExecution] = useState<TestExecutionDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Pause Modal State
  const [showPauseModal, setShowPauseModal] = useState(false);
  const [pauseReasonId, setPauseReasonId] = useState("");
  const [pauseRemarks, setPauseRemarks] = useState("");
  const [isSubmittingPause, setIsSubmittingPause] = useState(false);

  // Resume Modal State
  const [showResumeModal, setShowResumeModal] = useState(false);
  const [resumeRemarks, setResumeRemarks] = useState("");
  const [isSubmittingResume, setIsSubmittingResume] = useState(false);

  // Complete Modal State
  const [showCompleteModal, setShowCompleteModal] = useState(false);
  const [completeRemarks, setCompleteRemarks] = useState("");
  const [isSubmittingComplete, setIsSubmittingComplete] = useState(false);

  // Issue/Hold Modal State
  const [showHoldModal, setShowHoldModal] = useState(false);
  const [holdReasonId, setHoldReasonId] = useState("");
  const [holdRemarks, setHoldRemarks] = useState("");
  const [isSubmittingHold, setIsSubmittingHold] = useState(false);

  const pauseReasons = getReasonsByCategory("PAUSE");
  const holdReasons = getReasonsByCategory("HOLD");

  const loadExecution = async () => {
    try {
      setIsLoading(true);
      const res = (await api.get(`/api/v1/lab/executions/${id}`)) as TestExecutionDetail;
      setExecution(res);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load execution details");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadExecution();
  }, [id]);

  const handlePause = async () => {
    if (!pauseReasonId) {
      toastError("Please select a valid pause reason");
      return;
    }
    try {
      setIsSubmittingPause(true);
      await api.post(`/api/v1/lab/executions/${id}/pause`, {
        reason_id: pauseReasonId,
        remarks: pauseRemarks || undefined,
      });
      toastSuccess("Test execution paused");
      setShowPauseModal(false);
      setPauseRemarks("");
      loadExecution();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to pause execution");
    } finally {
      setIsSubmittingPause(false);
    }
  };

  const handleResume = async () => {
    try {
      setIsSubmittingResume(true);
      await api.post(`/api/v1/lab/executions/${id}/resume`, {
        remarks: resumeRemarks || undefined,
      });
      toastSuccess("Test execution resumed");
      setShowResumeModal(false);
      setResumeRemarks("");
      loadExecution();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to resume execution");
    } finally {
      setIsSubmittingResume(false);
    }
  };

  const handleComplete = async () => {
    try {
      setIsSubmittingComplete(true);
      await api.post(`/api/v1/lab/executions/${id}/complete`, {
        remarks: completeRemarks || undefined,
      });
      toastSuccess("Test execution completed");
      setShowCompleteModal(false);
      setCompleteRemarks("");
      loadExecution();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to complete execution");
    } finally {
      setIsSubmittingComplete(false);
    }
  };

  const handleHold = async () => {
    if (!holdReasonId) {
      toastError("Please select a hold reason");
      return;
    }
    try {
      setIsSubmittingHold(true);
      await api.post(`/api/v1/lab/executions/${id}/raise-issue`, {
        reason_id: holdReasonId,
        remarks: holdRemarks,
      });
      toastSuccess("Execution placed on hold");
      setShowHoldModal(false);
      setHoldRemarks("");
      loadExecution();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to place on hold");
    } finally {
      setIsSubmittingHold(false);
    }
  };

  const statusMeta = getStateMeta(execution?.status || "PENDING", "TEST_EXECUTION");
  const isManagerViewOnly = getLabRoleCategory(user?.role, user?.roleName) === "MANAGER";

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Technician"}
        userEmail={user?.email || ""}
        userRole={user?.role || "Staff"}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header & Back Action */}
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-[#EDF0F3] pb-4">
            <div className="flex items-center gap-3">
              <Link
                href={isManagerViewOnly ? "/lab/testing/review-queue" : "/lab/testing"}
                className="p-2 rounded-lg border border-[#EDF0F3] hover:bg-[#F8FAFC] transition-colors"
                title={
                  isManagerViewOnly
                    ? "Back to Datasheet Review Portal"
                    : "Back to Testing Execution Workbench"
                }
              >
                <ArrowLeft className="w-5 h-5 text-[#4A5568]" />
              </Link>
              <div>
                <div className="flex items-center gap-3">
                  <h1 className="text-xl font-bold text-[#1A202C] tracking-tight">
                    Execution #{id?.slice(0, 8)}
                  </h1>
                  <span
                    className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold"
                    style={{
                      backgroundColor: `${statusMeta.colorCode}15`,
                      color: statusMeta.colorCode,
                      border: `1px solid ${statusMeta.colorCode}40`,
                    }}
                  >
                    {statusMeta.displayName}
                  </span>
                </div>
                <p className="text-xs text-[#718096] mt-0.5">
                  Job Card ID: {execution?.job_card_id} | Test Record ID:{" "}
                  {execution?.test_record_id}
                </p>
              </div>
            </div>

            {/* Action Bar */}
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadExecution}
                disabled={isLoading}
                className="px-3 py-1.5 text-xs font-medium border border-[#EDF0F3] rounded-lg text-[#4A5568] hover:bg-[#F8FAFC] flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>

              {!isManagerViewOnly && execution?.status === "IN_PROGRESS" && (
                <>
                  <button
                    type="button"
                    onClick={() => setShowPauseModal(true)}
                    className="px-3 py-1.5 text-xs font-semibold bg-[#F59E0B]/10 text-[#D97706] border border-[#F59E0B]/30 rounded-lg hover:bg-[#F59E0B]/20 flex items-center gap-1.5"
                  >
                    <PauseCircle className="w-3.5 h-3.5" />
                    Pause Test
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowHoldModal(true)}
                    className="px-3 py-1.5 text-xs font-semibold bg-[#EF4444]/10 text-[#DC2626] border border-[#EF4444]/30 rounded-lg hover:bg-[#EF4444]/20 flex items-center gap-1.5"
                  >
                    <AlertOctagon className="w-3.5 h-3.5" />
                    Put On Hold
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowCompleteModal(true)}
                    className="px-3 py-1.5 text-xs font-semibold bg-[#10B981] text-white rounded-lg hover:bg-[#059669] flex items-center gap-1.5 shadow-sm"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Complete Testing
                  </button>
                </>
              )}

              {!isManagerViewOnly && execution?.status === "PAUSED" && (
                <button
                  type="button"
                  onClick={() => setShowResumeModal(true)}
                  className="px-3 py-1.5 text-xs font-semibold bg-[#10B981] text-white rounded-lg hover:bg-[#059669] flex items-center gap-1.5 shadow-sm"
                >
                  <PlayCircle className="w-3.5 h-3.5" />
                  Resume Execution
                </button>
              )}

              {!isManagerViewOnly && execution?.status === "ON_HOLD" && (
                <button
                  type="button"
                  onClick={() => setShowResumeModal(true)}
                  className="px-3 py-1.5 text-xs font-semibold bg-[#003EED] text-white rounded-lg hover:bg-[#002DB3] flex items-center gap-1.5 shadow-sm"
                >
                  <PlayCircle className="w-3.5 h-3.5" />
                  Clear Hold & Resume
                </button>
              )}
            </div>
          </div>

          {/* Subnavigation Hub for Execution */}
          <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3">
            <Link
              href={`/lab/testing/executions/${id}/datasheet`}
              className="p-3 bg-white border border-[#EDF0F3] rounded-xl hover:border-[#003EED] hover:shadow-sm transition-all text-center group"
            >
              <FileSpreadsheet className="w-5 h-5 mx-auto text-[#003EED] mb-1.5 group-hover:scale-110 transition-transform" />
              <span className="text-xs font-bold text-[#1A202C] block">Datasheet</span>
              <span className="text-3xs text-[#718096]">Observations & Inputs</span>
            </Link>

            <Link
              href={`/lab/testing/executions/${id}/equipment`}
              className="p-3 bg-white border border-[#EDF0F3] rounded-xl hover:border-[#003EED] hover:shadow-sm transition-all text-center group"
            >
              <Cpu className="w-5 h-5 mx-auto text-[#7C3AED] mb-1.5 group-hover:scale-110 transition-transform" />
              <span className="text-xs font-bold text-[#1A202C] block">Equipment</span>
              <span className="text-3xs text-[#718096]">Instruments & Calibrations</span>
            </Link>

            <Link
              href={`/lab/testing/executions/${id}/attachments`}
              className="p-3 bg-white border border-[#EDF0F3] rounded-xl hover:border-[#003EED] hover:shadow-sm transition-all text-center group"
            >
              <Camera className="w-5 h-5 mx-auto text-[#0891B2] mb-1.5 group-hover:scale-110 transition-transform" />
              <span className="text-xs font-bold text-[#1A202C] block">Attachments</span>
              <span className="text-3xs text-[#718096]">Photos & S3 Evidence</span>
            </Link>

            <Link
              href={`/lab/testing/executions/${id}/deviations`}
              className="p-3 bg-white border border-[#EDF0F3] rounded-xl hover:border-[#003EED] hover:shadow-sm transition-all text-center group"
            >
              <AlertTriangle className="w-5 h-5 mx-auto text-[#D97706] mb-1.5 group-hover:scale-110 transition-transform" />
              <span className="text-xs font-bold text-[#1A202C] block">Deviations</span>
              <span className="text-3xs text-[#718096]">Method Exceptions</span>
            </Link>

            <Link
              href={`/lab/testing/executions/${id}/calculations`}
              className="p-3 bg-white border border-[#EDF0F3] rounded-xl hover:border-[#003EED] hover:shadow-sm transition-all text-center group"
            >
              <Sigma className="w-5 h-5 mx-auto text-[#059669] mb-1.5 group-hover:scale-110 transition-transform" />
              <span className="text-xs font-bold text-[#1A202C] block">Calculations</span>
              <span className="text-3xs text-[#718096]">Formula AST Inspector</span>
            </Link>

            <Link
              href={`/lab/testing/executions/${id}/retest`}
              className="p-3 bg-white border border-[#EDF0F3] rounded-xl hover:border-[#003EED] hover:shadow-sm transition-all text-center group"
            >
              <Repeat className="w-5 h-5 mx-auto text-[#DC2626] mb-1.5 group-hover:scale-110 transition-transform" />
              <span className="text-xs font-bold text-[#1A202C] block">Retest Hub</span>
              <span className="text-3xs text-[#718096]">Repeat & Resample</span>
            </Link>

            <Link
              href="/lab/testing/history"
              className="p-3 bg-white border border-[#EDF0F3] rounded-xl hover:border-[#003EED] hover:shadow-sm transition-all text-center group"
            >
              <History className="w-5 h-5 mx-auto text-[#4B5563] mb-1.5 group-hover:scale-110 transition-transform" />
              <span className="text-xs font-bold text-[#1A202C] block">Audit Log</span>
              <span className="text-3xs text-[#718096]">ISO 17025 Ledger</span>
            </Link>
          </div>

          {/* Details Overview Grid */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <h2 className="text-xs font-bold text-[#718096] uppercase tracking-wider">
                Execution Metadata
              </h2>
              <div className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-[#718096]">Execution ID:</span>
                  <span className="font-mono text-[#1A202C]">{execution?.id}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#718096]">Assigned Technician:</span>
                  <span className="font-mono text-[#1A202C]">{execution?.technician_id}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#718096]">Started At:</span>
                  <span className="text-[#1A202C]">
                    {execution?.started_at
                      ? new Date(execution.started_at).toLocaleString()
                      : "Not started"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#718096]">Total Pause Duration:</span>
                  <span className="text-[#1A202C]">
                    {execution?.total_pause_duration_minutes ?? 0} minutes
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#718096]">Completed At:</span>
                  <span className="text-[#1A202C]">
                    {execution?.completed_at
                      ? new Date(execution.completed_at).toLocaleString()
                      : "Pending completion"}
                  </span>
                </div>
              </div>
            </div>

            {/* Event Timeline */}
            <div className="md:col-span-2 bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs">
              <h2 className="text-xs font-bold text-[#718096] uppercase tracking-wider mb-4">
                Lifecycle Progression Trail
              </h2>
              {execution?.events && execution.events.length > 0 ? (
                <div className="space-y-3">
                  {execution.events.map((evt, idx) => {
                    const evtMeta = getStateMeta(evt.to_status, "TEST_EXECUTION");
                    return (
                      <div
                        key={evt.id || idx}
                        className="flex items-start gap-3 p-3 rounded-lg border border-[#EDF0F3] bg-[#F8FAFC]"
                      >
                        <Clock className="w-4 h-4 text-[#718096] mt-0.5 shrink-0" />
                        <div className="flex-1">
                          <div className="flex items-center justify-between">
                            <span className="text-xs font-bold text-[#1A202C]">
                              {evt.event_type} &rarr;{" "}
                              <span style={{ color: evtMeta.colorCode }}>
                                {evtMeta.displayName}
                              </span>
                            </span>
                            <span className="text-3xs text-[#718096]">
                              {new Date(evt.created_at).toLocaleString()}
                            </span>
                          </div>
                          {evt.reason_text && (
                            <p className="text-xs text-[#4A5568] mt-1 italic">
                              &ldquo;{evt.reason_text}&rdquo;
                            </p>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs text-[#718096]">No execution events logged yet.</p>
              )}
            </div>
          </div>
        </div>

        {/* Pause Modal */}
        {showPauseModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#D97706]">
                <PauseCircle className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">Pause Test Execution</h3>
              </div>
              <p className="text-xs text-[#718096]">
                Recording an interruption stops the timer and creates an ISO 17025 audit entry.
              </p>
              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Pause Reason <span className="text-red-500">*</span>
                  </label>
                  <select
                    value={pauseReasonId}
                    onChange={(e) => setPauseReasonId(e.target.value)}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C] focus:ring-1 focus:ring-[#003EED]"
                  >
                    <option value="">Select a reason from catalogue...</option>
                    {pauseReasons.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title} ({r.code})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Remarks / Observations
                  </label>
                  <textarea
                    rows={3}
                    value={pauseRemarks}
                    onChange={(e) => setPauseRemarks(e.target.value)}
                    placeholder="Provide additional details regarding the interruption..."
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C] focus:ring-1 focus:ring-[#003EED]"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowPauseModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handlePause}
                  disabled={isSubmittingPause}
                  className="px-4 py-2 text-xs font-semibold bg-[#D97706] text-white rounded-lg hover:bg-[#B45309]"
                >
                  {isSubmittingPause ? "Pausing..." : "Confirm Pause"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Resume Modal */}
        {showResumeModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#10B981]">
                <PlayCircle className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">Resume Test Execution</h3>
              </div>
              <p className="text-xs text-[#718096]">
                Restarting execution will calculate total elapsed pause time and resume the timer.
              </p>
              <div>
                <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                  Resumption Remarks
                </label>
                <textarea
                  rows={3}
                  value={resumeRemarks}
                  onChange={(e) => setResumeRemarks(e.target.value)}
                  placeholder="Note environmental readiness, instrument status..."
                  className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C] focus:ring-1 focus:ring-[#003EED]"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowResumeModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleResume}
                  disabled={isSubmittingResume}
                  className="px-4 py-2 text-xs font-semibold bg-[#10B981] text-white rounded-lg hover:bg-[#059669]"
                >
                  {isSubmittingResume ? "Resuming..." : "Resume Run"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Hold Modal */}
        {showHoldModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#EF4444]">
                <AlertOctagon className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">Put Execution On Hold</h3>
              </div>
              <p className="text-xs text-[#718096]">
                Placing an execution on hold indicates an impediment requiring supervisor or client
                action.
              </p>
              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Hold Reason <span className="text-red-500">*</span>
                  </label>
                  <select
                    value={holdReasonId}
                    onChange={(e) => setHoldReasonId(e.target.value)}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C] focus:ring-1 focus:ring-[#003EED]"
                  >
                    <option value="">Select hold reason from catalogue...</option>
                    {holdReasons.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title} ({r.code})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Detailed Explanation <span className="text-red-500">*</span>
                  </label>
                  <textarea
                    rows={3}
                    value={holdRemarks}
                    onChange={(e) => setHoldRemarks(e.target.value)}
                    placeholder="State specific issues, specimen defects, or missing calibration certificates..."
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C] focus:ring-1 focus:ring-[#003EED]"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowHoldModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleHold}
                  disabled={isSubmittingHold}
                  className="px-4 py-2 text-xs font-semibold bg-[#DC2626] text-white rounded-lg hover:bg-[#B91C1C]"
                >
                  {isSubmittingHold ? "Submitting..." : "Confirm Hold"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Complete Modal */}
        {showCompleteModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#10B981]">
                <CheckCircle2 className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">Complete Test Execution</h3>
              </div>
              <p className="text-xs text-[#718096]">
                Marking execution complete freezes the runtime stopwatch and prepares the datasheet
                for submission.
              </p>
              <div>
                <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                  Technician Closing Remarks
                </label>
                <textarea
                  rows={3}
                  value={completeRemarks}
                  onChange={(e) => setCompleteRemarks(e.target.value)}
                  placeholder="Confirm specimen consumption, post-test condition, or remarks..."
                  className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C] focus:ring-1 focus:ring-[#003EED]"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCompleteModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleComplete}
                  disabled={isSubmittingComplete}
                  className="px-4 py-2 text-xs font-semibold bg-[#10B981] text-white rounded-lg hover:bg-[#059669]"
                >
                  {isSubmittingComplete ? "Completing..." : "Complete Execution"}
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
