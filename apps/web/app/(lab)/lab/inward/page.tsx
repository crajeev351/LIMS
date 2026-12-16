"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Download,
  FileText,
  Filter,
  Lock,
  Package,
  Pencil,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/services/api";

interface InwardRow {
  inward_id: string;
  inward_number: string;
  received_date: string;
  status: string;
  customer_name: string;
  customer_code: string;
  materials_summary: string;
  total_items_count: number;
  total_samples_count: number;
  requested_tests_count: number;
  received_by_name: string;
  delivery_mode: string;
  customer_ref_number?: string;
  is_downstream_locked: boolean;
}

export default function InwardRegisterPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [registerRows, setRegisterRows] = useState<InwardRow[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [statusOptions, setStatusOptions] = useState<Array<{ code: string; display_name: string }>>(
    []
  );
  const [searchQuery, setSearchQuery] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isExporting, setIsExporting] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<InwardRow | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const loadData = async () => {
    try {
      setIsLoading(true);
      const params = new URLSearchParams();
      params.set("page", String(page));
      params.set("page_size", String(pageSize));
      if (statusFilter) params.set("status", statusFilter);
      if (searchQuery.trim()) params.set("search", searchQuery.trim());

      const res = (await api.get(`/api/v1/lab/inward/register?${params.toString()}`)) as any;
      if (res?.items) {
        setRegisterRows(res.items);
        setTotalCount(res.total || res.items.length);
      } else {
        setRegisterRows([]);
        setTotalCount(0);
      }
    } catch (err: any) {
      toastError(err.message || "Failed to load material inward register.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    api
      .get("/api/v1/lab/inward/metadata/inward-statuses")
      .then((res: any) => {
        if (!cancelled && Array.isArray(res)) {
          setStatusOptions(res);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    loadData();
  }, [page, pageSize, statusFilter]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    loadData();
  };

  const handleExportCSV = async () => {
    try {
      setIsExporting(true);
      const params = new URLSearchParams();
      if (statusFilter) params.set("status", statusFilter);
      if (searchQuery.trim()) params.set("search", searchQuery.trim());
      params.set("export_format", "csv");

      const response = await fetch(`/api/lab/inward/register/export?${params.toString()}`, {
        headers: {
          Authorization: `Bearer ${
            sessionStorage.getItem("lims_lab_access_token") ||
            localStorage.getItem("lims_lab_access_token")
          }`,
        },
      });

      if (!response.ok) throw new Error("Failed to export inward register");

      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `inward_register_${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
      toastSuccess("Inward register CSV exported successfully.");
    } catch (err: any) {
      toastError(err.message || "Failed to export register.");
    } finally {
      setIsExporting(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      setIsDeleting(true);
      await api.delete(`/api/v1/lab/inward/${deleteTarget.inward_id}`);
      toastSuccess(`Inward entry ${deleteTarget.inward_number} deleted.`);
      setDeleteTarget(null);
      await loadData();
    } catch (err: any) {
      toastError(err?.message || "Failed to delete inward entry.");
    } finally {
      setIsDeleting(false);
    }
  };

  const columns: Column<InwardRow>[] = [
    {
      header: "Inward Number",
      key: "inward_number",
      render: (row: InwardRow) => (
        <Link
          href={`/lab/inward/${row.inward_id}`}
          className="font-mono text-sm font-bold text-blue-600 hover:underline"
        >
          {row.inward_number}
        </Link>
      ),
    },
    {
      header: "Received Date",
      key: "received_date",
      render: (row: InwardRow) => (
        <span className="text-xs text-slate-700">
          {new Date(row.received_date).toLocaleDateString()}{" "}
          <span className="text-[10px] text-slate-400">
            {new Date(row.received_date).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            })}
          </span>
        </span>
      ),
    },
    {
      header: "Customer",
      key: "customer_name",
      render: (row: InwardRow) => (
        <div>
          <div className="text-xs font-semibold text-slate-900">{row.customer_name}</div>
          <div className="text-[10px] font-mono text-slate-400">{row.customer_code}</div>
        </div>
      ),
    },
    {
      header: "Materials / Samples",
      key: "materials_summary",
      render: (row: InwardRow) => (
        <div className="max-w-xs">
          <div className="text-xs text-slate-800 font-medium truncate">{row.materials_summary}</div>
          <div className="text-[10px] text-slate-400">
            {row.total_items_count} items • {row.total_samples_count} specimens
          </div>
        </div>
      ),
    },
    {
      header: "Tests Count",
      key: "requested_tests_count",
      render: (row: InwardRow) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-800">
          {row.requested_tests_count} tests
        </span>
      ),
    },
    {
      header: "Status",
      key: "status",
      render: (row: InwardRow) => <StatusBadge status={row.status} />,
    },
    {
      header: "Actions",
      key: "actions",
      render: (row: InwardRow) => {
        const canDirectModify =
          !row.is_downstream_locked && row.status !== "CANCELLED" && row.status !== "REJECTED";
        return (
          <div className="flex items-center space-x-1">
            <Link
              href={`/lab/inward/${row.inward_id}`}
              className="p-1.5 text-slate-600 hover:text-blue-600 rounded-lg hover:bg-slate-100 min-h-[36px] min-w-[36px] flex items-center justify-center"
              title="View 10-D Detail"
            >
              <FileText className="w-4 h-4" />
            </Link>
            {canDirectModify ? (
              <>
                <Link
                  href={`/lab/inward/${row.inward_id}?edit=1`}
                  className="p-1.5 text-slate-600 hover:text-emerald-600 rounded-lg hover:bg-emerald-50 min-h-[36px] min-w-[36px] flex items-center justify-center"
                  title="Edit Material / Assign Tests"
                >
                  <Pencil className="w-4 h-4" />
                </Link>
                <button
                  type="button"
                  onClick={() => setDeleteTarget(row)}
                  className="p-1.5 text-slate-500 hover:text-rose-600 rounded-lg hover:bg-rose-50 min-h-[36px] min-w-[36px] flex items-center justify-center"
                  title="Delete Inward Entry"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </>
            ) : row.is_downstream_locked ? (
              <span
                className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold bg-slate-100 text-slate-500 border border-slate-200"
                title="Strictly locked after testing or billing has started"
              >
                <Lock className="w-3 h-3" />
                Locked
              </span>
            ) : null}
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
          {/* Header Bar */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
                <Package className="w-7 h-7 text-blue-600" />
                Material Inward Register
              </h1>
              <p className="text-xs text-slate-500 mt-1">
                Centralized consignment log for physical receipt, sample integrity, requested tests,
                and custody.
              </p>
            </div>

            <div className="flex items-center space-x-3">
              <button
                type="button"
                onClick={handleExportCSV}
                disabled={isExporting}
                className="flex items-center space-x-1.5 px-4 py-2.5 bg-white border border-slate-300 text-slate-700 text-xs font-bold rounded-xl hover:bg-slate-50 min-h-[44px]"
              >
                <Download className="w-4 h-4" />
                <span>{isExporting ? "Exporting..." : "Export CSV"}</span>
              </button>

              <Link
                href="/lab/inward/new"
                className="flex items-center space-x-1.5 px-4 py-2.5 bg-blue-600 text-white text-xs font-bold rounded-xl hover:bg-blue-700 shadow-sm min-h-[44px]"
              >
                <Plus className="w-4 h-4" />
                <span>New Inward Intake</span>
              </Link>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm flex flex-col md:flex-row items-stretch md:items-center gap-4">
            <form onSubmit={handleSearch} className="flex-1 flex items-center gap-2">
              <div className="relative flex-1">
                <Search className="w-4 h-4 absolute left-3 top-3 text-slate-400" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search inward #, sample barcode, customer, or mobile blind index..."
                  className="w-full pl-9 pr-4 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                />
              </div>
              <button
                type="submit"
                className="px-4 py-2 bg-slate-900 text-white text-xs font-bold rounded-xl hover:bg-slate-800 min-h-[44px]"
              >
                Search
              </button>
            </form>

            <div className="flex items-center space-x-2">
              <Filter className="w-4 h-4 text-slate-400" />
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="px-3 py-2 border border-slate-300 rounded-xl text-xs font-semibold text-slate-700 bg-white min-h-[44px]"
              >
                <option value="">All Statuses</option>
                {statusOptions.map((st) => (
                  <option key={st.code} value={st.code}>
                    {st.display_name}
                  </option>
                ))}
                <option value="OTHER">Other</option>
              </select>
            </div>
          </div>

          {/* Data Table */}
          <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm">
            <DataTable
              columns={columns}
              data={registerRows}
              isLoading={isLoading}
              currentPage={page}
              totalPages={Math.ceil(totalCount / pageSize) || 1}
              pageSize={pageSize}
              totalItems={totalCount}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
            />
          </div>
        </div>

        {deleteTarget && (
          <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                <Trash2 className="w-5 h-5 text-rose-600" />
                Delete Material Inward Entry
              </h3>
              <p className="text-xs text-slate-600 leading-relaxed">
                Are you sure you want to delete{" "}
                <strong className="font-mono text-slate-900">{deleteTarget.inward_number}</strong> (
                {deleteTarget.materials_summary} • {deleteTarget.requested_tests_count} tests)? This
                is only permitted before testing or invoicing begins.
              </p>
              <div className="flex items-center justify-end gap-2 pt-2 border-t">
                <button
                  type="button"
                  onClick={() => setDeleteTarget(null)}
                  disabled={isDeleting}
                  className="px-4 py-2 border border-slate-300 text-slate-700 rounded-xl text-xs font-semibold hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => void handleConfirmDelete()}
                  disabled={isDeleting}
                  className="px-4 py-2 bg-rose-600 text-white rounded-xl text-xs font-bold hover:bg-rose-700 disabled:opacity-50"
                >
                  {isDeleting ? "Deleting..." : "Delete Entry"}
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
