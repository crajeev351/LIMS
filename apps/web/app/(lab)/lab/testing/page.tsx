"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Clock,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  FlaskConical,
  PlayCircle,
  RefreshCw,
  RotateCcw,
  Search,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabRoleCategory, labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface ExecutionItem {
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
  test_id_number?: string | null;
  test_name?: string | null;
  sample_reference?: string | null;
  job_card_number?: string | null;
  datasheet_id?: string | null;
  datasheet_status?: string | null;
  return_remarks?: string | null;
  formula_name?: string | null;
  formula_expression?: string | null;
}

interface AssignedJobCard {
  id: string;
  job_card_number: string;
  scheduled_date: string;
  status: string;
  section_id: string;
  test_names?: string[];
  sample_references?: string[];
  items_count?: number;
}

interface DashboardSummary {
  assigned_count: number;
  in_progress_count: number;
  draft_datasheets_count: number;
  submitted_count: number;
  overdue_count: number;
  active_executions: ExecutionItem[];
  assigned_job_cards: AssignedJobCard[];
}

export default function TestingWorkbenchPage() {
  const { user, logout } = useLabAuth();
  const { error: toastError } = useToast();
  const { getStateMeta } = useTestingMetadata();

  const isTechnician = getLabRoleCategory(user?.role) === "TECHNICIAN";

  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [filterText, setFilterText] = useState("");

  const loadDashboard = async () => {
    try {
      setIsLoading(true);
      const data = (await api.get("/api/v1/lab/technician/dashboard")) as DashboardSummary;
      setSummary(data);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load workbench");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, []);

  const filteredExecutions = (summary?.active_executions ?? []).filter((ex) => {
    if (!filterText) return true;
    const q = filterText.toLowerCase();
    return (
      ex.id.toLowerCase().includes(q) ||
      ex.status.toLowerCase().includes(q) ||
      (ex.test_id_number || "").toLowerCase().includes(q) ||
      (ex.test_name || "").toLowerCase().includes(q) ||
      (ex.sample_reference || "").toLowerCase().includes(q) ||
      (ex.job_card_number || "").toLowerCase().includes(q)
    );
  });

  const returnedCount = (summary?.active_executions ?? []).filter(
    (ex) => ex.datasheet_status === "RETURNED_FOR_CORRECTION"
  ).length;

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Technician"}
        userEmail={user?.email || ""}
        userRole={user?.role || "Technician"}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-white p-6 rounded-xl border border-slate-200 shadow-sm">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="p-2 bg-blue-50 text-blue-700 rounded-lg">
                  <FlaskConical className="w-6 h-6" />
                </span>
                <div>
                  <h1 className="text-xl font-bold text-slate-900">Testing Execution Workbench</h1>
                  <p className="text-xs text-slate-500">
                    {isTechnician
                      ? "Your assigned job cards, formula-driven datasheets & manager rework alerts."
                      : "Daily test workload, real-time draft execution & sample tracking."}
                  </p>
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadDashboard}
                disabled={isLoading}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors shadow-sm"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${isLoading ? "animate-spin text-blue-600" : ""}`}
                />
                Refresh
              </button>
              {!isTechnician && (
                <Link
                  href="/lab/testing/review-queue"
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 transition-colors shadow-sm"
                >
                  <FileSpreadsheet className="w-3.5 h-3.5" />
                  Review Queue
                </Link>
              )}
            </div>
          </div>

          {returnedCount > 0 && (
            <div className="p-4 rounded-xl bg-amber-50 border border-amber-300 flex items-start gap-3">
              <RotateCcw className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
              <div className="text-xs text-amber-900">
                <span className="font-bold">
                  {returnedCount} test datasheet(s) returned by Technical Manager for re-testing.
                </span>{" "}
                Open the highlighted datasheet(s) below to inspect feedback, re-enter measurements,
                recalculate, and resubmit.
              </div>
            </div>
          )}

          {/* Metric KPI Cards */}
          <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
              <span className="text-xs font-medium text-slate-500">Assigned Job Cards</span>
              <div className="flex items-baseline justify-between mt-2">
                <span className="text-2xl font-bold text-slate-900">
                  {summary?.assigned_count ?? 0}
                </span>
                <span className="p-1.5 bg-blue-50 text-blue-600 rounded-md">
                  <FileSpreadsheet className="w-4 h-4" />
                </span>
              </div>
            </div>

            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
              <span className="text-xs font-medium text-slate-500">In-Progress Tests</span>
              <div className="flex items-baseline justify-between mt-2">
                <span className="text-2xl font-bold text-blue-600">
                  {summary?.in_progress_count ?? 0}
                </span>
                <span className="p-1.5 bg-blue-50 text-blue-600 rounded-md">
                  <PlayCircle className="w-4 h-4" />
                </span>
              </div>
            </div>

            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
              <span className="text-xs font-medium text-slate-500">Draft Datasheets</span>
              <div className="flex items-baseline justify-between mt-2">
                <span className="text-2xl font-bold text-amber-600">
                  {summary?.draft_datasheets_count ?? 0}
                </span>
                <span className="p-1.5 bg-amber-50 text-amber-600 rounded-md">
                  <FileText className="w-4 h-4" />
                </span>
              </div>
            </div>

            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
              <span className="text-xs font-medium text-slate-500">Submitted for Review</span>
              <div className="flex items-baseline justify-between mt-2">
                <span className="text-2xl font-bold text-emerald-600">
                  {summary?.submitted_count ?? 0}
                </span>
                <span className="p-1.5 bg-emerald-50 text-emerald-600 rounded-md">
                  <CheckCircle2 className="w-4 h-4" />
                </span>
              </div>
            </div>

            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
              <span className="text-xs font-medium text-slate-500">Overdue Alerts</span>
              <div className="flex items-baseline justify-between mt-2">
                <span className="text-2xl font-bold text-red-600">
                  {summary?.overdue_count ?? 0}
                </span>
                <span className="p-1.5 bg-red-50 text-red-600 rounded-md">
                  <AlertCircle className="w-4 h-4" />
                </span>
              </div>
            </div>
          </div>

          {/* Assigned Job Cards Section */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <FileSpreadsheet className="w-4 h-4 text-blue-600" />
                Your Assigned Job Cards ({summary?.assigned_job_cards.length ?? 0})
              </h2>
              {!isTechnician && (
                <Link
                  href="/lab/job-cards"
                  className="text-xs font-semibold text-blue-600 hover:text-blue-700 flex items-center gap-1"
                >
                  View Full Registry <ExternalLink className="w-3 h-3" />
                </Link>
              )}
            </div>
            <div className="divide-y divide-slate-100">
              {(summary?.assigned_job_cards ?? []).length === 0 ? (
                <div className="p-8 text-center text-xs text-slate-400">
                  No active job cards currently assigned to your queue.
                </div>
              ) : (
                summary?.assigned_job_cards.map((card) => {
                  const meta = getStateMeta(card.status, "JOB_CARD");
                  return (
                    <div
                      key={card.id}
                      className="px-6 py-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 hover:bg-slate-50 transition-colors"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-bold text-blue-700">
                            {card.job_card_number}
                          </span>
                          <span
                            className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider"
                            style={{
                              backgroundColor: `${meta.colorCode}15`,
                              color: meta.colorCode,
                            }}
                          >
                            {meta.displayName}
                          </span>
                        </div>
                        {card.test_names && card.test_names.length > 0 && (
                          <div className="text-xs font-semibold text-slate-800">
                            {card.test_names.join(", ")}
                          </div>
                        )}
                        <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-2">
                          <span>Scheduled: {card.scheduled_date}</span>
                          {card.sample_references && card.sample_references.length > 0 && (
                            <span className="font-mono text-slate-600">
                              • Sample(s): {card.sample_references.join(", ")}
                            </span>
                          )}
                        </div>
                      </div>
                      <Link
                        href={`/lab/testing/job-cards/${card.id}`}
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-white bg-blue-600 rounded-lg hover:bg-blue-700 transition-colors shadow-xs self-start sm:self-auto"
                      >
                        <PlayCircle className="w-3.5 h-3.5" />
                        Open Test & Enter Readings
                      </Link>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* Active Test Executions List */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-6 py-4 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <Activity className="w-4 h-4 text-emerald-600" />
                Active Executions & Live Datasheets
              </h2>
              <div className="relative w-full sm:w-64">
                <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  placeholder="Filter test, sample, status..."
                  value={filterText}
                  onChange={(e) => setFilterText(e.target.value)}
                  className="w-full pl-9 pr-3 py-1.5 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-1 focus:ring-blue-500"
                />
              </div>
            </div>
            <div className="divide-y divide-slate-100">
              {filteredExecutions.length === 0 ? (
                <div className="p-8 text-center text-xs text-slate-400">
                  No active test executions match the current filter.
                </div>
              ) : (
                filteredExecutions.map((ex) => {
                  const meta = getStateMeta(ex.status, "TEST_EXECUTION");
                  const isReturned = ex.datasheet_status === "RETURNED_FOR_CORRECTION";
                  return (
                    <div
                      key={ex.id}
                      className={`px-6 py-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 transition-colors ${
                        isReturned
                          ? "bg-amber-50/70 hover:bg-amber-50 border-l-4 border-amber-500"
                          : "hover:bg-slate-50"
                      }`}
                    >
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-bold text-slate-900">
                            {ex.test_id_number || `Execution ${ex.id.slice(0, 8)}`}
                          </span>
                          {ex.test_name && (
                            <span className="text-xs font-semibold text-slate-800">
                              • {ex.test_name}
                            </span>
                          )}
                          <span
                            className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider"
                            style={{
                              backgroundColor: `${meta.colorCode}15`,
                              color: meta.colorCode,
                            }}
                          >
                            {meta.displayName}
                          </span>
                          {isReturned && (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-amber-200/80 text-amber-900">
                              <RotateCcw className="w-3 h-3" />
                              Returned for Re-Testing
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-3">
                          {ex.sample_reference && (
                            <span className="font-mono text-slate-700">
                              Specimen: {ex.sample_reference}
                            </span>
                          )}
                          {ex.formula_name && (
                            <span className="text-purple-700 font-medium">
                              Formula: {ex.formula_name}
                            </span>
                          )}
                          {ex.started_at && (
                            <span className="flex items-center gap-1">
                              <Clock className="w-3 h-3 text-slate-400" />
                              Started:{" "}
                              {new Date(ex.started_at).toLocaleTimeString([], {
                                hour: "2-digit",
                                minute: "2-digit",
                              })}
                            </span>
                          )}
                        </div>
                        {isReturned && ex.return_remarks && (
                          <div className="text-xs text-amber-900 bg-white/80 border border-amber-200 rounded-md px-2.5 py-1.5 mt-1">
                            <span className="font-bold">Manager Feedback:</span> {ex.return_remarks}
                          </div>
                        )}
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <Link
                          href={`/lab/testing/executions/${ex.id}`}
                          className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors shadow-sm"
                        >
                          <FileText className="w-3.5 h-3.5 text-blue-600" />
                          Console
                        </Link>
                        <Link
                          href={`/lab/testing/executions/${ex.id}/datasheet`}
                          className={`inline-flex items-center gap-1 px-3.5 py-1.5 text-xs font-semibold text-white rounded-lg transition-colors shadow-sm ${
                            isReturned
                              ? "bg-amber-600 hover:bg-amber-700"
                              : "bg-blue-600 hover:bg-blue-700"
                          }`}
                        >
                          <FlaskConical className="w-3.5 h-3.5" />
                          {isReturned ? "Re-enter & Resubmit" : "Open Datasheet"}
                        </Link>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
