"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ChevronRight, ClipboardList, Filter, RefreshCw, Search } from "lucide-react";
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
  inward_entry_id: string;
  inward_number?: string;
  status: string;
  total_items_count: number;
  verified_at?: string | null;
  confirmed_at?: string | null;
  created_at: string;
}

export default function TestRequestsPage() {
  const { user, logout } = useLabAuth();
  const { error: toastError } = useToast();
  const { states, getStateMeta, isLoading: isMetaLoading } = useSchedulingMetadata();

  const [rows, setRows] = useState<TestRequestRow[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  const requestStates = states.filter((s) => s.workflow_code.toUpperCase() === "TEST_REQUEST");

  const loadData = async () => {
    try {
      setIsLoading(true);
      const params = new URLSearchParams();
      params.set("page", String(page));
      params.set("page_size", String(pageSize));
      if (statusFilter) params.set("status", statusFilter);
      if (searchQuery.trim()) params.set("search", searchQuery.trim());

      const res = (await api.get(`/api/v1/lab/test-requests?${params.toString()}`)) as any;
      if (res?.items) {
        setRows(res.items);
        setTotalCount(res.total || res.items.length);
      } else {
        setRows([]);
        setTotalCount(0);
      }
    } catch (err: any) {
      toastError(err.message || "Failed to load test requests.");
    } finally {
      setIsLoading(false);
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
          className="font-medium text-blue-600 dark:text-blue-400 hover:underline flex items-center gap-1.5"
        >
          <ClipboardList className="w-4 h-4 text-slate-400" />
          <span>{row.request_number}</span>
        </Link>
      ),
    },
    {
      header: "Inward Reference",
      key: "inward_number",
      render: (row: TestRequestRow) => row.inward_number || row.inward_entry_id.slice(0, 8),
    },
    {
      header: "Items Count",
      key: "total_items_count",
      render: (row: any) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-300">
          {row.total_items_count ?? row.items?.length ?? 0} Tests
        </span>
      ),
    },
    {
      header: "Status",
      key: "status",
      render: (row: TestRequestRow) => {
        const meta = getStateMeta("TEST_REQUEST", row.status);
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
      header: "Received Date",
      key: "created_at",
      render: (row: TestRequestRow) =>
        row.created_at ? new Date(row.created_at).toLocaleDateString() : "-",
    },
    {
      header: "Actions",
      key: "id",
      render: (row: TestRequestRow) => (
        <Link
          href={`/lab/test-requests/${row.id}`}
          className="inline-flex items-center gap-1 px-3 py-1 text-xs font-medium rounded-md bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 transition-colors"
        >
          <span>Review</span>
          <ChevronRight className="w-3.5 h-3.5" />
        </Link>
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
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
                Test Request Management
              </h1>
              <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                Verify material test feasibility, assign technical sections, and confirm job
                generation.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={loadData}
                disabled={isLoading}
                className="inline-flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-200 transition-colors"
              >
                <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
                <span>Refresh</span>
              </button>
            </div>
          </div>

          {/* Filters Bar */}
          <div className="flex flex-col sm:flex-row gap-3 bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm">
            <form onSubmit={handleSearch} className="flex-1 relative">
              <Search className="w-4 h-4 absolute left-3 top-3 text-slate-400" />
              <input
                type="text"
                placeholder="Search by request number, inward reference..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-9 pr-4 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </form>

            <div className="flex items-center gap-2">
              <Filter className="w-4 h-4 text-slate-400 shrink-0" />
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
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
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 shadow-sm">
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
              emptyDescription="No records matching the selected status or query."
            />
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
