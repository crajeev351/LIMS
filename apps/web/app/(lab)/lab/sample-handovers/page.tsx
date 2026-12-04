"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Boxes, Clock, History, Plus, RefreshCw, User, XCircle } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { useSchedulingMetadata } from "@/hooks/useSchedulingMetadata";
import { api } from "@/services/api";

interface SampleHandoverRow {
  id: string;
  sample_id: string;
  sample_number?: string;
  job_card_id: string;
  job_card_number?: string;
  handed_over_by_id?: string;
  handed_over_by_user_id?: string;
  handed_over_by_name?: string;
  handed_over_by_user_name?: string;
  handed_over_to_id?: string;
  received_by_user_id?: string;
  handed_over_to_name?: string;
  received_by_user_name?: string;
  handover_date?: string;
  handover_timestamp?: string;
  current_custody_status?: string;
  is_acknowledged?: boolean;
  condition_at_handover?: string;
  sample_condition_at_handover?: string;
  quantity_handed_over?: number;
  unit_of_measure?: string | null;
  discrepancy_reason_id?: string | null;
  discrepancy_reason_code?: string | null;
  discrepancy_reason_title?: string | null;
  discrepancy_notes?: string | null;
  remarks?: string | null;
  acknowledged_at?: string | null;
  returned_at?: string | null;
  storage_location?: string | null;
  created_at: string;
}

interface CustodyHistoryItem {
  id: string;
  from_status: string;
  to_status: string;
  actor_user_id: string;
  actor_name?: string;
  timestamp: string;
  location?: string | null;
  notes?: string | null;
}

