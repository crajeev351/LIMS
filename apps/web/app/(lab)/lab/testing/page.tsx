"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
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
import { StatusBadge } from "@/components/ui/StatusBadge";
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
        <div className="max-w-[1400px] mx-auto space-y-5">
          {/* Compact Page Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h1 className="text-[22px] font-bold tracking-[-0.02em] text-ink">
                Testing Execution Workbench
              </h1>
              <p className="text-[13px] text-ink-muted">
                {isTechnician
                  ? "Your assigned job cards, formula-driven datasheets & manager rework alerts."
                  : "Daily test workload, real-time draft execution & sample tracking."}
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={loadDashboard}
                disabled={isLoading}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[13px] font-medium text-ink bg-white border border-line-strong rounded-lg hover:bg-surface-muted/60 transition-colors duration-100"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 text-ink-muted ${
                    isLoading ? "animate-spin text-primary" : ""
                  }`}
                />
                Refresh
              </button>
              {!isTechnician && (
                <Link
                  href="/lab/testing/review-queue"
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-[13px] font-medium text-white bg-primary rounded-lg hover:bg-primary-700 transition-colors duration-100"
                >
                  <FileSpreadsheet className="w-3.5 h-3.5" />
                  Review Queue
                </Link>
              )}
            </div>
          </div>

          {returnedCount > 0 && (
            <div className="px-4 py-3 rounded-xl bg-status-warning-tint border border-signal-yellow/50 flex items-start gap-2.5">
              <RotateCcw className="w-4 h-4 text-status-warning-ink shrink-0 mt-0.5" />
              <div className="text-xs text-status-warning-ink">
                <span className="font-semibold">
                  {returnedCount} test datasheet(s) returned by Technical Manager for re-testing.
                </span>{" "}
                Open the highlighted datasheet(s) below to inspect feedback, re-enter measurements,
                recalculate, and resubmit.
              </div>
            </div>
          )}

          {/* Unified 5-Column Hairline KPI Strip (Matches Stitch) */}
          <div className="grid grid-cols-2 md:grid-cols-5 bg-white border border-line rounded-xl divide-y md:divide-y-0 md:divide-x divide-line overflow-hidden">
            <div className="p-4">
              <span className="text-xs font-medium text-ink-muted block">Assigned Jobs</span>
              <span className="mt-1 block text-[22px] font-bold tracking-[-0.02em] text-ink tabular-nums">
                {summary?.assigned_count ?? 0}
              </span>
            </div>
            <div className="p-4">
              <span className="text-xs font-medium text-ink-muted block">In Progress</span>
              <span className="mt-1 block text-[22px] font-bold tracking-[-0.02em] text-primary tabular-nums">
                {summary?.in_progress_count ?? 0}
              </span>
            </div>
            <div className="p-4">
              <span className="text-xs font-medium text-ink-muted block">Draft Datasheets</span>
              <span className="mt-1 block text-[22px] font-bold tracking-[-0.02em] text-ink tabular-nums">
                {summary?.draft_datasheets_count ?? 0}
              </span>
            </div>
            <div className="p-4">
              <span className="text-xs font-medium text-ink-muted block">Submitted for Review</span>
              <span className="mt-1 block text-[22px] font-bold tracking-[-0.02em] text-status-success tabular-nums">
                {summary?.submitted_count ?? 0}
              </span>
            </div>
            <div className="p-4 col-span-2 md:col-span-1">
              <span className="text-xs font-medium text-ink-muted block">Overdue Alerts</span>
              <span className="mt-1 block text-[22px] font-bold tracking-[-0.02em] text-status-error tabular-nums">
                {summary?.overdue_count ?? 0}
              </span>
            </div>
          </div>

          {/* Assigned Job Cards Horizontal Grid (Matches Stitch) */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-ink">
                Assigned Job Cards ({summary?.assigned_job_cards.length ?? 0})
              </h2>
              {!isTechnician && (
                <Link
                  href="/lab/job-cards"
                  className="text-xs font-medium text-primary hover:text-primary-700 flex items-center gap-1"
                >
                  View Full Registry <ExternalLink className="w-3 h-3" />
                </Link>
              )}
            </div>

            {(summary?.assigned_job_cards ?? []).length === 0 ? (
              <div className="bg-white border border-line rounded-xl p-8 text-center text-[13px] text-ink-subtle">
                No active job cards currently assigned to your queue.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {summary?.assigned_job_cards.map((card, idx) => {
                  const meta = getStateMeta(card.status, "JOB_CARD");
                  const isFirst = idx === 0;
                  return (
                    <Link
                      key={card.id}
                      href={`/lab/testing/job-cards/${card.id}`}
                      className={`group bg-white rounded-xl p-4 border transition-colors duration-100 flex flex-col justify-between gap-3 ${
                        isFirst
                          ? "border-primary hover:border-primary-700"
                          : "border-line hover:border-line-strong"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`font-mono text-xs font-semibold ${
                            isFirst ? "text-primary" : "text-ink"
                          }`}
                        >
                          {card.job_card_number}
                        </span>
                        <StatusBadge status={card.status} label={meta.displayName} size="sm" />
                      </div>
                      <div className="text-[13px] font-semibold text-ink line-clamp-1">
                        {card.test_names && card.test_names.length > 0
                          ? card.test_names.join(", ")
                          : "Assigned Test Job Card"}
                      </div>
                      <div className="flex items-center justify-between gap-2 text-xs text-ink-muted">
                        <span className="font-mono text-[11px] truncate">
                          {card.sample_references && card.sample_references.length > 0
                            ? `Sample: ${card.sample_references.join(", ")}`
                            : `Due: ${card.scheduled_date}`}
                        </span>
                        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-primary shrink-0">
                          <PlayCircle className="w-3 h-3" />
                          Open
                        </span>
                      </div>
                    </Link>
                  );
                })}
              </div>
            )}
          </div>

          {/* Active Executions Dense Table (Matches Stitch) */}
          <div className="bg-white rounded-xl border border-line overflow-hidden">
            <div className="px-5 py-3.5 border-b border-line flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">Active Executions</h2>
              <div className="relative w-full sm:w-64">
                <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-ink-subtle" />
                <input
                  type="text"
                  placeholder="Filter test, sample, status..."
                  value={filterText}
                  onChange={(e) => setFilterText(e.target.value)}
                  className="w-full pl-9 pr-3 py-1.5 text-[13px] border border-line-strong rounded-lg text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/10"
                />
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="min-w-full text-left border-collapse tabular-nums">
                <thead>
                  <tr className="bg-surface-muted text-ink-muted text-[11px] font-semibold uppercase tracking-[0.03em]">
                    <th className="py-2.5 px-4">Test ID</th>
                    <th className="py-2.5 px-4">Sample ID</th>
                    <th className="py-2.5 px-4">Test Name</th>
                    <th className="py-2.5 px-4">Formula</th>
                    <th className="py-2.5 px-4">Started</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line text-[13px]">
                  {filteredExecutions.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="py-10 px-4 text-center text-ink-subtle">
                        No active test executions match the current filter.
                      </td>
                    </tr>
                  ) : (
                    filteredExecutions.map((ex) => {
                      const meta = getStateMeta(ex.status, "TEST_EXECUTION");
                      const isReturned = ex.datasheet_status === "RETURNED_FOR_CORRECTION";
                      return (
                        <tr
                          key={ex.id}
                          className={`transition-colors duration-100 ${
                            isReturned
                              ? "bg-status-warning-tint/60 hover:bg-status-warning-tint"
                              : "hover:bg-canvas"
                          }`}
                        >
                          <td className="py-3 px-4 font-mono text-xs font-semibold text-primary whitespace-nowrap">
                            {ex.test_id_number || `EX-${ex.id.slice(0, 8)}`}
                          </td>
                          <td className="py-3 px-4 font-mono text-xs text-ink-muted whitespace-nowrap">
                            {ex.sample_reference || "—"}
                          </td>
                          <td className="py-3 px-4">
                            <div className="font-semibold text-ink">
                              {ex.test_name || "Test Execution"}
                            </div>
                            {isReturned && ex.return_remarks && (
                              <div className="text-[11px] text-status-warning-ink mt-0.5">
                                Returned: {ex.return_remarks}
                              </div>
                            )}
                          </td>
                          <td className="py-3 px-4 whitespace-nowrap">
                            {ex.formula_name ? (
                              <span className="inline-flex items-center px-2 py-0.5 rounded-md font-mono text-[11px] bg-surface-muted text-ink">
                                {ex.formula_name}
                              </span>
                            ) : (
                              <span className="text-xs text-ink-subtle">—</span>
                            )}
                          </td>
                          <td className="py-3 px-4 text-xs text-ink-muted whitespace-nowrap">
                            {ex.started_at ? (
                              <span className="inline-flex items-center gap-1">
                                <Clock className="w-3 h-3 text-ink-subtle" />
                                {new Date(ex.started_at).toLocaleTimeString([], {
                                  hour: "2-digit",
                                  minute: "2-digit",
                                })}
                              </span>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="py-3 px-4 whitespace-nowrap">
                            <div className="flex items-center gap-1.5">
                              <StatusBadge status={ex.status} label={meta.displayName} size="sm" />
                              {isReturned && (
                                <StatusBadge status="PENDING" label="Re-test" size="sm" />
                              )}
                            </div>
                          </td>
                          <td className="py-3 px-4 text-right whitespace-nowrap">
                            <div className="inline-flex items-center gap-1.5">
                              <Link
                                href={`/lab/testing/executions/${ex.id}`}
                                className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-ink bg-white border border-line-strong rounded-lg hover:bg-surface-muted/60 transition-colors duration-100"
                              >
                                <FileText className="w-3 h-3 text-ink-muted" />
                                Console
                              </Link>
                              <Link
                                href={`/lab/testing/executions/${ex.id}/datasheet`}
                                className={`inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium rounded-lg transition-colors duration-100 ${
                                  isReturned
                                    ? "bg-signal-yellow text-ink hover:bg-signal-yellow"
                                    : "bg-primary text-white hover:bg-primary-700"
                                }`}
                              >
                                <FlaskConical className="w-3 h-3" />
                                {isReturned ? "Re-enter" : "Open Datasheet"}
                              </Link>
                            </div>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
