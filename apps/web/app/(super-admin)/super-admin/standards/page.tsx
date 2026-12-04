"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  Edit,
  FileCheck2,
  Filter,
  Layers,
  Plus,
  RefreshCw,
  Search,
  Trash2,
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
import type { TestStandardItem, TestMethodItem } from "@lims/shared-types";

export default function StandardsAndMethodsPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [activeTab, setActiveTab] = useState<"standards" | "methods">("standards");
  const [search, setSearch] = useState("");
  const [orgFilter, setOrgFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");

  // Creation Modals
  const [isStandardModalOpen, setIsStandardModalOpen] = useState(false);
  const [isMethodModalOpen, setIsMethodModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Edit Standard Modal State
  const [isEditStandardModalOpen, setIsEditStandardModalOpen] = useState(false);
  const [selectedStandard, setSelectedStandard] = useState<TestStandardItem | null>(null);
  const [editStdForm, setEditStdForm] = useState({
    code: "",
    name: "",
    organization: "BIS",
    year: "2021",
    status: "CURRENT",
    description: "",
    is_active: true,
  });

  // Delete Standard State
  const [isDeleteStandardDialogOpen, setIsDeleteStandardDialogOpen] = useState(false);
  const [standardToDelete, setStandardToDelete] = useState<TestStandardItem | null>(null);

  // Edit Method Modal State
  const [isEditMethodModalOpen, setIsEditMethodModalOpen] = useState(false);
  const [selectedMethod, setSelectedMethod] = useState<TestMethodItem | null>(null);
  const [editMethodForm, setEditMethodForm] = useState({
    code: "",
    name: "",
    apparatus_required: "",
    sample_preparation: "",
    description: "",
    is_active: true,
  });

  // Delete Method State
  const [isDeleteMethodDialogOpen, setIsDeleteMethodDialogOpen] = useState(false);
  const [methodToDelete, setMethodToDelete] = useState<TestMethodItem | null>(null);

  const [isDeleting, setIsDeleting] = useState(false);

  // Standard form
  const [stdForm, setStdForm] = useState({
    code: "",
    name: "",
    organization: "BIS",
    year: "2021",
    status: "CURRENT",
    description: "",
  });

  // Method form
  const [methodForm, setMethodForm] = useState({
    standard_id: "",
    code: "",
    name: "",
    apparatus_required: "",
    sample_preparation: "",
    description: "",
  });

  // Query standards
  const {
    data: standards = [],
    isLoading: isStandardsLoading,
    refetch: refetchStandards,
    isFetching: isStandardsFetching,
  } = useQuery({
    queryKey: ["super-admin", "standards", { search, orgFilter, statusFilter }],
    queryFn: () =>
      api.getSuperAdminStandards({
        search: search.trim() || undefined,
        organization: orgFilter !== "ALL" ? orgFilter : undefined,
        status: statusFilter !== "ALL" ? statusFilter : undefined,
      }),
  });

  // Query methods
  const {
    data: methods = [],
    isLoading: isMethodsLoading,
    refetch: refetchMethods,
    isFetching: isMethodsFetching,
  } = useQuery({
    queryKey: ["super-admin", "methods", { search }],
    queryFn: () =>
      api.getSuperAdminMethods({
        search: search.trim() || undefined,
      }),
  });

  const handleCreateStandard = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!stdForm.code || !stdForm.name) {
      toastError("Validation Error", "Standard code and name are required.");
      return;
    }
    try {
      setIsSubmitting(true);
      await api.createSuperAdminStandard({
        code: stdForm.code.trim(),
        name: stdForm.name.trim(),
        organization: stdForm.organization.trim().toUpperCase(),
        year: stdForm.year.trim() || undefined,
        status: stdForm.status,
        description: stdForm.description.trim() || undefined,
      });
      toastSuccess("Standard Registered", `${stdForm.code} added to platform masters.`);
      setIsStandardModalOpen(false);
      setStdForm({
        code: "",
        name: "",
        organization: "BIS",
        year: "2021",
        status: "CURRENT",
        description: "",
      });
      refetchStandards();
    } catch (err: any) {
      toastError("Failed to Create Standard", err?.message || "An error occurred.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCreateMethod = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!methodForm.standard_id || !methodForm.code || !methodForm.name) {
      toastError("Validation Error", "Parent standard, method code, and name are required.");
      return;
    }
    try {
      setIsSubmitting(true);
      await api.createSuperAdminMethod(methodForm.standard_id, {
        standard_id: methodForm.standard_id,
        code: methodForm.code.trim(),
        name: methodForm.name.trim(),
        apparatus_required: methodForm.apparatus_required.trim() || undefined,
        sample_preparation: methodForm.sample_preparation.trim() || undefined,
        description: methodForm.description.trim() || undefined,
      });
      toastSuccess("Method Registered", `${methodForm.code} added under selected standard.`);
      setIsMethodModalOpen(false);
      setMethodForm({
        standard_id: "",
        code: "",
        name: "",
        apparatus_required: "",
        sample_preparation: "",
        description: "",
      });
      refetchMethods();
      refetchStandards();
    } catch (err: any) {
      toastError("Failed to Create Method", err?.message || "An error occurred.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const openAddMethodModal = (s: TestStandardItem) => {
    setMethodForm({
      standard_id: s.id,
      code: "",
      name: "",
      apparatus_required: "",
      sample_preparation: "",
      description: "",
    });
    setIsMethodModalOpen(true);
  };

  const openEditStandardModal = (s: TestStandardItem) => {
    setSelectedStandard(s);
    setEditStdForm({
      code: s.code,
      name: s.name,
      organization: s.organization,
      year: s.year || "",
      status: s.status || "CURRENT",
      description: s.description || "",
      is_active: s.is_active,
    });
    setIsEditStandardModalOpen(true);
  };

  const handleUpdateStandard = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedStandard) return;
    if (!editStdForm.code || !editStdForm.name) {
      toastError("Validation Error", "Standard code and name are required.");
      return;
    }
    try {
      setIsSubmitting(true);
      await api.updateSuperAdminStandard(selectedStandard.id, {
        code: editStdForm.code.trim(),
        name: editStdForm.name.trim(),
        organization: editStdForm.organization.trim().toUpperCase(),
        year: editStdForm.year.trim() || undefined,
        status: editStdForm.status,
        description: editStdForm.description.trim() || undefined,
        is_active: editStdForm.is_active,
      });
      toastSuccess("Standard Updated", `${editStdForm.code} specifications updated.`);
      setIsEditStandardModalOpen(false);
      setSelectedStandard(null);
      refetchStandards();
    } catch (err: any) {
      toastError("Update Failed", err?.message || "Failed to update standard.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const openDeleteStandardDialog = (s: TestStandardItem) => {
    setStandardToDelete(s);
    setIsDeleteStandardDialogOpen(true);
  };

  const handleDeleteStandard = async () => {
    if (!standardToDelete) return;
    try {
      setIsDeleting(true);
      await api.deleteSuperAdminStandard(standardToDelete.id);
      toastSuccess(
        "Standard Deleted",
        `Standard ${standardToDelete.code} was removed from platform masters.`
      );
      setIsDeleteStandardDialogOpen(false);
      setStandardToDelete(null);
      refetchStandards();
    } catch (err: any) {
      toastError("Delete Failed", err?.message || "Failed to delete standard.");
    } finally {
      setIsDeleting(false);
    }
  };

  const openEditMethodModal = (m: TestMethodItem) => {
    setSelectedMethod(m);
    setEditMethodForm({
      code: m.code,
      name: m.name,
      apparatus_required: m.apparatus_required || "",
      sample_preparation: m.sample_preparation || "",
      description: m.description || "",
      is_active: m.is_active,
    });
    setIsEditMethodModalOpen(true);
  };

  const handleUpdateMethod = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedMethod) return;
    if (!editMethodForm.code || !editMethodForm.name) {
      toastError("Validation Error", "Method clause and name are required.");
      return;
    }
    try {
      setIsSubmitting(true);
      await api.updateSuperAdminMethod(selectedMethod.id, {
        code: editMethodForm.code.trim(),
        name: editMethodForm.name.trim(),
        apparatus_required: editMethodForm.apparatus_required.trim() || undefined,
        sample_preparation: editMethodForm.sample_preparation.trim() || undefined,
        description: editMethodForm.description.trim() || undefined,
        is_active: editMethodForm.is_active,
      });
      toastSuccess("Method Updated", `${editMethodForm.code} procedure updated.`);
      setIsEditMethodModalOpen(false);
      setSelectedMethod(null);
      refetchMethods();
    } catch (err: any) {
      toastError("Update Failed", err?.message || "Failed to update method.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const openDeleteMethodDialog = (m: TestMethodItem) => {
    setMethodToDelete(m);
    setIsDeleteMethodDialogOpen(true);
  };

  const handleDeleteMethod = async () => {
    if (!methodToDelete) return;
    try {
      setIsDeleting(true);
      await api.deleteSuperAdminMethod(methodToDelete.id);
      toastSuccess("Method Deleted", `Method clause ${methodToDelete.code} was removed.`);
      setIsDeleteMethodDialogOpen(false);
      setMethodToDelete(null);
      refetchMethods();
      refetchStandards();
    } catch (err: any) {
      toastError("Delete Failed", err?.message || "Failed to delete method.");
    } finally {
      setIsDeleting(false);
    }
  };

  const standardColumns: Column<TestStandardItem>[] = [
    {
      key: "code",
      header: "Standard Code",
      className: "w-40 font-mono shrink-0",
      render: (s) => (
        <span className="font-mono font-semibold text-xs text-blue-700 bg-blue-50 border border-blue-200 px-2 py-0.5 rounded">
          {s.code}
        </span>
      ),
    },
    {
      key: "name",
      header: "Title & Scope",
      className: "min-w-[220px]",
      render: (s) => (
        <div>
          <div className="font-medium text-slate-900 text-sm">{s.name}</div>
          {s.description && (
            <div className="text-xs text-slate-500 line-clamp-1 mt-0.5">{s.description}</div>
          )}
        </div>
      ),
    },
    {
      key: "organization",
      header: "Publishing Body",
      className: "w-32 shrink-0",
      render: (s) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold bg-slate-100 text-slate-700">
          {s.organization} {s.year ? `(${s.year})` : ""}
        </span>
      ),
    },
    {
      key: "methods_count",
      header: "Procedures",
      className: "w-28 shrink-0",
      render: (s) => (
        <span className="text-xs text-slate-600 font-medium">
          {s.methods_count || 0} method{s.methods_count === 1 ? "" : "s"}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      className: "w-24 shrink-0",
      render: (s) => <StatusBadge status={s.status} size="sm" />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      className: "w-52 min-w-[210px] shrink-0 text-right",
      render: (s) => (
        <div className="flex items-center justify-end gap-1.5">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              openAddMethodModal(s);
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-emerald-700 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 rounded-md transition shadow-2xs"
            title="Add Procedure/Method under this standard"
          >
            <Plus className="w-3.5 h-3.5 text-emerald-600" />
            <span>+ Method</span>
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              openEditStandardModal(s);
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-blue-700 bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-md transition shadow-2xs"
            title="Edit Standard"
          >
            <Edit className="w-3.5 h-3.5 text-blue-600" />
            <span>Edit</span>
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              openDeleteStandardDialog(s);
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-red-700 bg-red-50 hover:bg-red-100 border border-red-200 rounded-md transition shadow-2xs"
            title="Delete Standard"
          >
            <Trash2 className="w-3.5 h-3.5 text-red-600" />
            <span>Delete</span>
          </button>
        </div>
      ),
    },
  ];

  const methodColumns: Column<TestMethodItem>[] = [
    {
      key: "code",
      header: "Method Clause",
      className: "w-36 font-mono shrink-0",
      render: (m) => (
        <span className="font-mono font-semibold text-xs text-indigo-700 bg-indigo-50 border border-indigo-200 px-2 py-0.5 rounded">
          {m.code}
        </span>
      ),
    },
    {
      key: "standard_code",
      header: "Parent Standard",
      className: "w-36 font-mono shrink-0",
      render: (m) => (
        <span className="text-xs font-mono font-medium text-slate-700">
          {m.standard_code || "—"}
        </span>
      ),
    },
    {
      key: "name",
      header: "Method Name",
      className: "min-w-[220px]",
      render: (m) => (
        <div>
          <div className="font-medium text-slate-900 text-sm">{m.name}</div>
          {m.apparatus_required && (
            <div className="text-xs text-slate-500 mt-0.5">
              <span className="font-semibold text-slate-600">Apparatus:</span>{" "}
              {m.apparatus_required}
            </div>
          )}
        </div>
      ),
    },
    {
      key: "is_active",
      header: "Status",
      className: "w-24 shrink-0",
      render: (m) => <StatusBadge status={m.is_active ? "ACTIVE" : "INACTIVE"} size="sm" />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      className: "w-36 min-w-[140px] shrink-0 text-right",
      render: (m) => (
        <div className="flex items-center justify-end gap-1.5">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              openEditMethodModal(m);
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-blue-700 bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-md transition shadow-2xs"
            title="Edit Method"
          >
            <Edit className="w-3.5 h-3.5 text-blue-600" />
            <span>Edit</span>
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              openDeleteMethodDialog(m);
            }}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-red-700 bg-red-50 hover:bg-red-100 border border-red-200 rounded-md transition shadow-2xs"
            title="Delete Method"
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
                <BookOpen className="w-6 h-6 text-blue-600" />
                Standards & Testing Methods Master
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Authoritative testing specifications (IS, ASTM, ISO, BS) and standardized analytical
                procedures.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => {
                  refetchStandards();
                  refetchMethods();
                }}
                disabled={isStandardsFetching || isMethodsFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-sm disabled:opacity-50"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${
                    isStandardsFetching || isMethodsFetching ? "animate-spin" : ""
                  }`}
                />
                Refresh
              </button>
              {activeTab === "standards" ? (
                <button
                  type="button"
                  onClick={() => setIsStandardModalOpen(true)}
                  className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-blue-600 rounded-lg hover:bg-blue-700 transition shadow-sm"
                >
                  <Plus className="w-4 h-4" />
                  Add Standard
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => setIsMethodModalOpen(true)}
                  className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-blue-600 rounded-lg hover:bg-blue-700 transition shadow-sm"
                >
                  <Plus className="w-4 h-4" />
                  Add Testing Method
                </button>
              )}
            </div>
          </div>

          {/* Navigation Tabs */}
          <div className="flex items-center border-b border-slate-200 gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("standards")}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                activeTab === "standards"
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              <FileCheck2 className="w-4 h-4" />
              Standard Specifications ({standards.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("methods")}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                activeTab === "methods"
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              <Layers className="w-4 h-4" />
              Testing Methods & Procedures ({methods.length})
            </button>
          </div>

          {/* Search / Filters Bar */}
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
            <div className="relative w-full md:w-80">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                placeholder={
                  activeTab === "standards"
                    ? "Search standards by code or title..."
                    : "Search methods by code or procedure name..."
                }
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white text-slate-900"
              />
            </div>

            {activeTab === "standards" && (
              <div className="flex items-center gap-3 w-full md:w-auto">
                <div className="flex items-center gap-1.5 text-xs text-slate-500">
                  <Filter className="w-3.5 h-3.5 text-slate-400" />
                  <span>Body:</span>
                </div>
                <select
                  value={orgFilter}
                  onChange={(e) => setOrgFilter(e.target.value)}
                  className="text-xs border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <option value="ALL">All Standards Bodies</option>
                  <option value="BIS">BIS (Bureau of Indian Standards)</option>
                  <option value="ASTM">ASTM International</option>
                  <option value="ISO">ISO</option>
                  <option value="BS">British Standards (BS)</option>
                  <option value="DIN">DIN</option>
                  <option value="IRC">IRC</option>
                  <option value="OTHER">Other Standards Body</option>
                </select>

                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="text-xs border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <option value="ALL">All Statuses</option>
                  <option value="CURRENT">Current</option>
                  <option value="SUPERSEDED">Superseded</option>
                  <option value="WITHDRAWN">Withdrawn</option>
                </select>
              </div>
            )}
          </div>

          {/* Tables */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            {activeTab === "standards" ? (
              <DataTable
                columns={standardColumns}
                data={standards}
                isLoading={isStandardsLoading}
                emptyTitle="No standards found"
                emptyDescription="No standards match your filter criteria."
                onRowClick={openEditStandardModal}
              />
            ) : (
              <DataTable
                columns={methodColumns}
                data={methods}
                isLoading={isMethodsLoading}
                emptyTitle="No test methods found"
                emptyDescription="No test methods match your search."
                onRowClick={openEditMethodModal}
              />
            )}
          </div>
        </div>

        {/* Add Standard Modal */}
        {isStandardModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150">
              <div className="flex items-center justify-between pb-4 border-b border-slate-200">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <FileCheck2 className="w-5 h-5 text-blue-600" />
                  Register Testing Standard
                </h3>
                <button
                  type="button"
                  onClick={() => setIsStandardModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleCreateStandard} className="space-y-4 pt-4">
                <div className="grid grid-cols-3 gap-3">
                  <div className="col-span-2">
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Standard Code *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. IS 516 (Part 1/Sec 1): 2021"
                      value={stdForm.code}
                      onChange={(e) => setStdForm({ ...stdForm, code: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Body *
                    </label>
                    <select
                      value={stdForm.organization}
                      onChange={(e) => setStdForm({ ...stdForm, organization: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value="BIS">BIS</option>
                      <option value="ASTM">ASTM</option>
                      <option value="ISO">ISO</option>
                      <option value="BS">BS</option>
                      <option value="DIN">DIN</option>
                      <option value="IRC">IRC</option>
                      <option value="OTHER">Other</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Standard Title / Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Hardened Concrete - Methods of Test: Compressive Strength"
                    value={stdForm.name}
                    onChange={(e) => setStdForm({ ...stdForm, name: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Revision Year
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. 2021"
                      value={stdForm.year}
                      onChange={(e) => setStdForm({ ...stdForm, year: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Status
                    </label>
                    <select
                      value={stdForm.status}
                      onChange={(e) => setStdForm({ ...stdForm, status: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value="CURRENT">CURRENT</option>
                      <option value="SUPERSEDED">SUPERSEDED</option>
                      <option value="WITHDRAWN">WITHDRAWN</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Scope Description
                  </label>
                  <textarea
                    rows={2}
                    placeholder="Specifies procedures for determination of compressive strength..."
                    value={stdForm.description}
                    onChange={(e) => setStdForm({ ...stdForm, description: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-200">
                  <button
                    type="button"
                    onClick={() => setIsStandardModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-sm disabled:opacity-50"
                  >
                    {isSubmitting ? "Saving..." : "Save Standard"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Add Method Modal */}
        {isMethodModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150">
              <div className="flex items-center justify-between pb-4 border-b border-slate-200">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <Layers className="w-5 h-5 text-blue-600" />
                  Add Testing Method Procedure
                </h3>
                <button
                  type="button"
                  onClick={() => setIsMethodModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleCreateMethod} className="space-y-4 pt-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Parent Standard *
                  </label>
                  <select
                    required
                    value={methodForm.standard_id}
                    onChange={(e) => setMethodForm({ ...methodForm, standard_id: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                  >
                    <option value="">Select standard...</option>
                    {standards.map((s: TestStandardItem) => (
                      <option key={s.id} value={s.id}>
                        {s.code} - {s.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Method Clause/Code *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. IS 516:CL-5"
                      value={methodForm.code}
                      onChange={(e) => setMethodForm({ ...methodForm, code: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Method Name *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. Cube Compressive Testing"
                      value={methodForm.name}
                      onChange={(e) => setMethodForm({ ...methodForm, name: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Apparatus Required
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. 2000 kN Compression Testing Machine (CTM), Calipers"
                    value={methodForm.apparatus_required}
                    onChange={(e) =>
                      setMethodForm({ ...methodForm, apparatus_required: e.target.value })
                    }
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Sample Conditioning & Prep
                  </label>
                  <textarea
                    rows={2}
                    placeholder="e.g. Cured in water tank at 27±2°C for 28 days before surface wipe test."
                    value={methodForm.sample_preparation}
                    onChange={(e) =>
                      setMethodForm({ ...methodForm, sample_preparation: e.target.value })
                    }
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-200">
                  <button
                    type="button"
                    onClick={() => setIsMethodModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-sm disabled:opacity-50"
                  >
                    {isSubmitting ? "Saving..." : "Save Method"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Edit Standard Modal */}
        {isEditStandardModalOpen && selectedStandard && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4 overflow-y-auto">
            <div className="bg-white rounded-2xl max-w-xl w-full my-auto shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150 flex flex-col max-h-[92vh]">
              <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 shrink-0">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <Edit className="w-5 h-5 text-blue-600" />
                  Edit Testing Standard: {selectedStandard.code}
                </h3>
                <button
                  type="button"
                  onClick={() => {
                    setIsEditStandardModalOpen(false);
                    setSelectedStandard(null);
                  }}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1 rounded-md hover:bg-slate-100 transition"
                >
                  ✕
                </button>
              </div>

              <form
                onSubmit={handleUpdateStandard}
                className="flex flex-col flex-1 overflow-hidden"
              >
                <div className="p-6 space-y-4 overflow-y-auto flex-1">
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Standard Code *
                      </label>
                      <input
                        type="text"
                        required
                        value={editStdForm.code}
                        onChange={(e) => setEditStdForm({ ...editStdForm, code: e.target.value })}
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Publishing Body *
                      </label>
                      <input
                        type="text"
                        required
                        value={editStdForm.organization}
                        onChange={(e) =>
                          setEditStdForm({ ...editStdForm, organization: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 uppercase font-mono"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Title &amp; Standard Scope *
                    </label>
                    <input
                      type="text"
                      required
                      value={editStdForm.name}
                      onChange={(e) => setEditStdForm({ ...editStdForm, name: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Publication Year / Edition
                      </label>
                      <input
                        type="text"
                        value={editStdForm.year}
                        onChange={(e) => setEditStdForm({ ...editStdForm, year: e.target.value })}
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Standard Lifecycle Status
                      </label>
                      <select
                        value={editStdForm.status}
                        onChange={(e) => setEditStdForm({ ...editStdForm, status: e.target.value })}
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                      >
                        <option value="CURRENT">CURRENT</option>
                        <option value="SUPERSEDED">SUPERSEDED</option>
                        <option value="WITHDRAWN">WITHDRAWN</option>
                      </select>
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Detailed Description &amp; Scope
                    </label>
                    <textarea
                      rows={2}
                      value={editStdForm.description}
                      onChange={(e) =>
                        setEditStdForm({ ...editStdForm, description: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>

                  <div className="flex items-center gap-2 pt-2">
                    <input
                      type="checkbox"
                      id="edit_std_active"
                      checked={editStdForm.is_active}
                      onChange={(e) =>
                        setEditStdForm({ ...editStdForm, is_active: e.target.checked })
                      }
                      className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                    />
                    <label htmlFor="edit_std_active" className="text-xs text-slate-700 select-none">
                      Active Operational Status
                    </label>
                  </div>
                </div>

                <div className="flex items-center justify-end gap-3 px-6 py-3.5 bg-slate-50 border-t border-slate-200 shrink-0 rounded-b-2xl">
                  <button
                    type="button"
                    onClick={() => {
                      setIsEditStandardModalOpen(false);
                      setSelectedStandard(null);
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

        {/* Delete Standard Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={isDeleteStandardDialogOpen}
          onClose={() => {
            setIsDeleteStandardDialogOpen(false);
            setStandardToDelete(null);
          }}
          onConfirm={handleDeleteStandard}
          title="Delete Testing Standard"
          description={`Are you sure you want to delete standard "${standardToDelete?.code}" (${standardToDelete?.name})? All associated testing procedures will also be removed if unreferenced. This action cannot be undone.`}
          confirmText={isDeleting ? "Deleting..." : "Delete Standard"}
          variant="danger"
          isLoading={isDeleting}
        />

        {/* Edit Method Modal */}
        {isEditMethodModalOpen && selectedMethod && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4 overflow-y-auto">
            <div className="bg-white rounded-2xl max-w-xl w-full my-auto shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150 flex flex-col max-h-[92vh]">
              <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 shrink-0">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <Edit className="w-5 h-5 text-blue-600" />
                  Edit Testing Method: {selectedMethod.code}
                </h3>
                <button
                  type="button"
                  onClick={() => {
                    setIsEditMethodModalOpen(false);
                    setSelectedMethod(null);
                  }}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1 rounded-md hover:bg-slate-100 transition"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleUpdateMethod} className="flex flex-col flex-1 overflow-hidden">
                <div className="p-6 space-y-4 overflow-y-auto flex-1">
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Method Clause/Code *
                      </label>
                      <input
                        type="text"
                        required
                        value={editMethodForm.code}
                        onChange={(e) =>
                          setEditMethodForm({ ...editMethodForm, code: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Method Name *
                      </label>
                      <input
                        type="text"
                        required
                        value={editMethodForm.name}
                        onChange={(e) =>
                          setEditMethodForm({ ...editMethodForm, name: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Apparatus Required
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. 2000 kN CTM, Calipers, Micrometer"
                      value={editMethodForm.apparatus_required}
                      onChange={(e) =>
                        setEditMethodForm({ ...editMethodForm, apparatus_required: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Sample Conditioning &amp; Prep
                    </label>
                    <textarea
                      rows={2}
                      placeholder="e.g. Cured in water tank at 27±2°C for 28 days."
                      value={editMethodForm.sample_preparation}
                      onChange={(e) =>
                        setEditMethodForm({ ...editMethodForm, sample_preparation: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Method Scope &amp; Notes
                    </label>
                    <textarea
                      rows={2}
                      value={editMethodForm.description}
                      onChange={(e) =>
                        setEditMethodForm({ ...editMethodForm, description: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>

                  <div className="flex items-center gap-2 pt-2">
                    <input
                      type="checkbox"
                      id="edit_method_active"
                      checked={editMethodForm.is_active}
                      onChange={(e) =>
                        setEditMethodForm({ ...editMethodForm, is_active: e.target.checked })
                      }
                      className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                    />
                    <label
                      htmlFor="edit_method_active"
                      className="text-xs text-slate-700 select-none"
                    >
                      Active Operational Status
                    </label>
                  </div>
                </div>

                <div className="flex items-center justify-end gap-3 px-6 py-3.5 bg-slate-50 border-t border-slate-200 shrink-0 rounded-b-2xl">
                  <button
                    type="button"
                    onClick={() => {
                      setIsEditMethodModalOpen(false);
                      setSelectedMethod(null);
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

        {/* Delete Method Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={isDeleteMethodDialogOpen}
          onClose={() => {
            setIsDeleteMethodDialogOpen(false);
            setMethodToDelete(null);
          }}
          onConfirm={handleDeleteMethod}
          title="Delete Testing Method Procedure"
          description={`Are you sure you want to delete method "${methodToDelete?.code} - ${methodToDelete?.name}"? This action cannot be undone.`}
          confirmText={isDeleting ? "Deleting..." : "Delete Method"}
          variant="danger"
          isLoading={isDeleting}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
