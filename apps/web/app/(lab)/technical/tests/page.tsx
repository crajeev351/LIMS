"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  ChevronRight,
  Clock,
  Filter,
  FlaskConical,
  Layers,
  RefreshCw,
  Search,
  Sigma,
  X,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { useToast } from "@/components/ui/Toast";
import type { LaboratoryEnabledTestItem, LabSectionItem } from "@lims/shared-types";

export default function TechnicalTestsPage() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [search, setSearch] = useState("");
  const [sectionFilter, setSectionFilter] = useState("ALL");
  const [selectedTest, setSelectedTest] = useState<any | null>(null);
  const [selectedFormulaId, setSelectedFormulaId] = useState("");
  const [isSavingFormula, setIsSavingFormula] = useState(false);

  const {
    data: testsData,
    isLoading: isTestsLoading,
    refetch: refetchTests,
    isFetching,
  } = useQuery({
    queryKey: ["technical", "enabled-tests", sectionFilter],
    queryFn: () =>
      api.getLabEnabledTests({
        section_id: sectionFilter !== "ALL" ? sectionFilter : undefined,
      }),
  });

  const { data: sectionsData } = useQuery({
    queryKey: ["lab", "sections"],
    queryFn: () => api.getLabSections(),
  });

  const { data: formulasData } = useQuery({
    queryKey: ["lab", "formulas", "all"],
    queryFn: () => api.get("/api/v1/lab/formulas?page_size=100") as Promise<any>,
  });

  const tests = (testsData?.items || []) as any[];
  const sections: LabSectionItem[] = sectionsData || [];
  const availableFormulas: any[] = formulasData?.items || formulasData?.formulas || [];

  const filteredTests = tests.filter((t) => {
    const nameMatch = (t.master_test_name || "").toLowerCase().includes(search.toLowerCase());
    const codeMatch = (t.master_test_code || "").toLowerCase().includes(search.toLowerCase());
    return nameMatch || codeMatch;
  });

  const columns: Column<LaboratoryEnabledTestItem>[] = [
    {
      key: "code",
      header: "Test Identifier & Code",
      render: (row) => (
        <div>
          <div className="font-semibold text-slate-900 flex items-center gap-2">
            <FlaskConical className="w-4 h-4 text-blue-600 shrink-0" />
            {row.master_test_name}
          </div>
          <div className="text-xs text-slate-500 font-mono mt-0.5">
            Code: {row.master_test_code}
          </div>
        </div>
      ),
    },
    {
      key: "formula",
      header: "Linked Formula & Dynamic Parameters",
      render: (row: any) => (
        <div className="space-y-1">
          {row.formula_name ? (
            <>
              <div className="text-xs font-semibold text-purple-800 flex items-center gap-1">
                <Sigma className="w-3.5 h-3.5 text-purple-600" />
                {row.formula_name}
              </div>
              {row.formula_expression && (
                <div className="font-mono text-[11px] text-purple-700 bg-purple-50 px-2 py-0.5 rounded inline-block">
                  {row.formula_expression}
                </div>
              )}
              {Array.isArray(row.formula_parameters) && row.formula_parameters.length > 0 && (
                <div className="text-[11px] text-slate-500">
                  Inputs: {row.formula_parameters.map((p: any) => p.name || p.id).join(", ")}
                </div>
              )}
            </>
          ) : (
            <span className="text-xs text-slate-400">No formula linked</span>
          )}
        </div>
      ),
    },
    {
      key: "accreditation",
      header: "Accreditation Status",
      render: (row) => (
        <span
          className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold ${
            row.is_accredited
              ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
              : "bg-slate-50 text-slate-600 border border-slate-200"
          }`}
        >
          {row.is_accredited ? "NABL ISO 17025" : "Standard Testing"}
        </span>
      ),
    },
    {
      key: "turnaround",
      header: "Turnaround",
      render: (row) => (
        <div className="text-xs text-slate-600 flex items-center gap-1 font-mono">
          <Clock className="w-3.5 h-3.5 text-slate-400" />
          {row.turnaround_days} days
        </div>
      ),
    },
    {
      key: "actions",
      header: "Technical Config",
      render: (row: any) => (
        <button
          type="button"
          onClick={() => {
            setSelectedTest(row);
            setSelectedFormulaId(row.formula_id || "");
          }}
          className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 transition shadow-2xs"
        >
          Configure Formula
          <ChevronRight className="w-3 h-3" />
        </button>
      ),
    },
  ];

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Workspace"}
        navItems={labNavItems}
        userFullName={user?.fullName || "Technical Manager"}
        userEmail={user?.email || "tech@imperium.local"}
        userRole={user?.role || "Technical Manager"}
        onLogout={logout}
      >
        <div className="space-y-6 max-w-7xl mx-auto p-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-blue-600">
                <BookOpen className="w-4 h-4" /> Technical Manager Workspace
              </div>
              <h1 className="text-2xl font-bold text-slate-900 tracking-tight mt-1">
                Test Methods & Dynamic Formula Bindings
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Inspect and configure calculation formulas that dynamically drive technician
                datasheet observation parameters.
              </p>
            </div>
            <button
              type="button"
              onClick={() => refetchTests()}
              disabled={isFetching}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-2xs self-start sm:self-auto"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-blue-600" : ""}`}
              />
              Refresh Catalogue
            </button>
          </div>

          {/* Filters & Search */}
          <div className="flex flex-col sm:flex-row gap-3 items-center justify-between bg-white p-4 rounded-xl border border-slate-200 shadow-2xs">
            <div className="relative w-full sm:w-80">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search test name or code..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-3 py-1.5 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
              />
            </div>
            <div className="flex items-center gap-2 w-full sm:w-auto">
              <Filter className="w-4 h-4 text-slate-400" />
              <select
                value={sectionFilter}
                onChange={(e) => setSectionFilter(e.target.value)}
                className="text-xs border border-slate-300 rounded-lg px-3 py-1.5 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-blue-500 w-full sm:w-auto"
              >
                <option value="ALL">All Sections ({tests.length})</option>
                {sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.code})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Table */}
          <DataTable
            data={filteredTests}
            columns={columns}
            isLoading={isTestsLoading}
            emptyTitle="No Tests Found"
            emptyDescription="No authorized tests matched the search or section filter."
          />

          {/* Formula Configuration Modal */}
          {selectedTest && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-2xs">
              <div className="bg-white rounded-2xl max-w-xl w-full p-6 shadow-xl border border-slate-200 space-y-5">
                <div className="flex items-start justify-between">
                  <div>
                    <span className="inline-flex items-center px-2 py-0.5 rounded text-2xs font-semibold bg-blue-50 text-blue-700 border border-blue-200 font-mono">
                      {selectedTest.master_test_code}
                    </span>
                    <h3 className="text-lg font-bold text-slate-900 mt-1">
                      {selectedTest.master_test_name}
                    </h3>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedTest(null)}
                    className="text-slate-400 hover:text-slate-600 transition"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>

                <div className="space-y-3 bg-slate-50 p-4 rounded-xl border border-slate-200 text-xs">
                  <div>
                    <label className="block text-xs font-bold text-slate-700 mb-1">
                      Linked Calculation Formula (Drives Datasheet Parameters)
                    </label>
                    <select
                      value={selectedFormulaId}
                      onChange={(e) => setSelectedFormulaId(e.target.value)}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg bg-white text-slate-900"
                    >
                      <option value="">-- No Formula Linked --</option>
                      {availableFormulas.map((f: any) => (
                        <option key={f.id} value={f.id}>
                          {f.code} — {f.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  {(() => {
                    const chosen = availableFormulas.find((f: any) => f.id === selectedFormulaId);
                    const ver = chosen?.current_version || chosen?.versions?.[0];
                    if (!chosen) return null;
                    return (
                      <div className="p-3 bg-purple-50 border border-purple-200 rounded-lg space-y-1">
                        <div className="font-bold text-purple-900">AST Formula Expression:</div>
                        <div className="font-mono text-purple-800">
                          {ver?.expression || chosen.description || "Configured"}
                        </div>
                      </div>
                    );
                  })()}
                </div>

                {Array.isArray(selectedTest.formula_parameters) &&
                  selectedTest.formula_parameters.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                        <Layers className="w-4 h-4 text-blue-600" />
                        Current Dynamic Datasheet Parameters
                      </div>
                      <div className="bg-white p-3 rounded-xl border border-slate-200 text-xs space-y-1">
                        {selectedTest.formula_parameters.map((p: any) => (
                          <div key={p.id} className="flex justify-between font-mono text-slate-700">
                            <span>{p.name || p.id}</span>
                            <span className="text-slate-400">
                              {p.id} {p.unit ? `(${p.unit})` : ""}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                <div className="pt-2 flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedTest(null)}
                    className="px-4 py-2 text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-lg transition"
                  >
                    Close
                  </button>
                  <button
                    type="button"
                    disabled={isSavingFormula}
                    onClick={async () => {
                      try {
                        setIsSavingFormula(true);
                        await api.put(`/api/v1/lab/catalogue/tests/${selectedTest.id}/formula`, {
                          formula_id: selectedFormulaId || null,
                          sync_active_drafts: true,
                        });
                        toastSuccess(
                          "Formula Updated",
                          "Technician datasheets for this test now dynamically load the new formula's parameters."
                        );
                        setSelectedTest(null);
                        refetchTests();
                      } catch (err: any) {
                        toastError(err?.message || "Failed to update formula assignment.");
                      } finally {
                        setIsSavingFormula(false);
                      }
                    }}
                    className="px-4 py-2 text-xs font-bold text-white bg-purple-600 hover:bg-purple-700 rounded-lg transition disabled:opacity-50"
                  >
                    {isSavingFormula ? "Saving..." : "Save Formula Assignment"}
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
