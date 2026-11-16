"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ChevronRight, Cpu, Filter, Plus, RefreshCw, Search } from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { useToast } from "@/components/ui/Toast";
import type { LabInstrumentItem, LabSectionItem } from "@lims/shared-types";

export default function EquipmentRegisterPage() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [search, setSearch] = useState("");
  const [sectionFilter, setSectionFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [page, setPage] = useState(1);
  const pageSize = 10;
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Form State
  const [form, setForm] = useState({
    instrument_id: "",
    name: "",
    section_id: "",
    manufacturer: "",
    model_number: "",
    serial_number: "",
    range_minimum: 0,
    range_maximum: 2000,
    least_count: 0.1,
    purchase_date: "",
    installation_date: "",
    calibration_frequency_days: 365,
  });

  // Query Instruments
  const {
    data: instrumentsData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["lab", "equipment", { search, sectionFilter, statusFilter, page }],
    queryFn: () =>
      api.getLabInstruments({
        search: search.trim() || undefined,
        section_id: sectionFilter !== "ALL" ? sectionFilter : undefined,
        status: statusFilter !== "ALL" ? statusFilter : undefined,
        page,
        page_size: pageSize,
      }),
  });

  // Query Expiring Calibrations (Alert Banner)
  const { data: expiringData } = useQuery({
    queryKey: ["lab", "equipment", "expiring"],
    queryFn: () => api.getExpiringCalibrations({ within_days: 30, include_overdue: true }),
  });

  // Query Sections for Dropdown
  const { data: sections = [] } = useQuery({
    queryKey: ["lab", "sections"],
    queryFn: () => api.getLabSections(),
  });

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.instrument_id || !form.name) {
      toastError("Validation Error", "Instrument code and name are required.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.createLabInstrument({
        instrument_id: form.instrument_id.trim().toUpperCase(),
        name: form.name.trim(),
        section_id: form.section_id || undefined,
        manufacturer: form.manufacturer.trim() || undefined,
        model_number: form.model_number.trim() || undefined,
        serial_number: form.serial_number.trim() || undefined,
        range_minimum: Number(form.range_minimum),
        range_maximum: Number(form.range_maximum),
        least_count: Number(form.least_count),
        purchase_date: form.purchase_date || undefined,
        installation_date: form.installation_date || undefined,
        calibration_frequency_days: Number(form.calibration_frequency_days),
      });

      toastSuccess("Equipment Registered", `${form.name} recorded in master register.`);
      setIsModalOpen(false);
      setForm({
        instrument_id: "",
        name: "",
        section_id: "",
        manufacturer: "",
        model_number: "",
        serial_number: "",
        range_minimum: 0,
        range_maximum: 2000,
        least_count: 0.1,
        purchase_date: "",
        installation_date: "",
        calibration_frequency_days: 365,
      });
      refetch();
    } catch (err: any) {
      toastError("Registration Failed", err?.message || "Failed to register instrument.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const columns: Column<LabInstrumentItem>[] = [
    {
      key: "instrument_id",
      header: "Asset Tag",
      render: (inst) => (
        <Link
          href={`/lab/equipment/${inst.id}`}
          className="font-mono font-bold text-xs text-blue-700 bg-blue-50 border border-blue-200 px-2.5 py-1 rounded hover:bg-blue-100 transition inline-block"
        >
          {inst.instrument_id}
        </Link>
      ),
    },
    {
      key: "name",
      header: "Equipment Name & Spec",
      render: (inst) => (
        <div>
          <Link
            href={`/lab/equipment/${inst.id}`}
            className="font-medium text-slate-900 text-sm hover:text-blue-600 transition block"
          >
            {inst.name}
          </Link>
          <div className="text-xs text-slate-500 mt-0.5 flex items-center gap-2">
            <span>{inst.manufacturer || "Unspecified Manufacturer"}</span>
            {inst.model_number && <span>&bull; Model: {inst.model_number}</span>}
          </div>
        </div>
      ),
    },
    {
      key: "section_name",
      header: "Testing Section",
      render: (inst) => (
        <span className="text-xs font-medium text-slate-700 bg-slate-100 px-2.5 py-1 rounded-md">
          {inst.section_name || "General Lab"}
        </span>
      ),
    },
    {
      key: "range",
      header: "Operational Range",
      render: (inst) => (
        <div className="text-xs font-mono text-slate-700">
          {inst.range_minimum !== null && inst.range_maximum !== null ? (
            <span>
              {inst.range_minimum} &ndash; {inst.range_maximum} {inst.unit_symbol || ""}
            </span>
          ) : (
            "—"
          )}
        </div>
      ),
    },
    {
      key: "current_calibration_due",
      header: "Calibration Due",
      render: (inst) => {
        if (!inst.current_calibration_due) {
          return <span className="text-xs text-slate-400 font-mono">Not Recorded</span>;
        }
        const due = new Date(inst.current_calibration_due);
        const isOverdue = due < new Date();
        return (
          <div className="flex items-center gap-1.5 text-xs font-mono">
            {isOverdue ? (
              <span className="text-red-700 font-bold bg-red-50 border border-red-200 px-2 py-0.5 rounded">
                OVERDUE: {inst.current_calibration_due}
              </span>
            ) : (
              <span className="text-slate-700 bg-slate-50 border border-slate-200 px-2 py-0.5 rounded">
                {inst.current_calibration_due}
              </span>
            )}
          </div>
        );
      },
    },
    {
      key: "status",
      header: "Operational Status",
      render: (inst) => <StatusBadge status={inst.status} size="sm" />,
    },
    {
      key: "actions",
      header: "Actions",
      render: (inst) => (
        <Link
          href={`/lab/equipment/${inst.id}`}
          className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:text-blue-800"
        >
          <span>Manage</span>
          <ChevronRight className="w-3.5 h-3.5" />
        </Link>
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
                <Cpu className="w-6 h-6 text-blue-600" />
                Equipment & Instrument Master Register
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Asset governance, range boundaries, ISO 17025 metrological calibration validity, and
                service tracking.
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
                Register Instrument
              </button>
            </div>
          </div>

          {/* Expiring / Overdue Calibration Notice Banner */}
          {expiringData && expiringData.total > 0 && (
            <div className="bg-amber-50 border border-amber-200 p-4 rounded-xl flex items-start gap-3">
              <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
              <div className="flex-1">
                <h4 className="text-xs font-bold text-amber-900">
                  Attention: {expiringData.total} Instrument(s) Overdue or Expiring Within 30 Days
                </h4>
                <p className="text-[11px] text-amber-800 mt-0.5">
                  Under ISO/IEC 17025 Clause 6.4, expired instruments are automatically blocked from
                  test execution unless formally overridden by Quality Head.
                </p>
                <div className="flex flex-wrap gap-2 mt-2">
                  {expiringData.items.slice(0, 5).map((exp) => (
                    <Link
                      key={exp.instrument_id}
                      href={`/lab/equipment/${exp.instrument_id}`}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono font-semibold bg-white border border-amber-300 text-amber-900 hover:bg-amber-100 transition"
                    >
                      <span>{exp.asset_code}</span>:{" "}
                      {exp.is_overdue ? "OVERDUE" : `${exp.days_until_expiry}d left`}
                    </Link>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Filters Bar */}
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
            <div className="relative w-full md:w-80">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                placeholder="Search asset tag, name, or serial..."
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

              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="text-xs border border-slate-300 rounded-lg px-3 py-2 bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <option value="ALL">All Statuses</option>
                <option value="ACTIVE">ACTIVE</option>
                <option value="MAINTENANCE">MAINTENANCE</option>
                <option value="OUT_OF_SERVICE">OUT_OF_SERVICE</option>
                <option value="DECOMMISSIONED">DECOMMISSIONED</option>
              </select>
            </div>
          </div>

          {/* Table */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <DataTable
              columns={columns}
              data={instrumentsData?.items || []}
              isLoading={isLoading}
              emptyTitle="No equipment registered"
              emptyDescription="No equipment assets match your filter criteria."
            />
          </div>
        </div>

        {/* Register Instrument Modal */}
        {isModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
            <div className="bg-white rounded-2xl max-w-xl w-full p-6 shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150 max-h-[90vh] overflow-y-auto">
              <div className="flex items-center justify-between pb-4 border-b border-slate-200">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <Cpu className="w-5 h-5 text-blue-600" />
                  Register Laboratory Equipment Asset
                </h3>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleRegister} className="space-y-4 pt-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Internal Asset Code *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. CTM-2000-01"
                      value={form.instrument_id}
                      onChange={(e) => setForm({ ...form, instrument_id: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono uppercase"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Department / Section
                    </label>
                    <select
                      value={form.section_id}
                      onChange={(e) => setForm({ ...form, section_id: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value="">Unassigned</option>
                      {sections.map((s: LabSectionItem) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Equipment / Apparatus Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. 2000 kN Digital Compression Testing Machine"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Manufacturer
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. Aimil Ltd."
                      value={form.manufacturer}
                      onChange={(e) => setForm({ ...form, manufacturer: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Model Number
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. AIM-314E"
                      value={form.model_number}
                      onChange={(e) => setForm({ ...form, model_number: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Serial Number
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. SN-89211"
                      value={form.serial_number}
                      onChange={(e) => setForm({ ...form, serial_number: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Range Minimum
                    </label>
                    <input
                      type="number"
                      step="any"
                      value={form.range_minimum}
                      onChange={(e) => setForm({ ...form, range_minimum: Number(e.target.value) })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Range Maximum
                    </label>
                    <input
                      type="number"
                      step="any"
                      value={form.range_maximum}
                      onChange={(e) => setForm({ ...form, range_maximum: Number(e.target.value) })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Least Count / Resolution
                    </label>
                    <input
                      type="number"
                      step="any"
                      value={form.least_count}
                      onChange={(e) => setForm({ ...form, least_count: Number(e.target.value) })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Purchase Date
                    </label>
                    <input
                      type="date"
                      value={form.purchase_date}
                      onChange={(e) => setForm({ ...form, purchase_date: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Installation Date
                    </label>
                    <input
                      type="date"
                      value={form.installation_date}
                      onChange={(e) => setForm({ ...form, installation_date: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Calibration Frequency (Days)
                    </label>
                    <input
                      type="number"
                      min={1}
                      max={3650}
                      value={form.calibration_frequency_days}
                      onChange={(e) =>
                        setForm({ ...form, calibration_frequency_days: Number(e.target.value) })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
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
                    {isSubmitting ? "Registering..." : "Save Equipment"}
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
