"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, ClipboardList, Filter, RefreshCw, RotateCcw, Unlock } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface ReviewQueueItem {
  datasheet_id: string;
  test_record_id: string;
  test_id_number: string;
  template_name: string;
  version_number: number;
  status: string;
  submitted_by_user_id: string;
  submitted_by_email?: string | null;
  submitted_at: string;
  requires_supervisor_approval: boolean;
}

interface ReviewQueueResponse {
  items: ReviewQueueItem[];
  total_count: number;
  page: number;
  page_size: number;
}

export default function ReviewQueueHandoffPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getStateMeta, getReasonsByCategory } = useTestingMetadata();

  const [queueData, setQueueData] = useState<ReviewQueueResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [filterText, setFilterText] = useState("");

  // Return Modal State
  const [showReturnModal, setShowReturnModal] = useState(false);
  const [activeDatasheetId, setActiveDatasheetId] = useState<string | null>(null);
  const [returnReasonId, setReturnReasonId] = useState("");
  const [returnRemarks, setReturnRemarks] = useState("");
  const [isSubmittingReturn, setIsSubmittingReturn] = useState(false);

  // Reopen Modal State
  const [showReopenModal, setShowReopenModal] = useState(false);
  const [reopenReasonId, setReopenReasonId] = useState("");
  const [reopenRemarks, setReopenRemarks] = useState("");
  const [isSubmittingReopen, setIsSubmittingReopen] = useState(false);

  const returnReasons = getReasonsByCategory("RETURN");
  const reopenReasons = getReasonsByCategory("REOPEN");

  const loadQueue = async () => {
    try {
      setIsLoading(true);
      const res = (await api.get(
        "/api/v1/lab/datasheets/module8/review-queue?page=1&page_size=50"
      )) as ReviewQueueResponse;
      setQueueData(res);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load review queue");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadQueue();
  }, []);

  const handleReturn = async () => {
    if (!activeDatasheetId || !returnReasonId || !returnRemarks) {
      toastError("Please select a reason and provide feedback for correction");
      return;
    }
    try {
      setIsSubmittingReturn(true);
      await api.post(`/api/v1/lab/datasheets/${activeDatasheetId}/return`, {
        reason_id: returnReasonId,
        remarks: returnRemarks,
      });
      toastSuccess("Datasheet returned to technician workbench for correction");
      setShowReturnModal(false);
      setReturnRemarks("");
      setActiveDatasheetId(null);
      loadQueue();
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
      toastSuccess("Datasheet reopened and unlocked for revision");
      setShowReopenModal(false);
      setReopenRemarks("");
      setActiveDatasheetId(null);
      loadQueue();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to reopen datasheet");
    } finally {
      setIsSubmittingReopen(false);
    }
  };

  const filteredItems = (queueData?.items || []).filter((item) =>
    filterText
      ? item.test_id_number.toLowerCase().includes(filterText.toLowerCase()) ||
        item.template_name.toLowerCase().includes(filterText.toLowerCase()) ||
        (item.submitted_by_email &&
          item.submitted_by_email.toLowerCase().includes(filterText.toLowerCase()))
      : true
  );

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-[#EDF0F3] pb-4">
            <div>
              <div className="flex items-center gap-3">
                <ClipboardList className="w-6 h-6 text-[#003EED]" />
                <h1 className="text-xl font-bold text-[#1A202C] tracking-tight">
                  Technical Review Queue (Module 8 Integration)
                </h1>
              </div>
              <p className="text-xs text-[#718096] mt-0.5">
                Submitted technician datasheets awaiting technical verification and sign-off.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadQueue}
                disabled={isLoading}
                className="px-3 py-1.5 text-xs font-medium border border-[#EDF0F3] rounded-lg text-[#4A5568] hover:bg-[#F8FAFC] flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
                Refresh Queue
              </button>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="flex items-center gap-3 bg-white border border-[#EDF0F3] p-3 rounded-xl">
            <Filter className="w-4 h-4 text-[#718096]" />
            <input
              type="text"
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              placeholder="Filter by Test ID, Template Name, or Technician Email..."
              className="w-full text-xs border-none focus:ring-0 text-[#1A202C] placeholder-[#718096]"
            />
          </div>

          {/* Queue Table */}
          <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-bold text-[#718096] uppercase tracking-wider">
                Submitted Datasheets ({filteredItems.length})
              </h2>
            </div>

            {filteredItems.length > 0 ? (
              <div className="overflow-x-auto border border-[#EDF0F3] rounded-lg">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-[#F8FAFC] border-b border-[#EDF0F3] text-[#718096] font-semibold">
                      <th className="p-3">Test Identifier</th>
                      <th className="p-3">Template & Version</th>
                      <th className="p-3">Submitted By</th>
                      <th className="p-3">Submission Timestamp</th>
                      <th className="p-3">Supervisor Approval?</th>
                      <th className="p-3 text-right">Review Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EDF0F3]">
                    {filteredItems.map((item) => {
                      const statusMeta = getStateMeta(item.status, "DATASHEET");
                      return (
                        <tr key={item.datasheet_id} className="hover:bg-[#F8FAFC]/50">
                          <td className="p-3">
                            <span className="font-mono font-bold text-[#1A202C] block">
                              {item.test_id_number}
                            </span>
                            <span
                              className="inline-flex px-2 py-0.5 rounded text-3xs font-semibold mt-0.5"
                              style={{
                                backgroundColor: `${statusMeta.colorCode}15`,
                                color: statusMeta.colorCode,
                              }}
                            >
                              {statusMeta.displayName}
                            </span>
                          </td>
                          <td className="p-3">
                            <span className="font-semibold text-[#1A202C] block">
                              {item.template_name}
                            </span>
                            <span className="text-3xs text-[#718096]">
                              Revision Snapshot v{item.version_number}
                            </span>
                          </td>
                          <td className="p-3 text-[#4A5568]">
                            <span className="block font-medium">
                              {item.submitted_by_email || "Technician"}
                            </span>
                            <span className="text-3xs font-mono text-[#718096]">
                              ID:{" "}
                              {item.submitted_by_user_id
                                ? item.submitted_by_user_id.slice(0, 8)
                                : "N/A"}
                            </span>
                          </td>
                          <td className="p-3 text-[#4A5568]">
                            {item.submitted_at
                              ? new Date(item.submitted_at).toLocaleString()
                              : "N/A"}
                          </td>
                          <td className="p-3">
                            {item.requires_supervisor_approval ? (
                              <span className="inline-flex items-center gap-1 text-2xs font-bold text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
                                Required
                              </span>
                            ) : (
                              <span className="text-3xs text-[#718096]">Standard</span>
                            )}
                          </td>
                          <td className="p-3 text-right">
                            <div className="flex items-center justify-end gap-1.5">
                              <button
                                type="button"
                                onClick={() => {
                                  setActiveDatasheetId(item.datasheet_id);
                                  setShowReturnModal(true);
                                }}
                                className="px-2.5 py-1 text-2xs font-semibold bg-amber-50 text-amber-700 border border-amber-200 rounded hover:bg-amber-100 flex items-center gap-1"
                              >
                                <RotateCcw className="w-3 h-3" />
                                Return
                              </button>

                              <button
                                type="button"
                                onClick={() => {
                                  setActiveDatasheetId(item.datasheet_id);
                                  setShowReopenModal(true);
                                }}
                                className="px-2.5 py-1 text-2xs font-semibold bg-blue-50 text-blue-700 border border-blue-200 rounded hover:bg-blue-100 flex items-center gap-1"
                              >
                                <Unlock className="w-3 h-3" />
                                Reopen
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-8 text-center border-2 border-dashed border-[#EDF0F3] rounded-xl space-y-2">
                <CheckCircle2 className="w-8 h-8 mx-auto text-emerald-500" />
                <p className="text-xs text-[#718096]">
                  Review queue is clear. No submitted datasheets pending review.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Return for Correction Modal */}
        {showReturnModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#D97706]">
                <RotateCcw className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">
                  Return Datasheet for Correction
                </h3>
              </div>
              <p className="text-xs text-[#718096]">
                Returning the datasheet unlocks it, increments the revision count, and directs the
                technician to correct observations.
              </p>

              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Return Reason <span className="text-red-500">*</span>
                  </label>
                  <select
                    value={returnReasonId}
                    onChange={(e) => setReturnReasonId(e.target.value)}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  >
                    <option value="">Select reason from catalogue...</option>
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
                    placeholder="Provide detailed guidance on parameters requiring re-measurement..."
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
                  {isSubmittingReturn ? "Returning..." : "Return for Correction"}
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
                  className="px-4 py-2 text-xs font-semibold bg-[#003EED] text-white rounded-lg hover:bg-[#002DB3]"
                >
                  {isSubmittingReopen ? "Reopening..." : "Authorize Reopening"}
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
