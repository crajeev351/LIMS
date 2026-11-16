"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Calculator,
  Clock,
  Edit3,
  Filter,
  FlaskConical,
  Plus,
  RefreshCw,
  Search,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { useToast } from "@/components/ui/Toast";
import type {
  LaboratoryEnabledTestItem,
  LabSectionItem,
  MasterTestItem,
  PriceQuoteCalculationResult,
} from "@lims/shared-types";

export default function LabTestCataloguePage() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [search, setSearch] = useState("");
  const [sectionFilter, setSectionFilter] = useState("ALL");
  const [page, setPage] = useState(1);
  const pageSize = 10;

  // Quote Calculator State
  const [quoteTestId, setQuoteTestId] = useState<string>("");
  const [quoteQuantity, setQuoteQuantity] = useState<number>(1);
  const [quoteResult, setQuoteResult] = useState<PriceQuoteCalculationResult | null>(null);
  const [isCalculatingQuote, setIsCalculatingQuote] = useState(false);

  // Activation & Pricing Modal State
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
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

  // Query Available Platform Master Tests
  const { data: masterTestsData } = useQuery({
    queryKey: ["super-admin", "master-tests", "all"],
    queryFn: () => api.getSuperAdminMasterTests({ page_size: 100 }),
  });

  // Query Lab Sections
  const { data: sections = [] } = useQuery({
    queryKey: ["lab", "sections"],
    queryFn: () => api.getLabSections(),
  });

  const handleCalculateQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quoteTestId) {
      toastError("Select Test", "Please select a test to calculate the quotation.");
      return;
    }

    try {
      setIsCalculatingQuote(true);
      const res = await api.calculatePriceQuote({
        master_test_id: quoteTestId,
        quantity: Number(quoteQuantity),
      });
      setQuoteResult(res);
      toastSuccess("Quote Generated", `Total Quotation: ₹${res.total_price}`);
    } catch (err: any) {
      toastError("Calculation Failed", err?.message || "Failed to calculate price quote.");
      setQuoteResult(null);
    } finally {
      setIsCalculatingQuote(false);
    }
  };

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

  const columns: Column<LaboratoryEnabledTestItem>[] = [
    {
      key: "code",
      header: "Test Code",
      render: (t) => (
        <span className="font-mono font-bold text-xs text-blue-700 bg-blue-50 border border-blue-200 px-2.5 py-1 rounded">
          {t.master_test_code || "MT-CODE"}
        </span>
      ),
    },
    {
      key: "name",
      header: "Test Name & Discipline",
      render: (t) => (
        <div>
          <div className="font-medium text-slate-900 text-sm">
            {t.master_test_name || "Testing Procedure"}
          </div>
          <div className="text-xs text-slate-500 capitalize mt-0.5">
            {t.discipline ? t.discipline.replace(/_/g, " ").toLowerCase() : "General"}
          </div>
        </div>
      ),
    },
    {
      key: "section_name",
      header: "Testing Section",
      render: (t) => (
        <span className="text-xs font-medium text-slate-700 bg-slate-100 px-2.5 py-1 rounded-md">
          {t.section_name || "General Lab"}
        </span>
      ),
    },
    {
      key: "standard_price",
      header: "Standard Price",
      render: (t) => (
        <div className="font-mono font-bold text-xs text-slate-900">
          ₹ {Number(t.standard_price).toLocaleString("en-IN")}
        </div>
      ),
    },
    {
      key: "turnaround_days",
      header: "Turnaround",
      render: (t) => (
        <div className="flex items-center gap-1 text-xs text-slate-600 font-medium">
          <Clock className="w-3.5 h-3.5 text-slate-400" />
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
            t.is_accredited ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-700"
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
            t.is_enabled ? "bg-blue-100 text-blue-800" : "bg-slate-100 text-slate-600"
          }`}
        >
          {t.is_enabled ? "OFFERED" : "DISABLED"}
        </span>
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
          className="p-1.5 text-slate-500 hover:text-blue-600 hover:bg-slate-100 rounded-lg transition"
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
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
                <FlaskConical className="w-6 h-6 text-blue-600" />
                Laboratory Test Catalogue & Pricing Engine
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Activate master test blueprints, configure standard rates and SAC codes, and
                calculate dynamic client price quotations.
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
                Activate Test Blueprint
              </button>
            </div>
          </div>

          {/* Dynamic Price Quote & GST Calculator Widget */}
          <div className="bg-gradient-to-r from-blue-50/70 via-indigo-50/50 to-white p-5 rounded-2xl border border-blue-100 shadow-sm">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <div className="p-2 bg-blue-600 text-white rounded-lg">
                  <Calculator className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-slate-900">
                    Client Price Quotation & GST Breakdown Estimator
                  </h3>
                  <p className="text-xs text-slate-500">
                    Instantly resolves commercial rates, statutory SAC codes, and 18% GST
                    calculation.
                  </p>
                </div>
              </div>
              <span className="text-xs font-semibold px-2 py-0.5 bg-blue-100 text-blue-800 rounded">
                SAC 998346 (Technical Testing)
              </span>
            </div>

            <form
              onSubmit={handleCalculateQuote}
              className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end"
            >
              <div className="sm:col-span-2">
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Select Activated Test *
                </label>
                <select
                  required
                  value={quoteTestId}
                  onChange={(e) => setQuoteTestId(e.target.value)}
                  className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white text-slate-900"
                >
                  <option value="">Select test...</option>
                  {(enabledTestsData?.items || []).map((t) => (
                    <option key={t.master_test_id} value={t.master_test_id}>
                      {t.master_test_code} - {t.master_test_name} (₹{t.standard_price})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Number of Specimens *
                </label>
                <input
                  type="number"
                  min={1}
                  max={1000}
                  required
                  value={quoteQuantity}
                  onChange={(e) => setQuoteQuantity(Number(e.target.value))}
                  className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white font-mono"
                />
              </div>

              <div>
                <button
                  type="submit"
                  disabled={isCalculatingQuote}
                  className="w-full px-4 py-2 text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-sm flex items-center justify-center gap-1.5 disabled:opacity-50"
                >
                  <Calculator className="w-3.5 h-3.5" />
                  {isCalculatingQuote ? "Computing..." : "Generate Quote"}
                </button>
              </div>
            </form>

            {/* Live Financial Quote Breakdown */}
            {quoteResult && (
              <div className="mt-4 p-4 bg-white rounded-xl border border-blue-200 grid grid-cols-2 sm:grid-cols-5 gap-3 items-center shadow-2xs animate-in fade-in">
                <div>
                  <span className="text-[11px] text-slate-500 block">Test Code / Name</span>
                  <span className="font-mono font-bold text-xs text-blue-700 block">
                    {quoteResult.master_test_code}
                  </span>
                  <span className="text-xs text-slate-800 truncate block">
                    {quoteResult.master_test_name}
                  </span>
                </div>

                <div>
                  <span className="text-[11px] text-slate-500 block">Unit Rate &times; Qty</span>
                  <span className="font-mono text-xs text-slate-800 font-semibold block">
                    ₹{quoteResult.unit_rate} &times; {quoteResult.quantity}
                  </span>
                  <span className="text-[11px] text-slate-500">
                    Source: {quoteResult.pricing_source}
                  </span>
                </div>

                <div>
                  <span className="text-[11px] text-slate-500 block">Subtotal (Pre-Tax)</span>
                  <span className="font-mono text-sm text-slate-900 font-bold block">
                    ₹{Number(quoteResult.subtotal).toLocaleString("en-IN")}
                  </span>
                  <span className="text-[11px] text-slate-500">SAC: {quoteResult.sac_code}</span>
                </div>

                <div>
                  <span className="text-[11px] text-slate-500 block">
                    GST ({quoteResult.gst_rate_percent}%)
                  </span>
                  <span className="font-mono text-sm text-slate-900 font-bold block">
                    + ₹{Number(quoteResult.gst_amount).toLocaleString("en-IN")}
                  </span>
                  <span className="text-[11px] text-emerald-600 font-semibold">
                    18% IGST/CGST+SGST
                  </span>
                </div>

                <div className="p-3 bg-blue-50 rounded-lg border border-blue-200">
                  <span className="text-[11px] font-semibold text-blue-800 block">
                    Total Quotation
                  </span>
                  <span className="font-mono text-lg font-bold text-blue-700 block">
                    ₹{Number(quoteResult.total_price).toLocaleString("en-IN")}
                  </span>
                </div>
              </div>
            )}
          </div>

          {/* Filters Bar */}
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
            <div className="relative w-full md:w-80">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                placeholder="Search activated tests..."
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
                <span>Section:</span>
              </div>
              <select
                value={sectionFilter}
                onChange={(e) => {
                  setSectionFilter(e.target.value);
                  setPage(1);
                }}
                className="text-xs border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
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
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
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
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150">
              <div className="flex items-center justify-between pb-4 border-b border-slate-200">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <FlaskConical className="w-5 h-5 text-blue-600" />
                  Configure Laboratory Test Offering
                </h3>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleSaveActivation} className="space-y-4 pt-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Master Test Blueprint *
                  </label>
                  <select
                    required
                    value={activeTestForm.master_test_id}
                    onChange={(e) =>
                      setActiveTestForm({ ...activeTestForm, master_test_id: e.target.value })
                    }
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                  >
                    <option value="">Select platform master test...</option>
                    {(masterTestsData?.items || []).map((mt: MasterTestItem) => (
                      <option key={mt.id} value={mt.id}>
                        {mt.code} - {mt.name} ({mt.discipline})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Operating Department / Section
                  </label>
                  <select
                    value={activeTestForm.section_id}
                    onChange={(e) =>
                      setActiveTestForm({ ...activeTestForm, section_id: e.target.value })
                    }
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                  >
                    <option value="">General Laboratory</option>
                    {sections.map((s: LabSectionItem) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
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
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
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
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      SAC Service Code *
                    </label>
                    <input
                      type="text"
                      required
                      value={activeTestForm.sac_code}
                      onChange={(e) =>
                        setActiveTestForm({ ...activeTestForm, sac_code: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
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
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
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
                      value={activeTestForm.turnaround_days}
                      onChange={(e) =>
                        setActiveTestForm({
                          ...activeTestForm,
                          turnaround_days: Number(e.target.value),
                        })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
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
                      className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                    />
                    <label htmlFor="is_accredited" className="text-xs text-slate-700 select-none">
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
                      className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                    />
                    <label
                      htmlFor="is_enabled"
                      className="text-xs font-semibold text-blue-700 select-none"
                    >
                      Active and available for sample job booking
                    </label>
                  </div>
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
                    {isSubmitting ? "Saving..." : "Save Test Pricing"}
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
