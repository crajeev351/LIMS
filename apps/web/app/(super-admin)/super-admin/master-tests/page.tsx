"use client";

import { useState, useRef, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Award,
  BookOpen,
  Building2,
  Calculator,
  Check,
  ChevronDown,
  Clock,
  Edit,
  Filter,
  FlaskConical,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import type {
  MasterTestItem,
  FormulaItem,
  MasterDisciplineItem,
  MasterDepartmentItem,
  TestStandardItem,
} from "@lims/shared-types";

export default function MasterTestsPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [search, setSearch] = useState("");
  const [disciplineFilter, setDisciplineFilter] = useState("ALL");
  const [page, setPage] = useState(1);
  const pageSize = 10;
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSyncingLabs, setIsSyncingLabs] = useState(false);

  // Edit Modal State
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [selectedTest, setSelectedTest] = useState<MasterTestItem | null>(null);
  const [editFormData, setEditFormData] = useState({
    code: "",
    name: "",
    discipline: "MECHANICAL_CIVIL",
    department: "",
    sub_discipline: "",
    default_standard_code: "",
    default_turnaround_days: 7,
    nabl_accredited: true,
    description: "",
    formula_id: "",
    is_active: true,
    assign_to_all_labs: true,
  });

  // Edit Searchable Formula Dropdown state
  const [isEditFormulaDropdownOpen, setIsEditFormulaDropdownOpen] = useState(false);
  const [editFormulaSearchQuery, setEditFormulaSearchQuery] = useState("");
  const editFormulaDropdownRef = useRef<HTMLDivElement>(null);

  // Delete Confirmation State
  const [isDeleteDialogOpen, setIsDeleteDialogOpen] = useState(false);
  const [testToDelete, setTestToDelete] = useState<MasterTestItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  // Searchable Formula Dropdown state
  const [isFormulaDropdownOpen, setIsFormulaDropdownOpen] = useState(false);
  const [formulaSearchQuery, setFormulaSearchQuery] = useState("");
  const formulaDropdownRef = useRef<HTMLDivElement>(null);

  // Searchable Standard Code Dropdown state (Create Modal)
  const [isStandardDropdownOpen, setIsStandardDropdownOpen] = useState(false);
  const [standardSearchQuery, setStandardSearchQuery] = useState("");
  const standardDropdownRef = useRef<HTMLDivElement>(null);

  // Edit Searchable Standard Code Dropdown state (Edit Modal)
  const [isEditStandardDropdownOpen, setIsEditStandardDropdownOpen] = useState(false);
  const [editStandardSearchQuery, setEditStandardSearchQuery] = useState("");
  const editStandardDropdownRef = useRef<HTMLDivElement>(null);

  // Query platform calculation formulas for dropdown linking
  const { data: formulasData, isLoading: isLoadingFormulas } = useQuery({
    queryKey: ["super-admin", "formulas-dropdown"],
    queryFn: () => api.getSuperAdminFormulas({ is_active: true, page_size: 100 }),
  });

  // Query platform active disciplines dynamically
  const { data: disciplinesData } = useQuery({
    queryKey: ["super-admin", "disciplines-list"],
    queryFn: () => api.getDisciplines({ active_only: true }),
  });
  const disciplinesList: MasterDisciplineItem[] = disciplinesData || [];

  // Query platform active master departments dynamically
  const { data: departmentsData } = useQuery({
    queryKey: ["super-admin", "departments-list"],
    queryFn: () => api.getMasterDepartments({ active_only: true }),
  });
  const departmentsList: MasterDepartmentItem[] = departmentsData || [];

  // Query platform accredited testing standards dynamically from Standards & Methods
  const { data: standardsData } = useQuery({
    queryKey: ["super-admin", "standards-dropdown"],
    queryFn: () => api.getSuperAdminStandards({ status: "CURRENT" }),
  });
  const standardsList: TestStandardItem[] = standardsData || [];

  // Form state
  const [formData, setFormData] = useState({
    code: "",
    name: "",
    discipline: "MECHANICAL_CIVIL",
    department: "",
    sub_discipline: "",
    default_standard_code: "",
    default_turnaround_days: 7,
    nabl_accredited: true,
    description: "",
    formula_id: "",
    assign_to_all_labs: true,
  });

  const allFormulas: FormulaItem[] = formulasData?.items || (formulasData as any)?.formulas || [];

  const filteredFormulas = allFormulas.filter((f) => {
    const q = formulaSearchQuery.toLowerCase().trim();
    if (!q) return true;
    return (
      (f.name && f.name.toLowerCase().includes(q)) ||
      (f.code && f.code.toLowerCase().includes(q)) ||
      (f.return_unit && f.return_unit.toLowerCase().includes(q))
    );
  });

  const selectedFormula = allFormulas.find((f) => f.id === formData.formula_id);
  const selectedEditFormula = allFormulas.find((f) => f.id === editFormData.formula_id);

  const filteredEditFormulas = allFormulas.filter((f) => {
    const q = editFormulaSearchQuery.toLowerCase().trim();
    if (!q) return true;
    return (
      (f.name && f.name.toLowerCase().includes(q)) ||
      (f.code && f.code.toLowerCase().includes(q)) ||
      (f.return_unit && f.return_unit.toLowerCase().includes(q))
    );
  });

  const filteredStandards = standardsList.filter((s) => {
    const q = standardSearchQuery.toLowerCase().trim();
    if (!q) return true;
    return (
      (s.code && s.code.toLowerCase().includes(q)) ||
      (s.name && s.name.toLowerCase().includes(q)) ||
      (s.organization && s.organization.toLowerCase().includes(q))
    );
  });

  const filteredEditStandards = standardsList.filter((s) => {
    const q = editStandardSearchQuery.toLowerCase().trim();
    if (!q) return true;
    return (
      (s.code && s.code.toLowerCase().includes(q)) ||
      (s.name && s.name.toLowerCase().includes(q)) ||
      (s.organization && s.organization.toLowerCase().includes(q))
    );
  });

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        formulaDropdownRef.current &&
        !formulaDropdownRef.current.contains(event.target as Node)
      ) {
        setIsFormulaDropdownOpen(false);
      }
      if (
        editFormulaDropdownRef.current &&
        !editFormulaDropdownRef.current.contains(event.target as Node)
      ) {
        setIsEditFormulaDropdownOpen(false);
      }
      if (
        standardDropdownRef.current &&
        !standardDropdownRef.current.contains(event.target as Node)
      ) {
        setIsStandardDropdownOpen(false);
      }
      if (
        editStandardDropdownRef.current &&
        !editStandardDropdownRef.current.contains(event.target as Node)
      ) {
        setIsEditStandardDropdownOpen(false);
      }
    }
    if (
      isFormulaDropdownOpen ||
      isEditFormulaDropdownOpen ||
      isStandardDropdownOpen ||
      isEditStandardDropdownOpen
    ) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [
    isFormulaDropdownOpen,
    isEditFormulaDropdownOpen,
    isStandardDropdownOpen,
    isEditStandardDropdownOpen,
  ]);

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

  const masterTestsList: MasterTestItem[] = testsData?.items || (testsData as any)?.tests || [];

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
        department: formData.department.trim() || undefined,
        sub_discipline: formData.sub_discipline.trim() || undefined,
        default_standard_code: formData.default_standard_code.trim() || undefined,
        default_turnaround_days: Number(formData.default_turnaround_days),
        nabl_accredited: formData.nabl_accredited,
        description: formData.description.trim() || undefined,
        formula_id: formData.formula_id || undefined,
        assign_to_all_labs: formData.assign_to_all_labs,
      });

      toastSuccess("Master Test Created", `${formData.name} added to central catalogue.`);
      setIsModalOpen(false);
      setFormData({
        code: "",
        name: "",
        discipline: disciplinesList[0]?.code || "MECHANICAL_CIVIL",
        department: "",
        sub_discipline: "",
        default_standard_code: "",
        default_turnaround_days: 7,
        nabl_accredited: true,
        description: "",
        formula_id: "",
        assign_to_all_labs: true,
      });
      setIsFormulaDropdownOpen(false);
      setFormulaSearchQuery("");
      setIsStandardDropdownOpen(false);
      setStandardSearchQuery("");
      refetch();
    } catch (err: any) {
      toastError("Failed to Create Test", err?.message || "An error occurred.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const openEditModal = (test: MasterTestItem) => {
    setSelectedTest(test);
    setEditFormData({
      code: test.code,
      name: test.name,
      discipline: test.discipline,
      department: test.department || "",
      sub_discipline: test.sub_discipline || "",
      default_standard_code: test.default_standard_code || "",
      default_turnaround_days: test.default_turnaround_days || 7,
      nabl_accredited: test.nabl_accredited,
      description: test.description || "",
      formula_id: test.formula_id || "",
      is_active: test.is_active,
      assign_to_all_labs: true,
    });
    setEditFormulaSearchQuery("");
    setIsEditFormulaDropdownOpen(false);
    setEditStandardSearchQuery("");
    setIsEditStandardDropdownOpen(false);
    setIsEditModalOpen(true);
  };

  const handleUpdateTest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTest) return;
    if (!editFormData.name) {
      toastError("Validation Error", "Test name is required.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.updateSuperAdminMasterTest(selectedTest.id, {
        code: editFormData.code.toUpperCase().trim(),
        name: editFormData.name.trim(),
        discipline: editFormData.discipline,
        department: editFormData.department.trim() || undefined,
        sub_discipline: editFormData.sub_discipline.trim() || undefined,
        default_standard_code: editFormData.default_standard_code.trim() || undefined,
        default_turnaround_days: Number(editFormData.default_turnaround_days),
        nabl_accredited: editFormData.nabl_accredited,
        description: editFormData.description.trim() || undefined,
        formula_id: editFormData.formula_id || null,
        is_active: editFormData.is_active,
        assign_to_all_labs: editFormData.assign_to_all_labs,
      });

      toastSuccess("Master Test Updated", `${editFormData.name} updated successfully.`);
      setIsEditModalOpen(false);
      setSelectedTest(null);
      refetch();
    } catch (err: any) {
      toastError("Failed to Update Test", err?.message || "An error occurred.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSyncToAllLabs = async () => {
    try {
      setIsSyncingLabs(true);
      const summary = await api.syncSuperAdminMasterTestsToLabs();
      toastSuccess(
        "Synced Master Tests to Labs",
        `Processed ${summary.master_tests_synced} tests; enabled ${summary.enabled_tests_created} across ${summary.laboratories_updated} lab(s).`
      );
      refetch();
    } catch (err: any) {
      toastError("Sync Failed", err?.message || "Could not distribute master tests.");
    } finally {
      setIsSyncingLabs(false);
    }
  };

  const openDeleteDialog = (test: MasterTestItem) => {
    setTestToDelete(test);
    setIsDeleteDialogOpen(true);
  };

  const handleDeleteTest = async () => {
    if (!testToDelete) return;
    try {
      setIsDeleting(true);
      await api.deleteSuperAdminMasterTest(testToDelete.id);
      toastSuccess(
        "Master Test Deleted",
        `${testToDelete.name} (${testToDelete.code}) was removed.`
      );
      setIsDeleteDialogOpen(false);
      setTestToDelete(null);
      refetch();
    } catch (err: any) {
      toastError("Failed to Delete Test", err?.message || "An error occurred.");
    } finally {
      setIsDeleting(false);
    }
  };

  const columns: Column<MasterTestItem>[] = [
    {
      key: "code",
      header: "Test Code",
      className: "w-32 shrink-0",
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
      className: "min-w-[220px]",
      render: (test) => (
        <div>
          <div className="font-medium text-slate-900 text-sm">{test.name}</div>
          <div className="text-xs text-slate-500 flex items-center flex-wrap gap-1.5 mt-0.5">
            <span className="font-semibold text-blue-700 bg-blue-50 px-1.5 py-0.5 rounded text-[11px] border border-blue-100">
              {test.discipline.replace(/_/g, " ")}
            </span>
            {test.department && (
              <span className="text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded text-[11px] font-medium border border-emerald-200 flex items-center gap-1">
                <Building2 className="w-3 h-3 text-emerald-600" />
                {test.department}
              </span>
            )}
            {test.sub_discipline && <span>&bull; {test.sub_discipline}</span>}
          </div>
        </div>
      ),
    },
    {
      key: "formula",
      header: "Calculation Formula",
      className: "w-48 shrink-0",
      render: (test) =>
        test.formula_code || test.formula_name ? (
          <div className="flex items-center gap-1.5">
            <Calculator className="w-3.5 h-3.5 text-blue-600 shrink-0" />
            <div className="text-xs">
              <span className="font-mono font-semibold text-blue-700 bg-blue-50 px-1.5 py-0.5 rounded border border-blue-200">
                {test.formula_code}
              </span>
              {test.formula_name && (
                <span className="text-slate-600 block text-[11px] truncate max-w-[160px] mt-0.5">
                  {test.formula_name}
                </span>
              )}
            </div>
          </div>
        ) : (
          <span className="text-xs text-slate-400 italic">No formula linked</span>
        ),
    },
    {
      key: "default_standard_code",
      header: "Default Standard",
      className: "w-32 shrink-0",
      render: (test) => (
        <span className="text-xs font-mono text-slate-600">
          {test.default_standard_code || "—"}
        </span>
      ),
    },
    {
      key: "default_turnaround_days",
      header: "TAT (Days)",
      className: "w-24 shrink-0",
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
      className: "w-24 shrink-0",
      render: (test) => <StatusBadge status={test.is_active ? "ACTIVE" : "INACTIVE"} size="sm" />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      className: "w-36 min-w-[140px] shrink-0 text-right",
      render: (test) => (
        <div className="flex items-center justify-end gap-1.5">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              openEditModal(test);
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-blue-700 bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-md transition shadow-2xs"
            title="Edit Master Test"
          >
            <Edit className="w-3.5 h-3.5 text-blue-600" />
            <span>Edit</span>
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              openDeleteDialog(test);
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-red-700 bg-red-50 hover:bg-red-100 border border-red-200 rounded-md transition shadow-2xs"
            title="Delete Master Test"
          >
            <Trash2 className="w-3.5 h-3.5 text-red-600" />
            <span>Delete</span>
          </button>
        </div>
      ),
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
                onClick={handleSyncToAllLabs}
                disabled={isSyncingLabs}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg hover:bg-emerald-100 transition shadow-sm disabled:opacity-50"
              >
                <Building2 className={`w-3.5 h-3.5 ${isSyncingLabs ? "animate-pulse" : ""}`} />
                {isSyncingLabs ? "Syncing..." : "Sync All to Labs"}
              </button>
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
                onClick={() => {
                  setIsStandardDropdownOpen(false);
                  setStandardSearchQuery("");
                  setIsFormulaDropdownOpen(false);
                  setFormulaSearchQuery("");
                  setIsModalOpen(true);
                }}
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
                {disciplinesList.map((d) => (
                  <option key={d.code} value={d.code}>
                    {d.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Table */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <DataTable
              columns={columns}
              data={masterTestsList}
              isLoading={isLoading}
              emptyTitle="No master tests found"
              emptyDescription="No master tests match your search criteria."
              searchValue=""
              onRowClick={openEditModal}
            />

            {/* Pagination */}
            {testsData && (testsData.total > 0 || masterTestsList.length > 0) && (
              <div className="px-6 py-4 border-t border-slate-200 flex items-center justify-between text-xs text-slate-500 bg-slate-50/50">
                <span>
                  Showing{" "}
                  {Math.min((page - 1) * pageSize + 1, testsData.total || masterTestsList.length)}{" "}
                  to {Math.min(page * pageSize, testsData.total || masterTestsList.length)} of{" "}
                  {testsData.total || masterTestsList.length} tests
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
                    {page} /{" "}
                    {testsData.total_pages || Math.ceil(masterTestsList.length / pageSize) || 1}
                  </span>
                  <button
                    type="button"
                    disabled={
                      page >=
                      (testsData.total_pages || Math.ceil(masterTestsList.length / pageSize) || 1)
                    }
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
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4 overflow-y-auto">
            <div className="bg-white rounded-2xl max-w-2xl w-full my-auto shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150 flex flex-col max-h-[92vh]">
              {/* Modal Header */}
              <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 shrink-0">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <FlaskConical className="w-5 h-5 text-blue-600" />
                  Register Master Test Blueprint
                </h3>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1 rounded-md hover:bg-slate-100 transition"
                >
                  ✕
                </button>
              </div>

              {/* Form with scrollable body */}
              <form onSubmit={handleCreateTest} className="flex flex-col flex-1 overflow-hidden">
                <div className="p-6 space-y-4 overflow-y-auto flex-1">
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
                        {disciplinesList.map((d) => (
                          <option key={d.code} value={d.code}>
                            {d.name}
                          </option>
                        ))}
                        {disciplinesList.length === 0 && (
                          <option value="MECHANICAL_CIVIL">Mechanical / Civil Construction</option>
                        )}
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
                        Operating Department / Section
                      </label>
                      <select
                        value={formData.department}
                        onChange={(e) => setFormData({ ...formData, department: e.target.value })}
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                      >
                        <option value="">-- No Department Assigned --</option>
                        {departmentsList.map((dept) => (
                          <option key={dept.code} value={dept.name}>
                            {dept.name}
                          </option>
                        ))}
                        {!departmentsList.some((d) => d.code === "OTHER") && (
                          <option value="Other / Specialized Department">
                            Other / Specialized Department
                          </option>
                        )}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Sub-Discipline / Material Category
                      </label>
                      <input
                        type="text"
                        placeholder="e.g. Concrete & Cementitious Materials"
                        value={formData.sub_discipline}
                        onChange={(e) =>
                          setFormData({ ...formData, sub_discipline: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    {/* Searchable Default Standard Code Dropdown */}
                    <div className="relative" ref={standardDropdownRef}>
                      <div className="flex items-center justify-between mb-1">
                        <label className="block text-xs font-semibold text-slate-700">
                          Default Standard Code
                        </label>
                        <span className="text-[11px] text-slate-400">Optional</span>
                      </div>

                      {/* Dropdown Toggle Trigger Button */}
                      <button
                        type="button"
                        onClick={() => setIsStandardDropdownOpen((prev) => !prev)}
                        className={`w-full px-3 py-2 text-xs border rounded-lg flex items-center justify-between transition-all bg-white text-left ${
                          isStandardDropdownOpen
                            ? "border-blue-500 ring-2 ring-blue-500/20"
                            : "border-slate-300 hover:border-slate-400"
                        }`}
                      >
                        <div className="flex items-center gap-2 truncate pr-2">
                          <BookOpen
                            className={`w-4 h-4 shrink-0 ${
                              formData.default_standard_code ? "text-emerald-600" : "text-slate-400"
                            }`}
                          />
                          {formData.default_standard_code ? (
                            <span className="font-semibold text-slate-900 truncate font-mono">
                              {formData.default_standard_code}
                            </span>
                          ) : (
                            <span className="text-slate-400">
                              Select or type code (e.g. IS 3025, ASTM C39)...
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0 ml-1">
                          {formData.default_standard_code && (
                            <span
                              role="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setFormData({ ...formData, default_standard_code: "" });
                              }}
                              className="p-1 hover:bg-slate-100 rounded text-slate-400 hover:text-slate-600 cursor-pointer"
                              title="Clear standard code"
                            >
                              <X className="w-3.5 h-3.5" />
                            </span>
                          )}
                          <ChevronDown
                            className={`w-4 h-4 text-slate-400 transition-transform duration-150 ${
                              isStandardDropdownOpen ? "rotate-180 text-blue-600" : ""
                            }`}
                          />
                        </div>
                      </button>

                      {/* Popover Dropdown with Search Field */}
                      {isStandardDropdownOpen && (
                        <div className="absolute left-0 right-0 top-full mt-1.5 z-50 bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden animate-in fade-in zoom-in-95 duration-100">
                          {/* Search Input Field */}
                          <div className="p-2 border-b border-slate-100 bg-slate-50/70">
                            <div className="relative">
                              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                              <input
                                type="text"
                                autoFocus
                                placeholder="Search standard code or description..."
                                value={standardSearchQuery}
                                onChange={(e) => setStandardSearchQuery(e.target.value)}
                                className="w-full pl-8 pr-7 py-1.5 text-xs bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-1 focus:ring-blue-500 text-slate-900 placeholder:text-slate-400"
                              />
                              {standardSearchQuery && (
                                <button
                                  type="button"
                                  onClick={() => setStandardSearchQuery("")}
                                  className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                                >
                                  <X className="w-3 h-3" />
                                </button>
                              )}
                            </div>
                          </div>

                          <div className="p-1.5 px-3 flex items-center justify-between text-[11px] text-slate-400 border-b border-slate-50">
                            <span>{filteredStandards.length} standards available</span>
                            <span>Standards & Methods</span>
                          </div>

                          {/* Standards List */}
                          <div className="max-h-56 overflow-y-auto divide-y divide-slate-50 p-1">
                            {/* Allow typing custom standard code if typed */}
                            {standardSearchQuery.trim() &&
                              !standardsList.some(
                                (s) =>
                                  s.code.toLowerCase() === standardSearchQuery.trim().toLowerCase()
                              ) && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setFormData({
                                      ...formData,
                                      default_standard_code: standardSearchQuery
                                        .trim()
                                        .toUpperCase(),
                                    });
                                    setIsStandardDropdownOpen(false);
                                    setStandardSearchQuery("");
                                  }}
                                  className="w-full text-left p-2 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-xs font-semibold flex items-center justify-between gap-2 mb-1"
                                >
                                  <span>
                                    Use custom code: &quot;
                                    {standardSearchQuery.trim().toUpperCase()}&quot;
                                  </span>
                                  <Plus className="w-3.5 h-3.5" />
                                </button>
                              )}

                            {filteredStandards.length === 0 && !standardSearchQuery.trim() ? (
                              <div className="p-4 text-center text-xs text-slate-400">
                                No standards found in registry.
                              </div>
                            ) : filteredStandards.length === 0 ? (
                              <div className="p-3 text-center text-xs text-slate-400">
                                No standards match &quot;{standardSearchQuery}&quot;
                              </div>
                            ) : (
                              filteredStandards.map((std) => {
                                const isSelected = formData.default_standard_code === std.code;
                                return (
                                  <button
                                    key={std.id}
                                    type="button"
                                    onClick={() => {
                                      setFormData({ ...formData, default_standard_code: std.code });
                                      setIsStandardDropdownOpen(false);
                                      setStandardSearchQuery("");
                                    }}
                                    className={`w-full text-left p-2 rounded-lg transition-colors flex items-start justify-between gap-2 group ${
                                      isSelected ? "bg-blue-50/80" : "hover:bg-slate-50"
                                    }`}
                                  >
                                    <div className="space-y-0.5 min-w-0">
                                      <div className="flex items-center gap-1.5">
                                        <span className="font-mono text-xs font-bold text-slate-900 group-hover:text-blue-600">
                                          {std.code}
                                        </span>
                                        {std.organization && (
                                          <span className="text-[10px] bg-slate-100 text-slate-600 font-semibold px-1.5 py-0.2 rounded border border-slate-200">
                                            {std.organization}
                                          </span>
                                        )}
                                      </div>
                                      <div className="text-[11px] text-slate-500 line-clamp-1">
                                        {std.name}
                                      </div>
                                    </div>
                                    {isSelected && (
                                      <Check className="w-4 h-4 text-blue-600 shrink-0 mt-0.5" />
                                    )}
                                  </button>
                                );
                              })
                            )}
                          </div>
                        </div>
                      )}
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

                  {/* Searchable Calculation Formula Dropdown */}
                  <div className="relative" ref={formulaDropdownRef}>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-xs font-semibold text-slate-700">
                        Calculation Formula (Formulas Sandbox)
                      </label>
                      <span className="text-[11px] text-slate-400">Optional</span>
                    </div>

                    {/* Dropdown Toggle Trigger Button */}
                    <button
                      type="button"
                      onClick={() => setIsFormulaDropdownOpen((prev) => !prev)}
                      className={`w-full px-3 py-2 text-xs border rounded-lg flex items-center justify-between transition-all bg-white text-left ${
                        isFormulaDropdownOpen
                          ? "border-blue-500 ring-2 ring-blue-500/20"
                          : "border-slate-300 hover:border-slate-400"
                      }`}
                    >
                      <div className="flex items-center gap-2 truncate pr-2">
                        <Calculator
                          className={`w-4 h-4 shrink-0 ${
                            selectedFormula ? "text-blue-600" : "text-slate-400"
                          }`}
                        />
                        {selectedFormula ? (
                          <div className="flex items-center gap-2 truncate">
                            <span className="font-semibold text-slate-900 truncate">
                              {selectedFormula.name}
                            </span>
                            <span className="font-mono text-[10px] bg-blue-50 text-blue-700 px-1.5 py-0.5 rounded border border-blue-200 shrink-0 font-medium">
                              {selectedFormula.code}
                            </span>
                            {selectedFormula.return_unit && (
                              <span className="text-slate-400 text-[11px] shrink-0">
                                ({selectedFormula.return_unit})
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-slate-400">
                            Select formula from sandbox to link...
                          </span>
                        )}
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0 ml-1">
                        {selectedFormula && (
                          <span
                            role="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setFormData({ ...formData, formula_id: "" });
                            }}
                            className="p-1 hover:bg-slate-100 rounded text-slate-400 hover:text-slate-600 cursor-pointer"
                            title="Clear linked formula"
                          >
                            <X className="w-3.5 h-3.5" />
                          </span>
                        )}
                        <ChevronDown
                          className={`w-4 h-4 text-slate-400 transition-transform duration-150 ${
                            isFormulaDropdownOpen ? "rotate-180 text-blue-600" : ""
                          }`}
                        />
                      </div>
                    </button>

                    {/* Popover Dropdown with Search Bar */}
                    {isFormulaDropdownOpen && (
                      <div className="absolute left-0 right-0 top-full mt-1.5 z-50 bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden animate-in fade-in zoom-in-95 duration-100">
                        {/* Search Bar Input */}
                        <div className="p-2 border-b border-slate-100 bg-slate-50/70">
                          <div className="relative">
                            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                            <input
                              type="text"
                              autoFocus
                              placeholder="Search formula by name or formula code..."
                              value={formulaSearchQuery}
                              onChange={(e) => setFormulaSearchQuery(e.target.value)}
                              className="w-full pl-8 pr-7 py-1.5 text-xs bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-1 focus:ring-blue-500 text-slate-900 placeholder:text-slate-400"
                            />
                            {formulaSearchQuery && (
                              <button
                                type="button"
                                onClick={() => setFormulaSearchQuery("")}
                                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                              >
                                <X className="w-3 h-3" />
                              </button>
                            )}
                          </div>
                        </div>

                        {/* Dropdown Options List */}
                        <div className="max-h-52 overflow-y-auto divide-y divide-slate-100">
                          {/* Option to unlink / None */}
                          <button
                            type="button"
                            onClick={() => {
                              setFormData({ ...formData, formula_id: "" });
                              setIsFormulaDropdownOpen(false);
                              setFormulaSearchQuery("");
                            }}
                            className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between hover:bg-slate-50 transition ${
                              !formData.formula_id
                                ? "bg-blue-50/50 text-blue-700 font-semibold"
                                : "text-slate-500 italic"
                            }`}
                          >
                            <span>-- None (No formula linked) --</span>
                            {!formData.formula_id && (
                              <Check className="w-3.5 h-3.5 text-blue-600" />
                            )}
                          </button>

                          {isLoadingFormulas ? (
                            <div className="p-4 text-center text-xs text-slate-400">
                              Loading formulas from sandbox...
                            </div>
                          ) : filteredFormulas.length === 0 ? (
                            <div className="p-4 text-center text-xs text-slate-400">
                              No formulas found matching &quot;{formulaSearchQuery}&quot;
                            </div>
                          ) : (
                            filteredFormulas.map((formula) => {
                              const isSelected = formData.formula_id === formula.id;
                              return (
                                <button
                                  key={formula.id}
                                  type="button"
                                  onClick={() => {
                                    setFormData({ ...formData, formula_id: formula.id });
                                    setIsFormulaDropdownOpen(false);
                                    setFormulaSearchQuery("");
                                  }}
                                  className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between hover:bg-blue-50/60 transition group ${
                                    isSelected ? "bg-blue-50 text-blue-900" : "text-slate-800"
                                  }`}
                                >
                                  <div className="space-y-0.5 truncate pr-2">
                                    <div className="flex items-center gap-1.5 truncate">
                                      <span className="font-semibold group-hover:text-blue-700 transition truncate">
                                        {formula.name}
                                      </span>
                                      {formula.return_unit && (
                                        <span className="text-[10px] text-slate-400 font-medium shrink-0">
                                          ({formula.return_unit})
                                        </span>
                                      )}
                                    </div>
                                    <div className="flex items-center gap-2 text-[11px] text-slate-400 font-mono">
                                      <span className="bg-slate-100 text-slate-600 px-1 py-0.5 rounded border border-slate-200">
                                        {formula.code}
                                      </span>
                                      {formula.current_expression && (
                                        <span className="truncate max-w-[200px] text-slate-500 font-mono">
                                          {formula.current_expression}
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                  {isSelected && (
                                    <Check className="w-4 h-4 text-blue-600 shrink-0 ml-2" />
                                  )}
                                </button>
                              );
                            })
                          )}
                        </div>
                      </div>
                    )}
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

                  <div className="flex items-center gap-2 pt-1">
                    <input
                      type="checkbox"
                      id="assign_to_all_labs"
                      checked={formData.assign_to_all_labs}
                      onChange={(e) =>
                        setFormData({ ...formData, assign_to_all_labs: e.target.checked })
                      }
                      className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                    />
                    <label
                      htmlFor="assign_to_all_labs"
                      className="text-xs text-slate-700 select-none"
                    >
                      Assign & enable automatically in all active labs
                    </label>
                  </div>
                </div>

                {/* Fixed Footer: Always visible and never cut off */}
                <div className="flex items-center justify-end gap-3 px-6 py-3.5 bg-slate-50 border-t border-slate-200 shrink-0 rounded-b-2xl">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-200 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-sm disabled:opacity-50"
                  >
                    {isSubmitting ? "Creating..." : "Save Master Test"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Edit Master Test Modal */}
        {isEditModalOpen && selectedTest && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4 overflow-y-auto">
            <div className="bg-white rounded-2xl max-w-2xl w-full my-auto shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150 flex flex-col max-h-[92vh]">
              {/* Modal Header */}
              <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 shrink-0">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <Edit className="w-5 h-5 text-blue-600" />
                  Edit Master Test Blueprint: {selectedTest.code}
                </h3>
                <button
                  type="button"
                  onClick={() => {
                    setIsEditModalOpen(false);
                    setSelectedTest(null);
                  }}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1 rounded-md hover:bg-slate-100 transition"
                >
                  ✕
                </button>
              </div>

              {/* Form with scrollable body */}
              <form onSubmit={handleUpdateTest} className="flex flex-col flex-1 overflow-hidden">
                <div className="p-6 space-y-4 overflow-y-auto flex-1">
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Test Code *
                      </label>
                      <input
                        type="text"
                        required
                        placeholder="e.g. MT-CUB-001"
                        value={editFormData.code}
                        onChange={(e) => setEditFormData({ ...editFormData, code: e.target.value })}
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 uppercase font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Discipline *
                      </label>
                      <select
                        value={editFormData.discipline}
                        onChange={(e) =>
                          setEditFormData({ ...editFormData, discipline: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                      >
                        {disciplinesList.map((d) => (
                          <option key={d.code} value={d.code}>
                            {d.name}
                          </option>
                        ))}
                        {disciplinesList.length === 0 && (
                          <option value="MECHANICAL_CIVIL">Mechanical / Civil Construction</option>
                        )}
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
                      value={editFormData.name}
                      onChange={(e) => setEditFormData({ ...editFormData, name: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Operating Department / Section
                      </label>
                      <select
                        value={editFormData.department}
                        onChange={(e) =>
                          setEditFormData({ ...editFormData, department: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                      >
                        <option value="">-- No Department Assigned --</option>
                        {departmentsList.map((dept) => (
                          <option key={dept.code} value={dept.name}>
                            {dept.name}
                          </option>
                        ))}
                        {!departmentsList.some((d) => d.code === "OTHER") && (
                          <option value="Other / Specialized Department">
                            Other / Specialized Department
                          </option>
                        )}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Sub-Discipline / Material Category
                      </label>
                      <input
                        type="text"
                        placeholder="e.g. Concrete & Cementitious Materials"
                        value={editFormData.sub_discipline}
                        onChange={(e) =>
                          setEditFormData({ ...editFormData, sub_discipline: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    {/* Searchable Default Standard Code Dropdown (Edit) */}
                    <div className="relative" ref={editStandardDropdownRef}>
                      <div className="flex items-center justify-between mb-1">
                        <label className="block text-xs font-semibold text-slate-700">
                          Default Standard Code
                        </label>
                        <span className="text-[11px] text-slate-400">Optional</span>
                      </div>

                      {/* Dropdown Toggle Trigger Button */}
                      <button
                        type="button"
                        onClick={() => setIsEditStandardDropdownOpen((prev) => !prev)}
                        className={`w-full px-3 py-2 text-xs border rounded-lg flex items-center justify-between transition-all bg-white text-left ${
                          isEditStandardDropdownOpen
                            ? "border-blue-500 ring-2 ring-blue-500/20"
                            : "border-slate-300 hover:border-slate-400"
                        }`}
                      >
                        <div className="flex items-center gap-2 truncate pr-2">
                          <BookOpen
                            className={`w-4 h-4 shrink-0 ${
                              editFormData.default_standard_code
                                ? "text-emerald-600"
                                : "text-slate-400"
                            }`}
                          />
                          {editFormData.default_standard_code ? (
                            <span className="font-semibold text-slate-900 truncate font-mono">
                              {editFormData.default_standard_code}
                            </span>
                          ) : (
                            <span className="text-slate-400">
                              Select or type code (e.g. IS 3025, ASTM C39)...
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0 ml-1">
                          {editFormData.default_standard_code && (
                            <span
                              role="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setEditFormData({
                                  ...editFormData,
                                  default_standard_code: "",
                                });
                              }}
                              className="p-1 hover:bg-slate-100 rounded text-slate-400 hover:text-slate-600 cursor-pointer"
                              title="Clear standard code"
                            >
                              <X className="w-3.5 h-3.5" />
                            </span>
                          )}
                          <ChevronDown
                            className={`w-4 h-4 text-slate-400 transition-transform duration-150 ${
                              isEditStandardDropdownOpen ? "rotate-180 text-blue-600" : ""
                            }`}
                          />
                        </div>
                      </button>

                      {/* Popover Dropdown with Search Field */}
                      {isEditStandardDropdownOpen && (
                        <div className="absolute left-0 right-0 top-full mt-1.5 z-50 bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden animate-in fade-in zoom-in-95 duration-100">
                          {/* Search Input Field */}
                          <div className="p-2 border-b border-slate-100 bg-slate-50/70">
                            <div className="relative">
                              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                              <input
                                type="text"
                                autoFocus
                                placeholder="Search standard code or description..."
                                value={editStandardSearchQuery}
                                onChange={(e) => setEditStandardSearchQuery(e.target.value)}
                                className="w-full pl-8 pr-7 py-1.5 text-xs bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-1 focus:ring-blue-500 text-slate-900 placeholder:text-slate-400"
                              />
                              {editStandardSearchQuery && (
                                <button
                                  type="button"
                                  onClick={() => setEditStandardSearchQuery("")}
                                  className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                                >
                                  <X className="w-3 h-3" />
                                </button>
                              )}
                            </div>
                          </div>

                          <div className="p-1.5 px-3 flex items-center justify-between text-[11px] text-slate-400 border-b border-slate-50">
                            <span>{filteredEditStandards.length} standards available</span>
                            <span>Standards & Methods</span>
                          </div>

                          {/* Standards List */}
                          <div className="max-h-56 overflow-y-auto divide-y divide-slate-50 p-1">
                            {/* Allow typing custom standard code if typed */}
                            {editStandardSearchQuery.trim() &&
                              !standardsList.some(
                                (s) =>
                                  s.code.toLowerCase() ===
                                  editStandardSearchQuery.trim().toLowerCase()
                              ) && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setEditFormData({
                                      ...editFormData,
                                      default_standard_code: editStandardSearchQuery
                                        .trim()
                                        .toUpperCase(),
                                    });
                                    setIsEditStandardDropdownOpen(false);
                                    setEditStandardSearchQuery("");
                                  }}
                                  className="w-full text-left p-2 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-xs font-semibold flex items-center justify-between gap-2 mb-1"
                                >
                                  <span>
                                    Use custom code: &quot;
                                    {editStandardSearchQuery.trim().toUpperCase()}&quot;
                                  </span>
                                  <Plus className="w-3.5 h-3.5" />
                                </button>
                              )}

                            {filteredEditStandards.length === 0 &&
                            !editStandardSearchQuery.trim() ? (
                              <div className="p-4 text-center text-xs text-slate-400">
                                No standards found in registry.
                              </div>
                            ) : filteredEditStandards.length === 0 ? (
                              <div className="p-3 text-center text-xs text-slate-400">
                                No standards match &quot;{editStandardSearchQuery}&quot;
                              </div>
                            ) : (
                              filteredEditStandards.map((std) => {
                                const isSelected = editFormData.default_standard_code === std.code;
                                return (
                                  <button
                                    key={std.id}
                                    type="button"
                                    onClick={() => {
                                      setEditFormData({
                                        ...editFormData,
                                        default_standard_code: std.code,
                                      });
                                      setIsEditStandardDropdownOpen(false);
                                      setEditStandardSearchQuery("");
                                    }}
                                    className={`w-full text-left p-2 rounded-lg transition-colors flex items-start justify-between gap-2 group ${
                                      isSelected ? "bg-blue-50/80" : "hover:bg-slate-50"
                                    }`}
                                  >
                                    <div className="space-y-0.5 min-w-0">
                                      <div className="flex items-center gap-1.5">
                                        <span className="font-mono text-xs font-bold text-slate-900 group-hover:text-blue-600">
                                          {std.code}
                                        </span>
                                        {std.organization && (
                                          <span className="text-[10px] bg-slate-100 text-slate-600 font-semibold px-1.5 py-0.2 rounded border border-slate-200">
                                            {std.organization}
                                          </span>
                                        )}
                                      </div>
                                      <div className="text-[11px] text-slate-500 line-clamp-1">
                                        {std.name}
                                      </div>
                                    </div>
                                    {isSelected && (
                                      <Check className="w-4 h-4 text-blue-600 shrink-0 mt-0.5" />
                                    )}
                                  </button>
                                );
                              })
                            )}
                          </div>
                        </div>
                      )}
                    </div>

                    <div>
                      <div className="flex items-center justify-between mb-1">
                        <label className="block text-xs font-semibold text-slate-700">
                          Committed Turnaround
                        </label>
                        <span className="text-[11px] text-slate-400">Days</span>
                      </div>
                      <div className="relative">
                        <input
                          type="number"
                          min={1}
                          max={365}
                          required
                          value={editFormData.default_turnaround_days}
                          onChange={(e) =>
                            setEditFormData({
                              ...editFormData,
                              default_turnaround_days: parseInt(e.target.value) || 1,
                            })
                          }
                          className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                        <span className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slate-400 pointer-events-none">
                          Days
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Calculation Formula Selector */}
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-xs font-semibold text-slate-700">
                        Calculation Formula (Formulas Sandbox)
                      </label>
                      <span className="text-[11px] text-slate-400">Optional</span>
                    </div>

                    <div className="relative" ref={editFormulaDropdownRef}>
                      <div
                        onClick={() => setIsEditFormulaDropdownOpen(!isEditFormulaDropdownOpen)}
                        className={`w-full px-3 py-2 text-xs border rounded-lg cursor-pointer flex items-center justify-between transition bg-white ${
                          isEditFormulaDropdownOpen
                            ? "border-blue-500 ring-2 ring-blue-500"
                            : "border-slate-300 hover:border-slate-400"
                        }`}
                      >
                        {selectedEditFormula ? (
                          <div className="flex items-center gap-2 overflow-hidden">
                            <Calculator className="w-4 h-4 text-blue-600 shrink-0" />
                            <div className="truncate">
                              <span className="font-semibold text-slate-800">
                                {selectedEditFormula.name}
                              </span>
                              <span className="font-mono text-slate-500 ml-1.5 text-[11px]">
                                ({selectedEditFormula.code})
                              </span>
                            </div>
                          </div>
                        ) : (
                          <span className="text-slate-400">
                            -- No Formula Linked (Click to select) --
                          </span>
                        )}
                        <div className="flex items-center gap-1">
                          {selectedEditFormula && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setEditFormData({ ...editFormData, formula_id: "" });
                              }}
                              className="p-0.5 hover:bg-slate-100 rounded text-slate-400 hover:text-slate-600 mr-1"
                              title="Unlink Formula"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          )}
                          <ChevronDown
                            className={`w-4 h-4 text-slate-400 transition-transform duration-150 ${
                              isEditFormulaDropdownOpen ? "rotate-180" : ""
                            }`}
                          />
                        </div>
                      </div>

                      {isEditFormulaDropdownOpen && (
                        <div className="absolute z-20 left-0 right-0 mt-1 bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden max-h-60 flex flex-col animate-in fade-in zoom-in-95 duration-100">
                          <div className="p-2 border-b border-slate-100 bg-slate-50">
                            <div className="relative">
                              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
                              <input
                                type="text"
                                placeholder="Search formulas by name, code or unit..."
                                value={editFormulaSearchQuery}
                                onChange={(e) => setEditFormulaSearchQuery(e.target.value)}
                                className="w-full pl-8 pr-3 py-1.5 text-xs bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-blue-500"
                                onClick={(e) => e.stopPropagation()}
                                autoFocus
                              />
                            </div>
                          </div>

                          <div className="overflow-y-auto flex-1 divide-y divide-slate-50">
                            <div
                              onClick={() => {
                                setEditFormData({ ...editFormData, formula_id: "" });
                                setIsEditFormulaDropdownOpen(false);
                              }}
                              className={`p-2.5 text-xs cursor-pointer hover:bg-slate-50 flex items-center justify-between text-slate-500 italic ${
                                !editFormData.formula_id
                                  ? "bg-blue-50/50 font-semibold text-blue-700"
                                  : ""
                              }`}
                            >
                              <span>-- No Formula Linked (Unlinked) --</span>
                              {!editFormData.formula_id && (
                                <Check className="w-3.5 h-3.5 text-blue-600" />
                              )}
                            </div>

                            {filteredEditFormulas.length === 0 ? (
                              <div className="p-4 text-center text-xs text-slate-400">
                                No formulas found matching &ldquo;{editFormulaSearchQuery}&rdquo;
                              </div>
                            ) : (
                              filteredEditFormulas.map((f) => {
                                const isSelected = editFormData.formula_id === f.id;
                                return (
                                  <div
                                    key={f.id}
                                    onClick={() => {
                                      setEditFormData({ ...editFormData, formula_id: f.id });
                                      setIsEditFormulaDropdownOpen(false);
                                    }}
                                    className={`p-2.5 text-xs cursor-pointer hover:bg-blue-50/40 flex items-center justify-between transition ${
                                      isSelected
                                        ? "bg-blue-50 font-semibold text-blue-900"
                                        : "text-slate-800"
                                    }`}
                                  >
                                    <div>
                                      <div className="flex items-center gap-1.5">
                                        <span className="font-medium">{f.name}</span>
                                        <span className="font-mono text-[10px] text-blue-600 bg-blue-100/60 px-1.5 py-0.2 rounded border border-blue-200">
                                          {f.code}
                                        </span>
                                      </div>
                                      <div className="text-[11px] text-slate-400 mt-0.5">
                                        Return unit: {f.return_unit || "—"} | Expression:{" "}
                                        {f.current_expression || "—"}
                                      </div>
                                    </div>
                                    {isSelected && (
                                      <Check className="w-4 h-4 text-blue-600 shrink-0" />
                                    )}
                                  </div>
                                );
                              })
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Description & Scope
                    </label>
                    <textarea
                      rows={2}
                      placeholder="Summary of the testing procedure and technical parameters..."
                      value={editFormData.description}
                      onChange={(e) =>
                        setEditFormData({ ...editFormData, description: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-4 pt-2">
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="edit_nabl_accredited"
                        checked={editFormData.nabl_accredited}
                        onChange={(e) =>
                          setEditFormData({
                            ...editFormData,
                            nabl_accredited: e.target.checked,
                          })
                        }
                        className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                      />
                      <label
                        htmlFor="edit_nabl_accredited"
                        className="text-xs text-slate-700 select-none"
                      >
                        NABL ISO/IEC 17025 Scope
                      </label>
                    </div>

                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="edit_is_active"
                        checked={editFormData.is_active}
                        onChange={(e) =>
                          setEditFormData({
                            ...editFormData,
                            is_active: e.target.checked,
                          })
                        }
                        className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                      />
                      <label
                        htmlFor="edit_is_active"
                        className="text-xs text-slate-700 select-none"
                      >
                        Active Operational Status
                      </label>
                    </div>

                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="edit_assign_to_all_labs"
                        checked={editFormData.assign_to_all_labs}
                        onChange={(e) =>
                          setEditFormData({
                            ...editFormData,
                            assign_to_all_labs: e.target.checked,
                          })
                        }
                        className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                      />
                      <label
                        htmlFor="edit_assign_to_all_labs"
                        className="text-xs text-slate-700 select-none"
                      >
                        Assign & enable automatically in all active labs
                      </label>
                    </div>
                  </div>
                </div>

                {/* Fixed Footer */}
                <div className="flex items-center justify-end gap-3 px-6 py-3.5 bg-slate-50 border-t border-slate-200 shrink-0 rounded-b-2xl">
                  <button
                    type="button"
                    onClick={() => {
                      setIsEditModalOpen(false);
                      setSelectedTest(null);
                    }}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-200 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-sm disabled:opacity-50"
                  >
                    {isSubmitting ? "Saving..." : "Save Changes"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Delete Master Test Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={isDeleteDialogOpen}
          onClose={() => {
            setIsDeleteDialogOpen(false);
            setTestToDelete(null);
          }}
          onConfirm={handleDeleteTest}
          title="Delete Master Test Blueprint"
          description={`Are you sure you want to delete "${testToDelete?.name}" (${testToDelete?.code}) from the platform master catalogue? This action cannot be undone.`}
          confirmText={isDeleting ? "Deleting..." : "Delete Master Test"}
          variant="danger"
          isLoading={isDeleting}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
