"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Clock, Edit3, Filter, FlaskConical, Plus, RefreshCw, Search, Sigma } from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { useToast } from "@/components/ui/Toast";
import type { LaboratoryEnabledTestItem, LabSectionItem, MasterTestItem } from "@lims/shared-types";

export default function LabTestCataloguePage() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [search, setSearch] = useState("");
  const [sectionFilter, setSectionFilter] = useState("ALL");
  const [page, setPage] = useState(1);
  const pageSize = 10;

  // Formula Linking Modal State
  const [formulaModalTest, setFormulaModalTest] = useState<any>(null);
  const [selectedFormulaId, setSelectedFormulaId] = useState("");
  const [isSavingFormula, setIsSavingFormula] = useState(false);

  // Activation & Pricing Modal State
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSyncingPlatform, setIsSyncingPlatform] = useState(false);
  const [activeTestForm, setActiveTestForm] = useState({
    master_test_id: "",
    section_id: "",
    standard_price: 1500,
    minimum_price: 1000,
    sac_code: "998346",
    gst_rate_percent: 18,
    turnaround_days: 7,
    is_accredited: true,
    is_enabled: true,
  });

  // Query Enabled Tests
  const {
    data: enabledTestsData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["lab", "catalogue", "tests", { search, sectionFilter, page }],
    queryFn: () =>
      api.getLabEnabledTests({
        search: search.trim() || undefined,
        section_id: sectionFilter !== "ALL" ? sectionFilter : undefined,
        page,
        page_size: pageSize,
      }),
  });

  // Query Available Formulas
  const { data: formulasData } = useQuery({
    queryKey: ["lab", "formulas", "all"],
    queryFn: () => api.get("/api/v1/lab/formulas?page_size=100") as Promise<any>,
  });
  const availableFormulas: any[] = formulasData?.items || formulasData?.formulas || [];

  // Query Available Platform Master Tests
  const { data: masterTestsData } = useQuery({
    queryKey: ["lab", "master-tests", "all"],
    queryFn: () => api.getLabMasterTests({ page_size: 200 }),
  });

  // Query Lab Sections
  const { data: sections = [] } = useQuery({
    queryKey: ["lab", "sections"],
    queryFn: () => api.getLabSections(),
  });

  const allMasterTests: MasterTestItem[] =
    masterTestsData?.items || (masterTestsData as any)?.tests || [];

  // Selected Section Object for current modal form
  const selectedSection = sections.find((s: LabSectionItem) => s.id === activeTestForm.section_id);

  // Filter master tests dynamically based on the selected operating department / section
  const filteredMasterTests = allMasterTests.filter((mt: MasterTestItem) => {
    // If no section chosen yet or General Laboratory, list all platform tests
    if (
      !activeTestForm.section_id ||
      !selectedSection ||
      selectedSection.name.toLowerCase() === "general laboratory"
    ) {
      return true;
    }

    const secName = selectedSection.name.toLowerCase().trim();
    const secCode = (selectedSection.code || "").toLowerCase().trim();
    const mtDept = (mt.department || "").toLowerCase().trim();
    const mtDisc = (mt.discipline || "").toLowerCase().trim();

    // 1. Direct or partial match on department name or code
    if (mtDept) {
      if (mtDept === secName || (secCode && mtDept === secCode)) {
        return true;
      }
      if (secName.includes(mtDept) || mtDept.includes(secName)) {
        return true;
      }
    }

    // 2. If test has no department specified, match based on discipline keyword
    if (!mtDept && mtDisc) {
      if (secName.includes("chem") && mtDisc.includes("chem")) return true;
      if (
        (secName.includes("civil") ||
          secName.includes("building") ||
          secName.includes("construct")) &&
        (mtDisc.includes("civil") || mtDisc.includes("mechanical"))
      ) {
        return true;
      }
      if (secName.includes("soil") && (mtDisc.includes("civil") || mtDisc.includes("soil"))) {
        return true;
      }
      if (secName.includes("ndt") && mtDisc.includes("destruct")) {
        return true;
      }
    }

    return false;
  });

  const handleSaveActivation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTestForm.master_test_id) {
      toastError("Validation Error", "Please select a master test to activate.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.activateLabTest({
        master_test_id: activeTestForm.master_test_id,
        section_id: activeTestForm.section_id || undefined,
        standard_price: Number(activeTestForm.standard_price),
        minimum_price: Number(activeTestForm.minimum_price),
        sac_code: activeTestForm.sac_code.trim(),
        gst_rate_percent: Number(activeTestForm.gst_rate_percent),
        turnaround_days: Number(activeTestForm.turnaround_days),
        is_accredited: activeTestForm.is_accredited,
        is_enabled: activeTestForm.is_enabled,
      });

      toastSuccess("Test Configured", "Laboratory test pricing and activation updated.");
      setIsModalOpen(false);
      refetch();
    } catch (err: any) {
      toastError("Update Failed", err?.message || "Could not activate test.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSyncPlatformTests = async () => {
    try {
      setIsSyncingPlatform(true);
      const summary = await api.syncLabPlatformTests();
      toastSuccess(
        "Platform Tests Synced",
        `Synced ${summary.master_tests_synced} platform tests (${summary.enabled_tests_created} newly enabled).`
      );
      refetch();
    } catch (err: any) {
      toastError("Sync Failed", err?.message || "Could not sync platform tests.");
    } finally {
      setIsSyncingPlatform(false);
    }
  };

  const columns: Column<LaboratoryEnabledTestItem>[] = [
    {
      key: "code",
      header: "Test Code",
      render: (t) => (
        <span className="font-mono font-bold text-xs text-primary bg-status-info-tint border border-primary/20 px-2.5 py-1 rounded">
          {t.master_test_code || "MT-CODE"}
        </span>
      ),
    },
    {
      key: "name",
      header: "Test Name & Discipline",
      render: (t) => (
        <div>
          <div className="font-medium text-ink text-sm">
            {t.master_test_name || "Testing Procedure"}
          </div>
          <div className="text-xs text-ink-muted capitalize mt-0.5">
            {t.discipline ? t.discipline.replace(/_/g, " ").toLowerCase() : "General"}
          </div>
        </div>
      ),
    },
    {
      key: "section_name",
      header: "Testing Section",
      render: (t) => (
        <span className="text-xs font-medium text-ink-muted bg-surface-muted px-2.5 py-1 rounded-md">
          {t.section_name || "General Lab"}
        </span>
      ),
    },
    {
      key: "standard_price",
      header: "Standard Price",
      render: (t) => (
        <div className="font-mono font-bold text-xs text-ink">
          ₹ {Number(t.standard_price).toLocaleString("en-IN")}
        </div>
      ),
    },
    {
      key: "turnaround_days",
      header: "Turnaround",
      render: (t) => (
        <div className="flex items-center gap-1 text-xs text-ink-muted font-medium">
          <Clock className="w-3.5 h-3.5 text-ink-subtle" />
          <span>{t.turnaround_days} Days</span>
        </div>
      ),
    },
    {
      key: "is_accredited",
      header: "Accreditation",
      render: (t) => (
        <span
          className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold ${
            t.is_accredited
              ? "bg-status-success-tint text-status-success-ink"
              : "bg-surface-muted text-ink-muted"
          }`}
        >
          {t.is_accredited ? "NABL ISO 17025" : "Standard"}
        </span>
      ),
    },
    {
      key: "is_enabled",
      header: "Offering Status",
      render: (t) => (
        <span
          className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold ${
            t.is_enabled
              ? "bg-status-info-tint text-primary-800"
              : "bg-surface-muted text-ink-muted"
          }`}
        >
          {t.is_enabled ? "OFFERED" : "DISABLED"}
        </span>
      ),
    },
    {
      key: "formula",
      header: "Linked Formula",
      render: (t: any) => (
        <div className="space-y-1">
          {t.formula_name ? (
            <div>
              <div className="text-xs font-semibold text-ink">{t.formula_name}</div>
              {t.formula_expression && (
                <div className="font-mono text-[10px] text-ink-muted truncate max-w-[180px]">
                  {t.formula_expression}
                </div>
              )}
            </div>
          ) : (
            <span className="text-[11px] text-ink-subtle">No formula linked</span>
          )}
          <button
            type="button"
            onClick={() => {
              setFormulaModalTest(t);
              setSelectedFormulaId(t.formula_id || "");
            }}
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-ink hover:text-ink bg-surface-muted hover:bg-surface-muted border border-line-strong px-2 py-0.5 rounded"
          >
            <Sigma className="w-3 h-3" />
            {t.formula_id ? "Change Formula" : "Link Formula"}
          </button>
        </div>
      ),
    },
    {
      key: "actions",
      header: "Manage",
      render: (t) => (
        <button
          type="button"
          onClick={() => {
            setActiveTestForm({
              master_test_id: t.master_test_id,
              section_id: t.section_id || "",
              standard_price: Number(t.standard_price),
              minimum_price: Number(t.minimum_price),
              sac_code: t.sac_code || "998346",
              gst_rate_percent: Number(t.gst_rate_percent),
              turnaround_days: t.turnaround_days,
              is_accredited: t.is_accredited,
              is_enabled: t.is_enabled,
            });
            setIsModalOpen(true);
          }}
          className="p-1.5 text-ink-muted hover:text-primary hover:bg-surface-muted/80 rounded-lg transition"
          title="Edit Pricing & Settings"
        >
          <Edit3 className="w-4 h-4" />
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
        userFullName={user?.fullName || "Lab User"}
        userEmail={user?.email || "lab@imperium.local"}
        userRole="Laboratory Administrator"
        onLogout={logout}
      >
        <div className="max-w-7xl mx-auto space-y-6 p-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-line pb-5">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-ink flex items-center gap-2">
                <FlaskConical className="w-6 h-6 text-primary" />
                Laboratory Test Catalogue & Pricing Engine
              </h1>
              <p className="text-sm text-ink-muted mt-1">
                Activate master test blueprints, configure standard rates, turnaround times, and
                statutory SAC codes.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={handleSyncPlatformTests}
                disabled={isSyncingPlatform}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-status-success-ink bg-status-success-tint border border-status-success/25 rounded-lg hover:bg-status-success-tint transition disabled:opacity-50"
              >
                <FlaskConical
                  className={`w-3.5 h-3.5 ${isSyncingPlatform ? "animate-pulse" : ""}`}
                />
                {isSyncingPlatform ? "Syncing..." : "Sync Platform Tests"}
              </button>
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-muted bg-white border border-line-strong rounded-lg hover:bg-surface-subtle transition disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? "animate-spin" : ""}`} />
                Refresh
              </button>
              <button
                type="button"
                onClick={() => {
                  setActiveTestForm({
                    master_test_id: "",
                    section_id: "",
                    standard_price: 1500,
                    minimum_price: 1000,
                    sac_code: "998346",
                    gst_rate_percent: 18,
                    turnaround_days: 7,
                    is_accredited: true,
                    is_enabled: true,
                  });
                  setIsModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-primary rounded-lg hover:bg-primary-700 transition"
              >
                <Plus className="w-4 h-4" />
                Activate Test Blueprint
              </button>
            </div>
          </div>

          {/* Filters Bar */}
          <div className="bg-white p-4 rounded-xl border border-line flex flex-col md:flex-row items-center justify-between gap-4">
            <div className="relative w-full md:w-80">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-ink-subtle" />
              <input
                type="text"
                placeholder="Search activated tests..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-line-strong focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white text-ink"
              />
            </div>

            <div className="flex items-center gap-3 w-full md:w-auto">
              <div className="flex items-center gap-1.5 text-xs text-ink-muted">
                <Filter className="w-3.5 h-3.5 text-ink-subtle" />
                <span>Section:</span>
              </div>
              <select
                value={sectionFilter}
                onChange={(e) => {
                  setSectionFilter(e.target.value);
                  setPage(1);
                }}
                className="text-xs border border-line-strong rounded-lg px-3 py-2 bg-white text-ink focus:outline-none focus:ring-2 focus:ring-primary/15"
              >
                <option value="ALL">All Sections</option>
                {sections.map((s: LabSectionItem) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Table */}
          <div className="bg-white rounded-xl border border-line overflow-hidden">
            <DataTable
              columns={columns}
              data={enabledTestsData?.items || []}
              isLoading={isLoading}
              emptyTitle="No laboratory tests activated"
              emptyDescription="No tests currently match your filters. Activate master blueprints to offer them to customers."
            />
          </div>
        </div>

        {/* Activate / Configure Test Modal */}
        {isModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40  p-4 overflow-y-auto">
            <div className="bg-white rounded-2xl max-w-2xl w-full my-auto shadow-2xl border border-line animate-in fade-in zoom-in duration-150 flex flex-col max-h-[92vh]">
              <div className="flex items-center justify-between px-6 py-4 border-b border-line shrink-0">
                <h3 className="text-lg font-bold text-ink flex items-center gap-2">
                  <FlaskConical className="w-5 h-5 text-primary" />
                  Configure Laboratory Test Offering
                </h3>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="text-ink-subtle hover:text-ink-muted text-sm font-semibold p-1 rounded-md hover:bg-surface-muted/80 transition"
                >
                  ✕
                </button>
              </div>

              <form
                onSubmit={handleSaveActivation}
                className="flex flex-col flex-1 overflow-hidden"
              >
                <div className="p-6 space-y-4 overflow-y-auto flex-1">
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-xs font-semibold text-ink-muted">
                        Operating Department / Section
                      </label>
                      <span className="text-[11px] text-ink-subtle">Step 1</span>
                    </div>
                    <select
                      value={activeTestForm.section_id}
                      onChange={(e) => {
                        const newSectionId = e.target.value;
                        const newSection = sections.find(
                          (s: LabSectionItem) => s.id === newSectionId
                        );

                        // Check if currently selected test still matches the new department
                        let newMasterTestId = activeTestForm.master_test_id;
                        if (
                          newMasterTestId &&
                          newSection &&
                          newSection.name.toLowerCase() !== "general laboratory"
                        ) {
                          const currentMt = allMasterTests.find((mt) => mt.id === newMasterTestId);
                          if (currentMt) {
                            const secName = newSection.name.toLowerCase().trim();
                            const secCode = (newSection.code || "").toLowerCase().trim();
                            const mtDept = (currentMt.department || "").toLowerCase().trim();
                            const isMatch =
                              mtDept === secName ||
                              (secCode && mtDept === secCode) ||
                              (mtDept && (secName.includes(mtDept) || mtDept.includes(secName)));
                            if (!isMatch) {
                              newMasterTestId = "";
                            }
                          }
                        }

                        setActiveTestForm({
                          ...activeTestForm,
                          section_id: newSectionId,
                          master_test_id: newMasterTestId,
                        });
                      }}
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white"
                    >
                      <option value="">General Laboratory (All Platform Tests)</option>
                      {sections.map((s: LabSectionItem) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-xs font-semibold text-ink-muted">
                        Master Test Blueprint *
                      </label>
                      {selectedSection &&
                      selectedSection.name.toLowerCase() !== "general laboratory" ? (
                        <span className="text-[11px] font-medium text-primary bg-status-info-tint px-2 py-0.5 rounded border border-primary/20">
                          {filteredMasterTests.length} tests in {selectedSection.name}
                        </span>
                      ) : (
                        <span className="text-[11px] text-ink-subtle">Step 2</span>
                      )}
                    </div>
                    <select
                      required
                      value={activeTestForm.master_test_id}
                      onChange={(e) => {
                        const selectedId = e.target.value;
                        const selectedMt = allMasterTests.find(
                          (mt: MasterTestItem) => mt.id === selectedId
                        );
                        let newSectionId = activeTestForm.section_id;
                        if (!newSectionId && selectedMt?.department) {
                          const matchingSection = sections.find(
                            (s: LabSectionItem) =>
                              s.name.toLowerCase() === selectedMt.department?.toLowerCase()
                          );
                          if (matchingSection) {
                            newSectionId = matchingSection.id;
                          }
                        }
                        setActiveTestForm({
                          ...activeTestForm,
                          master_test_id: selectedId,
                          section_id: newSectionId,
                          turnaround_days:
                            selectedMt?.default_turnaround_days || activeTestForm.turnaround_days,
                          is_accredited:
                            selectedMt?.nabl_accredited ?? activeTestForm.is_accredited,
                        });
                      }}
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white"
                    >
                      <option value="">
                        {filteredMasterTests.length > 0
                          ? selectedSection &&
                            selectedSection.name.toLowerCase() !== "general laboratory"
                            ? `Select test for ${selectedSection.name} (${filteredMasterTests.length} available)...`
                            : `Select platform master test (${allMasterTests.length} available)...`
                          : selectedSection
                            ? `No tests registered under ${selectedSection.name}`
                            : "Select platform master test..."}
                      </option>
                      {filteredMasterTests.map((mt: MasterTestItem) => (
                        <option key={mt.id} value={mt.id}>
                          {mt.code} - {mt.name} ({mt.discipline.replace(/_/g, " ")}
                          {mt.department ? ` • ${mt.department}` : ""})
                        </option>
                      ))}
                      {filteredMasterTests.length === 0 &&
                        selectedSection &&
                        selectedSection.name.toLowerCase() !== "general laboratory" &&
                        allMasterTests.length > 0 && (
                          <optgroup label="Other Platform Master Tests (All Disciplines)">
                            {allMasterTests.map((mt: MasterTestItem) => (
                              <option key={mt.id} value={mt.id}>
                                {mt.code} - {mt.name} ({mt.discipline.replace(/_/g, " ")}
                                {mt.department ? ` • ${mt.department}` : ""})
                              </option>
                            ))}
                          </optgroup>
                        )}
                    </select>
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-ink-muted mb-1">
                        Standard Base Price (₹) *
                      </label>
                      <input
                        type="number"
                        step="any"
                        min={0}
                        required
                        value={activeTestForm.standard_price}
                        onChange={(e) =>
                          setActiveTestForm({
                            ...activeTestForm,
                            standard_price: Number(e.target.value),
                          })
                        }
                        className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-ink-muted mb-1">
                        Minimum Floor Price (₹) *
                      </label>
                      <input
                        type="number"
                        step="any"
                        min={0}
                        required
                        value={activeTestForm.minimum_price}
                        onChange={(e) =>
                          setActiveTestForm({
                            ...activeTestForm,
                            minimum_price: Number(e.target.value),
                          })
                        }
                        className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-ink-muted mb-1">
                        SAC Service Code *
                      </label>
                      <input
                        type="text"
                        required
                        value={activeTestForm.sac_code}
                        onChange={(e) =>
                          setActiveTestForm({ ...activeTestForm, sac_code: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-ink-muted mb-1">
                        GST Rate (%)
                      </label>
                      <input
                        type="number"
                        step="any"
                        value={activeTestForm.gst_rate_percent}
                        onChange={(e) =>
                          setActiveTestForm({
                            ...activeTestForm,
                            gst_rate_percent: Number(e.target.value),
                          })
                        }
                        className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-ink-muted mb-1">
                        Turnaround (Days)
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={365}
                        value={activeTestForm.turnaround_days}
                        onChange={(e) =>
                          setActiveTestForm({
                            ...activeTestForm,
                            turnaround_days: Number(e.target.value),
                          })
                        }
                        className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono"
                      />
                    </div>
                  </div>

                  <div className="space-y-2 pt-2">
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="is_accredited"
                        checked={activeTestForm.is_accredited}
                        onChange={(e) =>
                          setActiveTestForm({ ...activeTestForm, is_accredited: e.target.checked })
                        }
                        className="rounded border-line-strong text-primary focus:ring-primary/15 h-4 w-4"
                      />
                      <label htmlFor="is_accredited" className="text-xs text-ink-muted select-none">
                        Covered under laboratory NABL ISO 17025 accredited scope
                      </label>
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        id="is_enabled"
                        checked={activeTestForm.is_enabled}
                        onChange={(e) =>
                          setActiveTestForm({ ...activeTestForm, is_enabled: e.target.checked })
                        }
                        className="rounded border-line-strong text-primary focus:ring-primary/15 h-4 w-4"
                      />
                      <label
                        htmlFor="is_enabled"
                        className="text-xs font-semibold text-primary select-none"
                      >
                        Active and available for sample job booking
                      </label>
                    </div>
                  </div>
                </div>

                {/* Fixed Footer: Always visible and never cut off */}
                <div className="flex items-center justify-end gap-3 px-6 py-3.5 bg-canvas border-t border-line shrink-0 rounded-b-2xl">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-ink-muted hover:bg-surface-muted rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-semibold text-white bg-primary hover:bg-primary-700 rounded-lg transition disabled:opacity-50"
                  >
                    {isSubmitting ? "Saving..." : "Save Test Pricing"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Formula Linking Modal */}
        {formulaModalTest && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40  p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full shadow-2xl border border-line overflow-hidden">
              <div className="px-6 py-4 border-b border-line flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-ink flex items-center gap-2">
                    <Sigma className="w-5 h-5 text-ink-muted" />
                    Link Calculation Formula
                  </h3>
                  <p className="text-xs text-ink-muted mt-0.5">
                    {formulaModalTest.master_test_code} • {formulaModalTest.master_test_name}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setFormulaModalTest(null)}
                  className="text-ink-subtle hover:text-ink-muted text-sm p-1"
                >
                  ✕
                </button>
              </div>
              <div className="p-6 space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Select AST Calculation Formula
                  </label>
                  <select
                    value={selectedFormulaId}
                    onChange={(e) => setSelectedFormulaId(e.target.value)}
                    className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg bg-white text-ink"
                  >
                    <option value="">-- Unlink / No Formula --</option>
                    {availableFormulas.map((f: any) => (
                      <option key={f.id} value={f.id}>
                        {f.code} — {f.name}
                      </option>
                    ))}
                  </select>
                </div>
                {(() => {
                  const chosen = availableFormulas.find((f: any) => f.id === selectedFormulaId);
                  const latestVer = chosen?.current_version || chosen?.versions?.[0];
                  if (!chosen) return null;
                  return (
                    <div className="p-3 rounded-xl bg-surface-muted border border-line-strong space-y-1.5 text-xs">
                      <div className="font-bold text-ink">Expression Preview:</div>
                      <div className="font-mono text-ink">
                        {latestVer?.expression || chosen.description || "Formula configured"}
                      </div>
                      <div className="text-[11px] text-ink">
                        Linking updates datasheet parameter fields dynamically for all unsubmitted
                        drafts of this test.
                      </div>
                    </div>
                  );
                })()}
                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setFormulaModalTest(null)}
                    className="px-4 py-2 text-xs font-semibold text-ink-muted hover:bg-surface-muted/80 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={isSavingFormula}
                    onClick={async () => {
                      try {
                        setIsSavingFormula(true);
                        await api.put(
                          `/api/v1/lab/catalogue/tests/${formulaModalTest.id}/formula`,
                          {
                            formula_id: selectedFormulaId || null,
                            sync_active_drafts: true,
                          }
                        );
                        toastSuccess(
                          "Formula Linked",
                          "Test datasheet parameters will dynamically reflect this formula."
                        );
                        setFormulaModalTest(null);
                        refetch();
                      } catch (err: any) {
                        toastError(
                          "Update Failed",
                          err?.message || "Failed to update linked formula."
                        );
                      } finally {
                        setIsSavingFormula(false);
                      }
                    }}
                    className="px-5 py-2 text-xs font-bold text-white bg-primary hover:bg-primary-700 rounded-lg disabled:opacity-50"
                  >
                    {isSavingFormula ? "Saving..." : "Save & Sync Parameters"}
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
