"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Award, Clock, Filter, FlaskConical, Plus, RefreshCw, Search } from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { useToast } from "@/components/ui/Toast";
import type { MasterTestItem } from "@lims/shared-types";

export default function MasterTestsPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [search, setSearch] = useState("");
  const [disciplineFilter, setDisciplineFilter] = useState("ALL");
  const [page, setPage] = useState(1);
  const pageSize = 10;
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Form state
  const [formData, setFormData] = useState({
    code: "",
    name: "",
    discipline: "MECHANICAL",
    sub_discipline: "",
    default_standard_code: "IS 516",
    default_turnaround_days: 7,
    nabl_accredited: true,
    description: "",
  });

  const {
    data: testsData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "master-tests", { search, disciplineFilter, page, pageSize }],
    queryFn: () =>
      api.getSuperAdminMasterTests({
        search: search.trim() || undefined,
        discipline: disciplineFilter !== "ALL" ? disciplineFilter : undefined,
        page,
        page_size: pageSize,
      }),
  });

  const handleCreateTest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formData.code || !formData.name) {
      toastError("Validation Error", "Test code and name are required.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.createSuperAdminMasterTest({
        code: formData.code.toUpperCase().trim(),
        name: formData.name.trim(),
        discipline: formData.discipline,
        sub_discipline: formData.sub_discipline.trim() || undefined,
        default_standard_code: formData.default_standard_code.trim() || undefined,
        default_turnaround_days: Number(formData.default_turnaround_days),
        nabl_accredited: formData.nabl_accredited,
        description: formData.description.trim() || undefined,
      });

      toastSuccess("Master Test Created", `${formData.name} added to central catalogue.`);
      setIsModalOpen(false);
      setFormData({
        code: "",
        name: "",
        discipline: "MECHANICAL",
        sub_discipline: "",
        default_standard_code: "IS 516",
        default_turnaround_days: 7,
        nabl_accredited: true,
        description: "",
      });
      refetch();
    } catch (err: any) {
      toastError("Failed to Create Test", err?.message || "An error occurred.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const columns: Column<MasterTestItem>[] = [
    {
      key: "code",
      header: "Test Code",
      render: (test) => (
        <div className="flex items-center gap-2">
          <span className="font-mono font-semibold text-xs text-blue-700 bg-blue-50 border border-blue-200 px-2 py-0.5 rounded">
            {test.code}
          </span>
          {test.nabl_accredited && (
            <span
              title="NABL ISO 17025 Accredited"
              className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-emerald-100 text-emerald-800"
            >
              <Award className="w-3 h-3 mr-0.5 text-emerald-600" />
              NABL
            </span>
          )}
        </div>
      ),
    },
    {
      key: "name",
      header: "Test Name / Discipline",
      render: (test) => (
        <div>
          <div className="font-medium text-slate-900 text-sm">{test.name}</div>
          <div className="text-xs text-slate-500 flex items-center gap-2 mt-0.5">
            <span className="capitalize">{test.discipline.replace(/_/g, " ").toLowerCase()}</span>
            {test.sub_discipline && <span>&bull; {test.sub_discipline}</span>}
          </div>
        </div>
      ),
    },
    {
      key: "default_standard_code",
      header: "Default Standard",
      render: (test) => (
        <span className="text-xs font-mono text-slate-600">
          {test.default_standard_code || "—"}
        </span>
      ),
    },
    {
      key: "default_turnaround_days",
      header: "TAT (Days)",
      render: (test) => (
        <div className="flex items-center gap-1 text-xs text-slate-600">
          <Clock className="w-3.5 h-3.5 text-slate-400" />
          <span>{test.default_turnaround_days} days</span>
        </div>
      ),
    },
    {
      key: "is_active",
      header: "Status",
      render: (test) => <StatusBadge status={test.is_active ? "ACTIVE" : "INACTIVE"} size="sm" />,
    },
  ];

  return (
    <SuperAdminGuard>
      <DashboardShell
        portalType="super-admin"
        portalTitle="Imperium Master Admin"
        navItems={superAdminNavItems}
        userFullName={admin?.fullName || "Platform Super Admin"}
        userEmail={admin?.email || "admin@imperium.local"}
        userRole="Central Master Admin"
        onLogout={logout}
      >
        <div className="max-w-7xl mx-auto space-y-6 p-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
                <FlaskConical className="w-6 h-6 text-blue-600" />
                Central Master Test Catalogue
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Maintain standard testing catalog blueprints distributed across licensed laboratory
                tenants.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-sm disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? "animate-spin" : ""}`} />
                Refresh
              </button>
              <button
                type="button"
                onClick={() => setIsModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-blue-600 rounded-lg hover:bg-blue-700 transition shadow-sm"
              >
                <Plus className="w-4 h-4" />
                Add Master Test
              </button>
            </div>
          </div>

          {/* Filters Bar */}
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
            <div className="relative w-full md:w-80">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                placeholder="Search by code or title..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white text-slate-900"
              />
            </div>

            <div className="flex items-center gap-3 w-full md:w-auto">
              <div className="flex items-center gap-1.5 text-xs text-slate-500">
                <Filter className="w-3.5 h-3.5 text-slate-400" />
                <span>Discipline:</span>
              </div>
              <select
                value={disciplineFilter}
                onChange={(e) => {
                  setDisciplineFilter(e.target.value);
                  setPage(1);
                }}
                className="text-xs border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <option value="ALL">All Disciplines</option>
                <option value="MECHANICAL">Mechanical</option>
                <option value="CHEMICAL">Chemical</option>
                <option value="CIVIL_CONSTRUCTION">Civil Construction</option>
                <option value="NON_DESTRUCTIVE">Non-Destructive</option>
                <option value="BIOLOGICAL">Biological</option>
                <option value="ELECTRICAL">Electrical</option>
                <option value="OTHER">Other</option>
              </select>
            </div>
          </div>

          {/* Table */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <DataTable
              columns={columns}
              data={testsData?.items || []}
              isLoading={isLoading}
              emptyTitle="No master tests found"
              emptyDescription="No master tests match your search criteria."
            />

            {/* Pagination */}
            {testsData && testsData.total > 0 && (
              <div className="px-6 py-4 border-t border-slate-200 flex items-center justify-between text-xs text-slate-500 bg-slate-50/50">
                <span>
                  Showing {Math.min((page - 1) * pageSize + 1, testsData.total)} to{" "}
                  {Math.min(page * pageSize, testsData.total)} of {testsData.total} tests
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="px-3 py-1.5 bg-white border border-slate-300 rounded hover:bg-slate-50 disabled:opacity-50"
                  >
                    Previous
                  </button>
                  <span className="font-semibold text-slate-700">
                    {page} / {testsData.total_pages || 1}
                  </span>
                  <button
                    type="button"
                    disabled={page >= (testsData.total_pages || 1)}
                    onClick={() => setPage((p) => p + 1)}
                    className="px-3 py-1.5 bg-white border border-slate-300 rounded hover:bg-slate-50 disabled:opacity-50"
                  >
                    Next
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Create Master Test Modal */}
        {isModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150">
              <div className="flex items-center justify-between pb-4 border-b border-slate-200">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <FlaskConical className="w-5 h-5 text-blue-600" />
                  Register Master Test Blueprint
                </h3>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleCreateTest} className="space-y-4 pt-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Test Code *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. MT-CUB-001"
                      value={formData.code}
                      onChange={(e) => setFormData({ ...formData, code: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 uppercase font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Discipline *
                    </label>
                    <select
                      value={formData.discipline}
                      onChange={(e) => setFormData({ ...formData, discipline: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value="MECHANICAL">Mechanical</option>
                      <option value="CHEMICAL">Chemical</option>
                      <option value="CIVIL_CONSTRUCTION">Civil Construction</option>
                      <option value="NON_DESTRUCTIVE">Non-Destructive</option>
                      <option value="BIOLOGICAL">Biological</option>
                      <option value="ELECTRICAL">Electrical</option>
                      <option value="OTHER">Other</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Test Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Compressive Strength of Concrete Specimens"
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Default Standard Code
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. IS 516 (Part 1/Sec 1)"
                      value={formData.default_standard_code}
                      onChange={(e) =>
                        setFormData({ ...formData, default_standard_code: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Turnaround (Days)
                    </label>
                    <input
                      type="number"
                      min={1}
                      max={365}
                      value={formData.default_turnaround_days}
                      onChange={(e) =>
                        setFormData({
                          ...formData,
                          default_turnaround_days: Number(e.target.value),
                        })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Sub-Discipline / Material Category
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Concrete & Cementitious Materials"
                    value={formData.sub_discipline}
                    onChange={(e) => setFormData({ ...formData, sub_discipline: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Description & Scope
                  </label>
                  <textarea
                    rows={2}
                    placeholder="Summary of the testing procedure and technical parameters..."
                    value={formData.description}
                    onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="flex items-center gap-2 pt-2">
                  <input
                    type="checkbox"
                    id="nabl_accredited"
                    checked={formData.nabl_accredited}
                    onChange={(e) =>
                      setFormData({ ...formData, nabl_accredited: e.target.checked })
                    }
                    className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                  />
                  <label htmlFor="nabl_accredited" className="text-xs text-slate-700 select-none">
                    Eligible for NABL ISO/IEC 17025 Accredited Scope
                  </label>
                </div>

                <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-200">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-sm disabled:opacity-50"
                  >
                    {isSubmitting ? "Creating..." : "Save Master Test"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </DashboardShell>
    </SuperAdminGuard>
  );
}