export default function SampleHandoverPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getStateMeta, getReasonsByCategory, isLoading: isMetaLoading } = useSchedulingMetadata();

  const [handovers, setHandovers] = useState<SampleHandoverRow[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [isLoading, setIsLoading] = useState(true);

  // New Handover Modal
  const [isNewModalOpen, setIsNewModalOpen] = useState(false);
  const [jobCards, setJobCards] = useState<any[]>([]);
  const [cardSamples, setCardSamples] = useState<any[]>([]);
  const [technicians, setTechnicians] = useState<any[]>([]);
  const [selectedJobCardId, setSelectedJobCardId] = useState("");
  const [selectedSampleId, setSelectedSampleId] = useState("");
  const [selectedTechId, setSelectedTechId] = useState("");
  const [hasDiscrepancy, setHasDiscrepancy] = useState(false);
  const [discrepancyReasonId, setDiscrepancyReasonId] = useState("");
  const [discrepancyNotes, setDiscrepancyNotes] = useState("");
  const [isSubmittingHandover, setIsSubmittingHandover] = useState(false);

  // Return / Final Disposition Modal
  const [activeHandover, setActiveHandover] = useState<SampleHandoverRow | null>(null);
  const [isReturnModalOpen, setIsReturnModalOpen] = useState(false);
  const [dispositionType, setDispositionType] = useState("RETURNED_TO_STORAGE");
  const [returnLocation, setReturnLocation] = useState("");
  const [returnNotes, setReturnNotes] = useState("");
  const [isSubmittingReturn, setIsSubmittingReturn] = useState(false);

  // Custody Timeline Drawer
  const [isTimelineOpen, setIsTimelineOpen] = useState(false);
  const [timelineItems, setTimelineItems] = useState<CustodyHistoryItem[]>([]);
  const [timelineSampleNumber, setTimelineSampleNumber] = useState("");
  const [isLoadingTimeline, setIsLoadingTimeline] = useState(false);

  const discrepancyReasons = getReasonsByCategory("DISCREPANCY");

  const loadData = async () => {
    try {
      setIsLoading(true);
      const params = new URLSearchParams();
      params.set("limit", String(pageSize));
      params.set("offset", String((page - 1) * pageSize));

      const res = (await api.get(`/api/v1/lab/sample-handovers?${params.toString()}`)) as any;
      if (res?.items) {
        setHandovers(res.items);
        setTotalCount(res.total || res.items.length);
      } else if (Array.isArray(res)) {
        setHandovers(res);
        setTotalCount(res.length);
      } else {
        setHandovers([]);
        setTotalCount(0);
      }
    } catch (err: any) {
      toastError(err.message || "Failed to load sample custody handovers.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [page, pageSize]);

  const openNewHandoverModal = async () => {
    try {
      const [cardsRes, usersRes] = await Promise.all([
        api.get("/api/v1/lab/job-cards?limit=50") as Promise<any>,
        api.get("/api/v1/lab/users?limit=100") as Promise<any>,
      ]);
      setJobCards(cardsRes?.items || cardsRes || []);
      const userList =
        usersRes?.users || usersRes?.items || (Array.isArray(usersRes) ? usersRes : []);
      const mappedTechs = userList.map((u: any) => ({
        id: u.user_id || u.id,
        full_name: u.full_name || u.email,
        email: u.email,
        designation: u.designation,
      }));
      setTechnicians(mappedTechs);
      setIsNewModalOpen(true);
    } catch (err: any) {
      toastError(err.message || "Failed to load active job cards.");
    }
  };

  const handleJobCardSelect = async (cardId: string) => {
    setSelectedJobCardId(cardId);
    if (!cardId) {
      setCardSamples([]);
      return;
    }
    try {
      const cardDetail = (await api.get(`/api/v1/lab/job-cards/${cardId}`)) as any;
      setCardSamples(cardDetail.items || []);
      if (cardDetail.technician_id) {
        setSelectedTechId(cardDetail.technician_id);
      }
    } catch (err: any) {
      toastError(err.message || "Failed to retrieve samples for selected job card.");
    }
  };

  const handleCreateHandover = async () => {
    if (!selectedJobCardId || !selectedSampleId || !selectedTechId) {
      toastError("Please select Job Card, Sample, and Recipient Technician.");
      return;
    }
    try {
      setIsSubmittingHandover(true);
      await api.post("/api/v1/lab/sample-handovers", {
        job_card_id: selectedJobCardId,
        sample_id: selectedSampleId,
        received_by_user_id: selectedTechId,
        handed_over_to_id: selectedTechId,
        quantity_handed_over: 1,
        sample_condition: hasDiscrepancy ? "DAMAGED_SUSPECT" : "GOOD",
        condition_at_handover: hasDiscrepancy ? "SUSPECT" : "INTACT",
        discrepancy_reason_id: hasDiscrepancy ? discrepancyReasonId || null : null,
        discrepancy_notes: hasDiscrepancy ? discrepancyNotes : null,
        remarks: hasDiscrepancy ? discrepancyNotes : "Physical specimen handed over to analyst",
      });

      toastSuccess("Sample handed over to technician successfully.");
      setIsNewModalOpen(false);
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to create sample handover.");
    } finally {
      setIsSubmittingHandover(false);
    }
  };

  const handleAcknowledgeCustody = async (handoverId: string) => {
    try {
      await api.post(`/api/v1/lab/sample-handovers/${handoverId}/acknowledge`);
      toastSuccess("Sample custody accepted by technician.");
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to acknowledge custody.");
    }
  };

  const handleReturnSample = async () => {
    if (!activeHandover) return;
    try {
      setIsSubmittingReturn(true);
      await api.post(`/api/v1/lab/sample-handovers/${activeHandover.id}/return`, {
        disposition: dispositionType,
        storage_location: dispositionType === "RETURNED_TO_STORAGE" ? returnLocation : null,
        remarks: returnNotes,
      });

      toastSuccess(`Sample disposition updated to ${dispositionType}`);
      setIsReturnModalOpen(false);
      setActiveHandover(null);
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to return sample.");
    } finally {
      setIsSubmittingReturn(false);
    }
  };

  const openCustodyTimeline = async (sampleId: string, sampleNum: string) => {
    try {
      setTimelineSampleNumber(sampleNum);
      setIsTimelineOpen(true);
      setIsLoadingTimeline(true);
      const res = (await api
        .get(`/api/v1/lab/sample-handovers/samples/${sampleId}/timeline`)
        .catch(() => api.get(`/api/v1/lab/sample-handovers/custody-history/${sampleId}`))) as any;
      setTimelineItems(res?.history || res || []);
    } catch (err: any) {
      toastError(err.message || "Failed to load custody audit timeline.");
    } finally {
      setIsLoadingTimeline(false);
    }
  };

  const columns: Column<SampleHandoverRow>[] = [
    {
      header: "Sample Reference",
      key: "sample_number",
      render: (row: SampleHandoverRow) => (
        <button
          onClick={() =>
            openCustodyTimeline(row.sample_id, row.sample_number || row.sample_id.slice(0, 8))
          }
          className="font-medium text-blue-600 dark:text-blue-400 hover:underline flex items-center gap-1.5"
        >
          <Boxes className="w-4 h-4 text-slate-400" />
          <span>{row.sample_number || row.sample_id.slice(0, 8)}</span>
        </button>
      ),
    },
    {
      header: "Job Card Number",
      key: "job_card_number",
      render: (row: SampleHandoverRow) => (
        <Link
          href={`/lab/job-cards/${row.job_card_id}`}
          className="text-xs font-mono text-slate-700 dark:text-slate-300 hover:underline"
        >
          {row.job_card_number || row.job_card_id.slice(0, 8)}
        </Link>
      ),
    },
    {
      header: "Custodian Analyst",
      key: "handed_over_to_name",
      render: (row: SampleHandoverRow) =>
        row.handed_over_to_name || row.received_by_user_name || "Assigned Technician",
    },
    {
      header: "Condition",
      key: "condition_at_handover",
      render: (row: SampleHandoverRow) => {
        const cond = row.condition_at_handover || row.sample_condition_at_handover || "INTACT";
        return (
          <span
            className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
              cond.toUpperCase().includes("SUSPECT") || cond.toUpperCase().includes("DAMAGED")
                ? "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
            }`}
          >
            {cond}
          </span>
        );
      },
    },
    {
      header: "Custody Status",
      key: "current_custody_status",
      render: (row: SampleHandoverRow) => {
        const status =
          row.current_custody_status || (row.is_acknowledged ? "WITH_TECHNICIAN" : "HANDED_OVER");
        const meta = getStateMeta("SAMPLE_CUSTODY", status);
        const color = meta?.color_code || "#64748b";
        return (
          <span
            className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold"
            style={{
              backgroundColor: `${color}1A`,
              color: color,
              border: `1px solid ${color}40`,
            }}
          >
            {meta?.display_name || status}
          </span>
        );
      },
    },
    {
      header: "Actions",
      key: "id",
      render: (row: SampleHandoverRow) => {
        const status =
          row.current_custody_status || (row.is_acknowledged ? "WITH_TECHNICIAN" : "HANDED_OVER");
        return (
          <div className="flex items-center gap-2">
            {status === "HANDED_OVER" && (
              <button
                onClick={() => handleAcknowledgeCustody(row.id)}
                className="px-2.5 py-1 text-xs font-medium rounded bg-emerald-50 hover:bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300"
              >
                Accept Custody
              </button>
            )}

            {status === "WITH_TECHNICIAN" && (
              <button
                onClick={() => {
                  setActiveHandover(row);
                  setIsReturnModalOpen(true);
                }}
                className="px-2.5 py-1 text-xs font-medium rounded bg-blue-50 hover:bg-blue-100 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300"
              >
                Return / Dispose
              </button>
            )}

            <button
              onClick={() =>
                openCustodyTimeline(row.sample_id, row.sample_number || row.sample_id.slice(0, 8))
              }
              className="p-1 rounded text-slate-400 hover:text-slate-600 hover:bg-slate-100 dark:hover:bg-slate-800"
              title="View Audit Chain of Custody"
            >
              <History className="w-4 h-4" />
            </button>
          </div>
        );
      },
    },
  ];

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Lab Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
                Sample Handover & Chain of Custody
              </h1>
              <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                Storekeeper handover, analyst physical receipt, post-test returns, and immutable
                ISO/IEC 17025 custody logs.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={loadData}
                disabled={isLoading}
                className="inline-flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 text-slate-700 dark:text-slate-200"
              >
                <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
                <span>Refresh</span>
              </button>
              <button
                onClick={openNewHandoverModal}
                className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-sm transition-colors"
              >
                <Plus className="w-4 h-4" />
                <span>Handover Sample</span>
              </button>
            </div>
          </div>

          {/* Table */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 shadow-sm">
            <DataTable
              columns={columns}
              data={handovers}
              isLoading={isLoading || isMetaLoading}
              currentPage={page}
              totalPages={Math.ceil(totalCount / pageSize) || 1}
              pageSize={pageSize}
              totalItems={totalCount}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No sample handovers found"
              emptyDescription="No active sample custody handovers registered."
            />
          </div>

          {/* New Handover Modal */}
          {isNewModalOpen && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <div className="bg-white dark:bg-slate-900 rounded-xl max-w-md w-full p-6 shadow-xl border border-slate-200 dark:border-slate-800 space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                    Storekeeper Sample Handover
                  </h3>
                  <button
                    onClick={() => setIsNewModalOpen(false)}
                    className="text-slate-400 hover:text-slate-600"
                  >
                    <XCircle className="w-5 h-5" />
                  </button>
                </div>

                <div className="space-y-3 text-xs">
                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Active Job Card *
                    </label>
                    <select
                      value={selectedJobCardId}
                      onChange={(e) => handleJobCardSelect(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    >
                      <option value="">-- Select Job Card --</option>
                      {jobCards.map((jc) => (
                        <option key={jc.id} value={jc.id}>
                          {jc.job_card_number} ({jc.scheduled_date})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Sample Specimen on Card *
                    </label>
                    <select
                      value={selectedSampleId}
                      onChange={(e) => setSelectedSampleId(e.target.value)}
                      disabled={!selectedJobCardId || cardSamples.length === 0}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white disabled:opacity-50"
                    >
                      <option value="">-- Select Sample --</option>
                      {cardSamples.map((s) => (
                        <option key={s.sample_id} value={s.sample_id}>
                          {s.sample_number || `Sample #${s.sample_id.slice(0, 8)}`} • {s.test_name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Recipient Analyst *
                    </label>
                    <select
                      value={selectedTechId}
                      onChange={(e) => setSelectedTechId(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    >
                      <option value="">-- Select Analyst --</option>
                      {technicians.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.full_name || t.email}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="pt-2 border-t border-slate-200 dark:border-slate-800 space-y-2">
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="hasDisc"
                        checked={hasDiscrepancy}
                        onChange={(e) => setHasDiscrepancy(e.target.checked)}
                        className="rounded border-slate-300 text-amber-600 focus:ring-amber-500 h-4 w-4"
                      />
                      <label
                        htmlFor="hasDisc"
                        className="font-medium text-slate-700 dark:text-slate-300"
                      >
                        Discrepancy / Damaged condition at handover
                      </label>
                    </div>

                    {hasDiscrepancy && (
                      <div className="space-y-2 pl-6 pt-1">
                        <div>
                          <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                            Discrepancy Reason *
                          </label>
                          <select
                            value={discrepancyReasonId}
                            onChange={(e) => setDiscrepancyReasonId(e.target.value)}
                            className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                          >
                            <option value="">-- Select Discrepancy Reason --</option>
                            {discrepancyReasons.map((r) => (
                              <option key={r.id} value={r.id}>
                                {r.title} ({r.code})
                              </option>
                            ))}
                          </select>
                        </div>

                        <div>
                          <label className="block font-medium text-slate-600 dark:text-slate-400 mb-1">
                            Discrepancy Notes
                          </label>
                          <input
                            type="text"
                            value={discrepancyNotes}
                            onChange={(e) => setDiscrepancyNotes(e.target.value)}
                            placeholder="Detail package breach, leak, or seal issues..."
                            className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                          />
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-200 dark:border-slate-800">
                  <button
                    onClick={() => setIsNewModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleCreateHandover}
                    disabled={isSubmittingHandover}
                    className="px-4 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg disabled:opacity-50"
                  >
                    {isSubmittingHandover ? "Dispatching..." : "Dispatch Handover"}
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Return / Disposition Modal */}
          {isReturnModalOpen && activeHandover && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <div className="bg-white dark:bg-slate-900 rounded-xl max-w-md w-full p-6 shadow-xl border border-slate-200 dark:border-slate-800 space-y-4">
                <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                  Sample Return & Custody Disposition
                </h3>
                <p className="text-xs text-slate-500">
                  Update physical disposition for sample{" "}
                  <span className="font-semibold text-slate-700 dark:text-slate-300">
                    {activeHandover.sample_number}
                  </span>
                  .
                </p>

                <div className="space-y-3 text-xs">
                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Target Disposition *
                    </label>
                    <select
                      value={dispositionType}
                      onChange={(e) => setDispositionType(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    >
                      <option value="RETURNED_TO_STORAGE">Returned to Storage</option>
                      <option value="CONSUMED">Consumed in Testing</option>
                      <option value="RETAINED">Retained for Counter-Check</option>
                      <option value="DISPOSED">Authorized Disposal</option>
                      <option value="OTHER">Other Disposition</option>
                    </select>
                  </div>

                  {dispositionType === "RETURNED_TO_STORAGE" && (
                    <div>
                      <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                        Storage Rack / Bin *
                      </label>
                      <input
                        type="text"
                        value={returnLocation}
                        onChange={(e) => setReturnLocation(e.target.value)}
                        placeholder="e.g. Cold Room Rack 4, Bin B-12"
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      />
                    </div>
                  )}

                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Remarks
                    </label>
                    <textarea
                      rows={2}
                      value={returnNotes}
                      onChange={(e) => setReturnNotes(e.target.value)}
                      placeholder="Enter post-test observations or condition comments..."
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    onClick={() => setIsReturnModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleReturnSample}
                    disabled={isSubmittingReturn}
                    className="px-4 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg disabled:opacity-50"
                  >
                    {isSubmittingReturn ? "Saving..." : "Record Disposition"}
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Custody Timeline Drawer */}
          {isTimelineOpen && (
            <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
              <div className="bg-white dark:bg-slate-900 w-full max-w-md h-full shadow-2xl p-6 overflow-y-auto space-y-6">
                <div className="flex items-center justify-between pb-4 border-b border-slate-200 dark:border-slate-800">
                  <div className="flex items-center gap-2">
                    <History className="w-5 h-5 text-blue-600" />
                    <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                      Chain of Custody Audit Log
                    </h3>
                  </div>
                  <button
                    onClick={() => setIsTimelineOpen(false)}
                    className="text-slate-400 hover:text-slate-600"
                  >
                    <XCircle className="w-5 h-5" />
                  </button>
                </div>

                <div className="text-xs text-slate-500">
                  Immutable chronological physical custody trail for sample:{" "}
                  <span className="font-bold text-slate-900 dark:text-white">
                    {timelineSampleNumber}
                  </span>
                  .
                </div>

                {isLoadingTimeline ? (
                  <div className="flex justify-center py-12">
                    <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-blue-600" />
                  </div>
                ) : timelineItems.length === 0 ? (
                  <div className="text-center py-12 text-slate-400 text-xs">
                    No custody transitions logged for this specimen yet.
                  </div>
                ) : (
                  <div className="space-y-4 relative before:absolute before:left-3 before:top-2 before:bottom-2 before:w-0.5 before:bg-slate-200 dark:before:bg-slate-800">
                    {timelineItems.map((item, idx) => (
                      <div key={idx} className="relative pl-8 space-y-1">
                        <div className="absolute left-1.5 top-1.5 w-3.5 h-3.5 rounded-full bg-blue-600 border-2 border-white dark:border-slate-900" />
                        <div className="text-xs font-semibold text-slate-900 dark:text-white">
                          {item.from_status} → {item.to_status}
                        </div>
                        <div className="text-[11px] text-slate-500 flex items-center gap-1.5">
                          <Clock className="w-3 h-3" />
                          <span>{new Date(item.timestamp).toLocaleString()}</span>
                        </div>
                        {item.actor_name && (
                          <div className="text-[11px] text-slate-600 dark:text-slate-400 flex items-center gap-1">
                            <User className="w-3 h-3 text-slate-400" />
                            <span>Actor: {item.actor_name}</span>
                          </div>
                        )}
                        {item.location && (
                          <div className="text-[11px] text-slate-600 dark:text-slate-400">
                            Location: {item.location}
                          </div>
                        )}
                        {item.notes && (
                          <div className="text-[11px] text-slate-500 bg-slate-50 dark:bg-slate-800/50 p-2 rounded border border-slate-200 dark:border-slate-800 mt-1">
                            {item.notes}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
