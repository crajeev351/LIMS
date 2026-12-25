"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Calendar,
  CheckCircle2,
  ChevronRight,
  ClipboardList,
  FileSpreadsheet,
  Filter,
  Gauge,
  Plus,
  RefreshCw,
  Search,
  Send,
  X,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { useSchedulingMetadata } from "@/hooks/useSchedulingMetadata";
import { api } from "@/services/api";

interface TestRequestRow {
  id: string;
  request_number: string;
  inward_number: string | null;
  customer_name: string | null;
  status: string;
  required_completion_date: string | null;
  total_items_count: number;
  confirmed_items_count: number;
  scheduled_items_count?: number;
  completed_items_count?: number;
  job_card_numbers?: string[];
  job_card_ids?: string[];
  latest_job_card_status?: string | null;
  execution_stage?: string;
  is_fully_scheduled?: boolean;
  is_completed?: boolean;
  created_at: string;
}

interface StaffUserOption {
  id: string;
  user_id?: string;
  full_name?: string;
  email: string;
  role_name?: string;
  role_code?: string;
}

interface EquipmentOption {
  id: string;
  name: string;
  equipment_code?: string;
  is_active?: boolean;
}

export default function TestRequestsPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { states, priorities, getStateMeta, isLoading: isMetaLoading } = useSchedulingMetadata();

  const [rows, setRows] = useState<TestRequestRow[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  // Quick 1-Click Dispatch Modal (Accept -> Schedule -> Job Card -> Handover)
  const [dispatchRow, setDispatchRow] = useState<TestRequestRow | null>(null);
  const [technicians, setTechnicians] = useState<StaffUserOption[]>([]);
  const [equipmentList, setEquipmentList] = useState<EquipmentOption[]>([]);
  const [technicianId, setTechnicianId] = useState("");
  const [scheduledDate, setScheduledDate] = useState(() => new Date().toISOString().split("T")[0]);
  const [startTime, setStartTime] = useState("09:00");
  const [endTime, setEndTime] = useState("11:00");
  const [equipmentId, setEquipmentId] = useState("");
  const [priority, setPriority] = useState("");
  const [remarks, setRemarks] = useState("");
  const [isDispatching, setIsDispatching] = useState(false);

  const requestStates = states.filter((s) => s.workflow_code.toUpperCase() === "TEST_REQUEST");

  const loadData = async () => {
    try {
      setIsLoading(true);
      const params = new URLSearchParams();
      params.set("page", String(page));
      params.set("size", String(pageSize));
      if (statusFilter) params.set("status", statusFilter);
      if (searchQuery.trim()) params.set("search", searchQuery.trim());

      const res = (await api.get(`/api/v1/lab/test-requests?${params.toString()}`)) as any;
      setRows(res.items || []);
      setTotalCount(res.total || 0);
    } catch (err: any) {
      toastError(err.message || "Failed to fetch test requests.");
    } finally {
      setIsLoading(false);
    }
  };

  const getDefaultSlotTimes = (targetDateStr: string): { start: string; end: string } => {
    const now = new Date();
    const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(
      now.getDate()
    ).padStart(2, "0")}`;
    if (targetDateStr !== todayStr) {
      return { start: "09:00", end: "11:00" };
    }
    const totalMins = now.getHours() * 60 + now.getMinutes();
    const rounded = Math.ceil(totalMins / 15) * 15;
    const startMin = Math.max(9 * 60, Math.min(rounded, 23 * 60 + 30));
    const endMin = Math.min(startMin + 120, 23 * 60 + 45);
    const fmt = (m: number) =>
      `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
    return { start: fmt(startMin), end: fmt(endMin) };
  };

  const openDispatchModal = async (row: TestRequestRow) => {
    setDispatchRow(row);
    const now = new Date();
    const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(
      now.getDate()
    ).padStart(2, "0")}`;
    setScheduledDate(todayStr);
    const defaults = getDefaultSlotTimes(todayStr);
    setStartTime(defaults.start);
    setEndTime(defaults.end);
    setTechnicianId("");
    setEquipmentId("");
    setPriority("");
    setRemarks("");
    try {
      const [usersRes, eqRes] = await Promise.all([
        api.get("/api/v1/lab/users?limit=100").catch(() => ({ items: [] })),
        api.get("/api/v1/lab/equipment").catch(() => ({ items: [] })),
      ]);
      const rawUsers = (usersRes as any)?.items || (usersRes as any)?.users || [];
      setTechnicians(rawUsers);
      // Pre-select first technician if clear match exists
      const defaultTech = rawUsers.find((u: any) => {
        const r = String(u.role_code || u.role_name || "").toUpperCase();
        return r.includes("TECH") && !r.includes("MGR") && !r.includes("MANAGER");
      });
      if (defaultTech) {
        setTechnicianId(defaultTech.user_id || defaultTech.id);
      }
      setEquipmentList(((eqRes as any)?.items || []) as EquipmentOption[]);
    } catch {
      // Non-fatal
    }
  };

  const handleDispatchSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dispatchRow || !technicianId) {
      toastError("Please select an assigned technician.");
      return;
    }
    try {
      setIsDispatching(true);
      const res = (await api.post(`/api/v1/lab/test-requests/${dispatchRow.id}/dispatch`, {
        technician_id: technicianId,
        scheduled_date: scheduledDate || undefined,
        start_time: startTime || undefined,
        end_time: endTime || undefined,
        equipment_id: equipmentId || undefined,
        priority: priority || undefined,
        remarks: remarks.trim() || undefined,
        override_conflicts: true,
        auto_handover: true,
      })) as any;

      toastSuccess(
        "Request Accepted, Scheduled & Job Card Assigned",
        `Job Card(s): ${(res.job_card_numbers || []).join(", ")} • Test(s): ${(
          res.test_id_numbers || []
        ).join(", ")}`
      );
      setDispatchRow(null);
      loadData();
    } catch (err: any) {
      toastError(err?.message || "Failed to accept and assign test request.");
    } finally {
      setIsDispatching(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [page, pageSize, statusFilter]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    loadData();
  };

  const columns: Column<TestRequestRow>[] = [
    {
      header: "Request Number",
      key: "request_number",
      render: (row: TestRequestRow) => (
        <Link
          href={`/lab/test-requests/${row.id}`}
          className="font-mono font-bold text-primary hover:underline flex items-center gap-1"
        >
          <span>{row.request_number}</span>
        </Link>
      ),
    },
    {
      header: "Inward Ref",
      key: "inward_number",
      render: (row: TestRequestRow) => (
        <span className="font-mono text-xs font-medium text-ink-muted">
          {row.inward_number || "-"}
        </span>
      ),
    },
    {
      header: "Customer",
      key: "customer_name",
      render: (row: TestRequestRow) => (
        <span className="text-sm font-medium text-ink">
          {row.customer_name || "Unknown Customer"}
        </span>
      ),
    },
    {
      header: "Tests / Confirmed",
      key: "total_items_count",
      render: (row: TestRequestRow) => (
        <div className="space-y-0.5">
          <div className="flex items-center gap-1.5 text-xs">
            <span className="font-bold text-ink">{row.total_items_count}</span>
            <span className="text-ink-subtle">/</span>
            <span className="text-status-success font-semibold">
              {row.confirmed_items_count} confirmed
            </span>
          </div>
          {row.job_card_numbers && row.job_card_numbers.length > 0 && (
            <div className="text-[11px] font-mono text-ink-muted">
              JC: {row.job_card_numbers.join(", ")}
            </div>
          )}
        </div>
      ),
    },
    {
      header: "Status",
      key: "status",
      render: (row: TestRequestRow) => {
        if (row.is_completed || row.execution_stage === "COMPLETED") {
          return (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-status-success-tint text-status-success-ink border border-status-success/25">
              <CheckCircle2 className="w-3 h-3" />
              Completed
            </span>
          );
        }
        if (row.execution_stage === "IN_PROGRESS") {
          return (
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-status-info-tint text-primary border border-primary/20">
              In Testing
            </span>
          );
        }
        if (row.is_fully_scheduled || row.execution_stage === "SCHEDULED") {
          return (
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-status-info-tint text-primary border border-primary/20">
              Scheduled
            </span>
          );
        }
        if (row.execution_stage === "PARTIALLY_SCHEDULED") {
          return (
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-status-warning-tint text-status-warning-ink border border-signal-yellow/40">
              Partially Scheduled
            </span>
          );
        }
        const meta = getStateMeta(row.status, "TEST_REQUEST");
        const colorCode = meta?.color_code || "#64748B";
        const displayName = meta?.display_name || row.status;
        return (
          <span
            className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold"
            style={{
              backgroundColor: `${colorCode}15`,
              color: colorCode,
              border: `1px solid ${colorCode}30`,
            }}
          >
            {displayName}
          </span>
        );
      },
    },
    {
      header: "Created At",
      key: "created_at",
      render: (row: TestRequestRow) => (
        <span className="text-xs text-ink-muted">
          {new Date(row.created_at).toLocaleDateString()}
        </span>
      ),
    },
    {
      header: "Actions",
      key: "actions",
      render: (row: TestRequestRow) => {
        const isTerminal = row.status === "REJECTED" || row.status === "CANCELLED";
        const isAlreadyDispatched =
          Boolean(row.is_completed) ||
          Boolean(row.is_fully_scheduled) ||
          row.execution_stage === "COMPLETED" ||
          row.execution_stage === "SCHEDULED" ||
          row.execution_stage === "IN_PROGRESS";
        const canDispatch = !isTerminal && !isAlreadyDispatched;

        return (
          <div className="flex items-center gap-2">
            {canDispatch && (
              <button
                type="button"
                onClick={() => openDispatchModal(row)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-white bg-primary hover:bg-primary-700 rounded-lg  transition-colors"
              >
                <Send className="w-3.5 h-3.5" />
                {row.execution_stage === "PARTIALLY_SCHEDULED"
                  ? "Schedule Remaining"
                  : row.status === "CONFIRMED"
                    ? "Schedule & Job Card"
                    : "Accept & Assign"}
              </button>
            )}
            {isAlreadyDispatched && !isTerminal && (
              <Link
                href="/lab/job-cards"
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-semibold rounded-lg border transition-colors ${
                  row.is_completed || row.execution_stage === "COMPLETED"
                    ? "text-status-success-ink bg-status-success-tint border-status-success/25 hover:bg-status-success-tint"
                    : "text-primary bg-status-info-tint border-primary/20 hover:bg-status-info-tint"
                }`}
              >
                {row.is_completed || row.execution_stage === "COMPLETED" ? (
                  <>
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>Testing Done</span>
                  </>
                ) : (
                  <>
                    <FileSpreadsheet className="w-3.5 h-3.5" />
                    <span>Job Card Issued</span>
                  </>
                )}
              </Link>
            )}
            <Link
              href={`/lab/test-requests/${row.id}`}
              className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted hover:text-primary-700 bg-surface-muted hover:bg-status-info-tint px-2.5 py-1.5 rounded-lg transition-colors"
            >
              <span>Details</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </Link>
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
        userFullName={user?.fullName || "Lab User"}
        userEmail={user?.email || "user@imperium.local"}
        userRole={user?.role || "Administrator"}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold text-ink flex items-center gap-2">
                <ClipboardList className="w-6 h-6 text-primary" />
                Test Requests & Dispatch Console
              </h1>
              <p className="text-sm text-ink-muted mt-1">
                Accept customer test requests, schedule execution, and assign Job Cards to
                technicians in one step.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Link
                href="/lab/inward/new"
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold rounded-lg bg-primary text-white hover:bg-primary-700 "
              >
                <Plus className="w-4 h-4" />
                <span>New Material Inward</span>
              </Link>
              <Link
                href="/lab/scheduling"
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-line-strong bg-white hover:bg-surface-subtle text-ink-muted"
              >
                <Calendar className="w-4 h-4" />
                <span>Schedule Calendar</span>
              </Link>
              <Link
                href="/lab/job-cards"
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-line-strong bg-white hover:bg-surface-subtle text-ink-muted"
              >
                <FileSpreadsheet className="w-4 h-4" />
                <span>Job Cards</span>
              </Link>
              <Link
                href="/lab/workload"
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-line-strong bg-white hover:bg-surface-subtle text-ink-muted"
              >
                <Gauge className="w-4 h-4" />
                <span>Section Workload</span>
              </Link>
              <button
                onClick={loadData}
                disabled={isLoading}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-line-strong bg-white hover:bg-surface-subtle text-ink-muted transition-colors"
              >
                <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
                <span>Refresh</span>
              </button>
            </div>
          </div>

          {/* Filters Bar */}
          <div className="flex flex-col sm:flex-row gap-3 bg-white p-4 rounded-xl border border-line">
            <form onSubmit={handleSearch} className="flex-1 relative">
              <Search className="w-4 h-4 absolute left-3 top-3 text-ink-subtle" />
              <input
                type="text"
                placeholder="Search by request number, inward reference..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-9 pr-4 py-2 text-sm rounded-lg border border-line-strong bg-canvas text-ink focus:outline-none focus:ring-2 focus:ring-primary/15"
              />
            </form>

            <div className="flex items-center gap-2">
              <Filter className="w-4 h-4 text-ink-subtle shrink-0" />
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="px-3 py-2 text-sm rounded-lg border border-line-strong bg-canvas text-ink focus:outline-none focus:ring-2 focus:ring-primary/15"
              >
                <option value="">All Statuses</option>
                {requestStates.map((st) => (
                  <option key={st.state_code} value={st.state_code}>
                    {st.display_name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Data Table */}
          <div className="bg-white rounded-xl border border-line p-4">
            <DataTable
              columns={columns}
              data={rows}
              isLoading={isLoading || isMetaLoading}
              currentPage={page}
              totalPages={Math.ceil(totalCount / pageSize) || 1}
              pageSize={pageSize}
              totalItems={totalCount}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No test requests found"
              emptyDescription="Log material inward with requested tests or adjust your status filter."
            />
          </div>
        </div>

        {/* One-Click Dispatch Modal */}
        {dispatchRow && (
          <div className="fixed inset-0 z-50 bg-black/40  flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full shadow-2xl border border-line overflow-hidden">
              <div className="px-6 py-4 border-b border-line flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-ink flex items-center gap-2">
                    <CheckCircle2 className="w-5 h-5 text-primary" />
                    Accept, Schedule & Assign Job Card
                  </h3>
                  <p className="text-xs text-ink-muted mt-0.5">
                    {dispatchRow.request_number} • {dispatchRow.customer_name || "Client"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setDispatchRow(null)}
                  className="p-1 text-ink-subtle hover:text-ink-muted rounded-lg"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <form onSubmit={handleDispatchSubmit} className="p-6 space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Assign Technician <span className="text-status-error">*</span>
                  </label>
                  <select
                    required
                    value={technicianId}
                    onChange={(e) => setTechnicianId(e.target.value)}
                    className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg bg-white text-ink focus:outline-none focus:ring-2 focus:ring-primary/15"
                  >
                    <option value="">Select Laboratory Technician...</option>
                    {technicians.map((tech) => {
                      const uid = tech.user_id || tech.id;
                      const roleLabel = tech.role_name || tech.role_code || "Staff";
                      return (
                        <option key={uid} value={uid}>
                          {tech.full_name || tech.email} ({roleLabel})
                        </option>
                      );
                    })}
                  </select>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Scheduled Date <span className="text-ink-subtle font-normal">(Optional)</span>
                    </label>
                    <input
                      type="date"
                      value={scheduledDate}
                      onChange={(e) => {
                        const val = e.target.value;
                        setScheduledDate(val);
                        const defaults = getDefaultSlotTimes(val);
                        setStartTime(defaults.start);
                        setEndTime(defaults.end);
                      }}
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg bg-white text-ink"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Priority <span className="text-ink-subtle font-normal">(Optional)</span>
                    </label>
                    <select
                      value={priority}
                      onChange={(e) => setPriority(e.target.value)}
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg bg-white text-ink"
                    >
                      <option value="">Default (Normal)</option>
                      {priorities
                        .filter((p) => p.is_active)
                        .map((p) => (
                          <option key={p.code} value={p.code}>
                            {p.name}
                          </option>
                        ))}
                      <option value="OTHER">Other Priority</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Slot Start Time
                    </label>
                    <input
                      type="time"
                      value={startTime}
                      onChange={(e) => setStartTime(e.target.value)}
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg bg-white text-ink"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Slot End Time
                    </label>
                    <input
                      type="time"
                      value={endTime}
                      onChange={(e) => setEndTime(e.target.value)}
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg bg-white text-ink"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Instrument / Equipment{" "}
                    <span className="text-ink-subtle font-normal">(Optional)</span>
                  </label>
                  <select
                    value={equipmentId}
                    onChange={(e) => setEquipmentId(e.target.value)}
                    className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg bg-white text-ink"
                  >
                    <option value="">Auto / Any calibrated instrument</option>
                    {equipmentList.map((eq) => (
                      <option key={eq.id} value={eq.id}>
                        {eq.equipment_code ? `${eq.equipment_code} - ` : ""}
                        {eq.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Technician Instructions{" "}
                    <span className="text-ink-subtle font-normal">(Optional)</span>
                  </label>
                  <textarea
                    rows={2}
                    value={remarks}
                    onChange={(e) => setRemarks(e.target.value)}
                    placeholder="Optional handling notes or target test instructions..."
                    className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg bg-white text-ink"
                  />
                </div>

                <div className="bg-status-info-tint border border-primary/20 rounded-xl p-3 text-xs text-primary-800">
                  Clicking confirm will accept the test request, generate Test IDs, book the test
                  slot, issue a Job Card to the technician, and transfer sample custody
                  automatically.
                </div>

                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setDispatchRow(null)}
                    className="px-4 py-2 text-xs font-semibold text-ink-muted hover:bg-surface-muted/80 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isDispatching || !technicianId}
                    className="inline-flex items-center gap-1.5 px-5 py-2 text-xs font-bold text-white bg-primary hover:bg-primary-700 rounded-lg disabled:opacity-50"
                  >
                    <Send className="w-3.5 h-3.5" />
                    {isDispatching ? "Assigning..." : "Confirm & Assign Job Card"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
