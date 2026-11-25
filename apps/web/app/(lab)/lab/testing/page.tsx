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
  Search,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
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
}

interface AssignedJobCard {
  id: string;
  job_card_number: string;
  scheduled_date: string;
  status: string;
  section_id: string;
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

  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [filterText, setFilterText] = useState("");

  const loadDashboard = async () => {
    try {
      setIsLoading(true);
      const res = (await api.get("/api/v1/lab/technician/dashboard")) as DashboardSummary;
      setSummary(res);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load testing dashboard");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, []);

  const filteredExecutions = (summary?.active_executions ?? []).filter((ex) =>
    filterText
      ? ex.id.toLowerCase().includes(filterText.toLowerCase()) ||
        ex.status.toLowerCase().includes(filterText.toLowerCase())
      : true
  );

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Technician"}
        userEmail={user?.email || ""}
        userRole="Staff"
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
                    Module 7: Daily test workload, real-time draft execution & sample tracking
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
              <Link
                href="/lab/testing/review-queue"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 transition-colors shadow-sm"
              >
                <FileSpreadsheet className="w-3.5 h-3.5" />
                Review Queue
              </Link>
            </div>
          </div>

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
                Today's Assigned Job Cards ({summary?.assigned_job_cards.length ?? 0})
              </h2>
              <Link
                href="/lab/job-cards"
                className="text-xs font-semibold text-blue-600 hover:text-blue-700 flex items-center gap-1"
              >
                View Full Registry <ExternalLink className="w-3 h-3" />
              </Link>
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
                      className="px-6 py-3.5 flex items-center justify-between hover:bg-slate-50 transition-colors"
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
                        <div className="text-[11px] text-slate-500 flex items-center gap-2">
                          <span>Scheduled: {card.scheduled_date}</span>
                        </div>
                      </div>
                      <Link
                        href={`/lab/testing/job-cards/${card.id}`}
                        className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 transition-colors"
                      >
                        <PlayCircle className="w-3.5 h-3.5" />
                        Execute Testing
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
                  placeholder="Filter executions..."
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
                  return (
                    <div
                      key={ex.id}
                      className="px-6 py-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 hover:bg-slate-50 transition-colors"
                    >
                      <div className="space-y-1.5">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-slate-800">
                            Execution ID: {ex.id.slice(0, 8)}...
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
                        <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-3">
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
                          {ex.total_pause_duration_minutes > 0 && (
                            <span className="text-amber-600 font-medium">
                              Paused: {ex.total_pause_duration_minutes} mins
                            </span>
                          )}
                          {ex.remarks && (
                            <span className="truncate max-w-xs text-slate-600">
                              Note: {ex.remarks}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <Link
                          href={`/lab/testing/executions/${ex.id}`}
                          className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors shadow-sm"
                        >
                          <FileText className="w-3.5 h-3.5 text-blue-600" />
                          Console
                        </Link>
                        <Link
                          href={`/lab/testing/executions/${ex.id}/datasheet`}
                          className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold text-white bg-blue-600 rounded-lg hover:bg-blue-700 transition-colors shadow-sm"
                        >
                          <FlaskConical className="w-3.5 h-3.5" />
                          Datasheet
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
