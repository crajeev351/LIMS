"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  FileSpreadsheet,
  Filter,
  Plus,
  Printer,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { useSchedulingMetadata } from "@/hooks/useSchedulingMetadata";
import { api } from "@/services/api";

interface JobCardRow {
  id: string;
  job_card_number: string;
  scheduled_date: string;
  section_id?: string | null;
  section_name?: string | null;
  technician_id?: string | null;
  technician_name?: string | null;
  grouping_mode: string;
  status: string;
  reprint_count: number;
  acknowledged_at?: string | null;
  items_count?: number;
  created_at: string;
}

export default function JobCardsRegisterPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { states, getStateMeta, settings, isLoading: isMetaLoading } = useSchedulingMetadata();

  const [cards, setCards] = useState<JobCardRow[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [statusFilter, setStatusFilter] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  // Daily Generation Modal
  const [isGenModalOpen, setIsGenModalOpen] = useState(false);
  const [genDate, setGenDate] = useState(() => {
    const tmrw = new Date();
    tmrw.setDate(tmrw.getDate() + 1);
    return tmrw.toISOString().slice(0, 10);
  });
  const [genGrouping, setGenGrouping] = useState("INDIVIDUAL");
  const [genForce, setGenForce] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);

  const jobCardStates = states.filter((s) => s.workflow_code.toUpperCase() === "JOB_CARD");

  const loadData = async () => {
    try {
      setIsLoading(true);
      const params = new URLSearchParams();
      params.set("limit", String(pageSize));
      params.set("offset", String((page - 1) * pageSize));
      if (statusFilter) params.set("status", statusFilter);

      const res = (await api.get(`/api/v1/lab/job-cards?${params.toString()}`)) as any;
      if (res?.items) {
        setCards(res.items);
        setTotalCount(res.total || res.items.length);
      } else if (Array.isArray(res)) {
        setCards(res);
        setTotalCount(res.length);
      } else {
        setCards([]);
        setTotalCount(0);
      }
    } catch (err: any) {
      toastError(err.message || "Failed to load job cards.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [page, pageSize, statusFilter]);

  const handleGenerateBatch = async () => {
    if (!genDate) return;
    try {
      setIsGenerating(true);
      const res = (await api.post("/api/v1/lab/job-cards/generate", {
        scheduled_date: genDate,
        grouping_mode: genGrouping || settings?.daily_job_card_grouping_mode || "INDIVIDUAL",
        force_regenerate: genForce,
      })) as any;

      toastSuccess(`Generated ${res.total_generated || 0} job cards successfully!`);
      setIsGenModalOpen(false);
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Batch job card generation failed.");
    } finally {
      setIsGenerating(false);
    }
  };

  const handleAcknowledge = async (cardId: string) => {
    try {
      await api.post(`/api/v1/lab/job-cards/${cardId}/acknowledge`);
      toastSuccess("Job card acknowledged by technician.");
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to acknowledge job card.");
    }
  };

  const columns: Column<JobCardRow>[] = [
    {
      header: "Job Card Number",
      key: "job_card_number",
      render: (row: JobCardRow) => (
        <Link
          href={`/lab/job-cards/${row.id}`}
          className="font-medium text-blue-600 dark:text-blue-400 hover:underline flex items-center gap-1.5"
        >
          <FileSpreadsheet className="w-4 h-4 text-slate-400" />
          <span>{row.job_card_number}</span>
        </Link>
      ),
    },
    {
      header: "Scheduled Date",
      key: "scheduled_date",
      render: (row: JobCardRow) => (
        <span className="text-slate-700 dark:text-slate-300 font-mono text-xs">
          {row.scheduled_date}
        </span>
      ),
    },
    {
      header: "Section",
      key: "section_name",
      render: (row: JobCardRow) => row.section_name || "-",
    },
    {
      header: "Assigned Analyst",
      key: "technician_name",
      render: (row: JobCardRow) => row.technician_name || "Unassigned",
    },
    {
      header: "Grouping Mode",
      key: "grouping_mode",
      render: (row: JobCardRow) => (
        <span className="text-xs font-mono text-slate-500 uppercase">{row.grouping_mode}</span>
      ),
    },
    {
      header: "Status",
      key: "status",
      render: (row: JobCardRow) => {
        const meta = getStateMeta("JOB_CARD", row.status);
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
            {meta?.display_name || row.status}
          </span>
        );
      },
    },
    {
      header: "Actions",
      key: "id",
      render: (row: JobCardRow) => (
        <div className="flex items-center gap-2">
          {row.status === "GENERATED" && (
            <button
              onClick={() => handleAcknowledge(row.id)}
              className="px-2.5 py-1 text-xs font-medium rounded bg-emerald-50 hover:bg-emerald-100 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 transition-colors"
            >
              Acknowledge
            </button>
          )}
          <Link
            href={`/lab/job-cards/${row.id}`}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium rounded bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-200 transition-colors"
          >
            <Printer className="w-3.5 h-3.5" />
            <span>Sheet</span>
          </Link>
        </div>
      ),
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
            <div className="flex items-start gap-3">
              <Link
                href="/lab/test-requests"
                className="mt-0.5 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 text-slate-700 dark:text-slate-200 transition-colors shrink-0"
                title="Back to Test Requests & Dispatch Console"
              >
                <ArrowLeft className="w-4 h-4" />
                <span>Back</span>
              </Link>
              <div>
                <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
                  Job Card Register & Work Instructions
                </h1>
                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                  Batch instruction compilation, technician assignments, printable work cards, and
                  acknowledgment records.
                </p>
              </div>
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
                onClick={() => setIsGenModalOpen(true)}
                className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-sm transition-colors"
              >
                <Plus className="w-4 h-4" />
                <span>Generate Daily Batch</span>
              </button>
            </div>
          </div>

          {/* Filters Bar */}
          <div className="flex items-center justify-between gap-4 bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm">
            <div className="flex items-center gap-2">
              <Filter className="w-4 h-4 text-slate-400" />
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="text-xs px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white"
              >
                <option value="">All Statuses</option>
                {jobCardStates.map((st) => (
                  <option key={st.state_code} value={st.state_code}>
                    {st.display_name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Job Card Table */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 shadow-sm">
            <DataTable
              columns={columns}
              data={cards}
              isLoading={isLoading || isMetaLoading}
              currentPage={page}
              totalPages={Math.ceil(totalCount / pageSize) || 1}
              pageSize={pageSize}
              totalItems={totalCount}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No job cards registered"
              emptyDescription="No cards found for this facility or selected filter."
            />
          </div>

          {/* Daily Generation Modal */}
          {isGenModalOpen && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <div className="bg-white dark:bg-slate-900 rounded-xl max-w-md w-full p-6 shadow-xl border border-slate-200 dark:border-slate-800 space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                    Generate Daily Job Cards
                  </h3>
                  <button
                    onClick={() => setIsGenModalOpen(false)}
                    className="text-slate-400 hover:text-slate-600"
                  >
                    <XCircle className="w-5 h-5" />
                  </button>
                </div>

                <div className="space-y-3 text-xs">
                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Target Date *
                    </label>
                    <input
                      type="date"
                      value={genDate}
                      onChange={(e) => setGenDate(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    />
                  </div>

                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Grouping Mode
                    </label>
                    <select
                      value={genGrouping}
                      onChange={(e) => setGenGrouping(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    >
                      <option value="INDIVIDUAL">Individual (One Card Per Test Schedule)</option>
                      <option value="BY_SECTION">By Section</option>
                      <option value="BY_TECHNICIAN">By Analyst / Technician</option>
                      <option value="BY_TEST_METHOD">By Test Standard & Method</option>
                      <option value="OTHER">Other Grouping</option>
                    </select>
                  </div>

                  <div className="flex items-center gap-2 pt-1">
                    <input
                      type="checkbox"
                      id="forceGen"
                      checked={genForce}
                      onChange={(e) => setGenForce(e.target.checked)}
                      className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                    />
                    <label htmlFor="forceGen" className="text-slate-600 dark:text-slate-300">
                      Force regenerate (overwrite existing unacknowledged cards)
                    </label>
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-200 dark:border-slate-800">
                  <button
                    onClick={() => setIsGenModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleGenerateBatch}
                    disabled={isGenerating}
                    className="px-4 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg disabled:opacity-50"
                  >
                    {isGenerating ? "Compiling..." : "Generate Batch"}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
