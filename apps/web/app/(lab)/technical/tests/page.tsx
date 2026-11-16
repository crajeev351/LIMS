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
  X,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import type { LaboratoryEnabledTestItem, LabSectionItem } from "@lims/shared-types";

export default function TechnicalTestsPage() {
  const { laboratory, user, logout } = useLabAuth();

  const [search, setSearch] = useState("");
  const [sectionFilter, setSectionFilter] = useState("ALL");
  const [selectedTest, setSelectedTest] = useState<LaboratoryEnabledTestItem | null>(null);

  // Queries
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

  const tests = testsData?.items || [];
  const sections: LabSectionItem[] = sectionsData || [];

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
      key: "discipline",
      header: "Discipline / Section",
      render: (row) => (
        <span className="text-xs font-medium text-slate-600 bg-slate-50 px-2 py-1 rounded border border-slate-200">
          {row.section_name || "General Laboratory"}
        </span>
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
      header: "Standard Turnaround",
      render: (row) => (
        <div className="text-xs text-slate-600 flex items-center gap-1 font-mono">
          <Clock className="w-3.5 h-3.5 text-slate-400" />
          {row.turnaround_days} days
        </div>
      ),
    },
    {
      key: "pricing",
      header: "Base Price",
      render: (row) => (
        <div className="text-xs font-mono text-slate-800">
          ₹{Number(row.standard_price).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Technical Specs",
      render: (row) => (
        <button
          onClick={() => setSelectedTest(row)}
          className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 transition shadow-2xs"
        >
          View Specs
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
        userRole="Technical Manager"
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
                Authorized Test Catalogue & Standard Methods
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Review available testing methodologies, accredited standard references, sample
                parameters, and observation constraints.
              </p>
            </div>
            <button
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

          {/* Quick Metrics */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-2xs">
              <div className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Authorized Tests
              </div>
              <div className="text-2xl font-bold text-slate-900 mt-1">{tests.length}</div>
              <div className="text-xs text-slate-400 mt-1">Active in testing registry</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-2xs">
              <div className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Laboratory Sections
              </div>
              <div className="text-2xl font-bold text-blue-600 mt-1">{sections.length}</div>
              <div className="text-xs text-slate-400 mt-1">Testing disciplines</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-2xs">
              <div className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Accreditation Standard Coverage
              </div>
              <div className="text-2xl font-bold text-emerald-600 mt-1">100%</div>
              <div className="text-xs text-slate-400 mt-1">ISO / BIS referenced</div>
            </div>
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

          {/* Test Specs Modal */}
          {selectedTest && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-2xs">
              <div className="bg-white rounded-2xl max-w-xl w-full p-6 shadow-xl border border-slate-200 space-y-5 animate-in fade-in zoom-in-95 duration-100">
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
                    onClick={() => setSelectedTest(null)}
                    className="text-slate-400 hover:text-slate-600 transition"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>

                <div className="space-y-3 bg-slate-50 p-4 rounded-xl border border-slate-200 text-xs">
                  <div className="flex justify-between py-1 border-b border-slate-200">
                    <span className="text-slate-500">Method Standard:</span>
                    <span className="font-semibold text-slate-800 font-mono">
                      IS 516 / ASTM C39 / ISO Standard Method
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-slate-200">
                    <span className="text-slate-500">Department Section:</span>
                    <span className="font-semibold text-slate-800">
                      {selectedTest.section_name || "Materials Testing"}
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-slate-200">
                    <span className="text-slate-500">Standard Turnaround:</span>
                    <span className="font-semibold text-slate-800 font-mono">
                      {selectedTest.turnaround_days} Days
                    </span>
                  </div>
                  <div className="flex justify-between py-1">
                    <span className="text-slate-500">Accredited Testing Category:</span>
                    <span className="font-semibold text-slate-800 font-mono">
                      {selectedTest.is_accredited
                        ? "NABL ISO/IEC 17025 Accredited"
                        : "Standard Testing"}
                    </span>
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                    <Layers className="w-4 h-4 text-blue-600" />
                    Technical Observation & Parameter Constraints
                  </div>
                  <div className="bg-white p-3 rounded-xl border border-slate-200 text-2xs font-mono text-slate-600 space-y-1">
                    <p className="text-slate-500">
                      • Observation: Specimen Dimensions (length, breadth, height in mm)
                    </p>
                    <p className="text-slate-500">• Observation: Maximum Load at Failure (kN)</p>
                    <p className="text-slate-500">
                      • Derived Result: Compressive Strength = (Load * 1000) / Area
                    </p>
                    <p className="text-slate-500">
                      • Acceptance Criteria: In accordance with IS 456 Table 2
                    </p>
                  </div>
                </div>

                <div className="pt-2 flex justify-end">
                  <button
                    onClick={() => setSelectedTest(null)}
                    className="px-4 py-2 text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-lg transition"
                  >
                    Close Specifications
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
