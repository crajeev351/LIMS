"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  AlertOctagon,
  ChevronRight,
  Clock,
  Cpu,
  Filter,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Wrench,
  X,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import type { LabInstrumentItem, LabSectionItem } from "@lims/shared-types";

export default function TechnicalEquipmentPage() {
  const { laboratory, user, logout } = useLabAuth();

  const [search, setSearch] = useState("");
  const [sectionFilter, setSectionFilter] = useState("ALL");
  const [selectedInst, setSelectedInst] = useState<LabInstrumentItem | null>(null);

  // Queries
  const {
    data: instData,
    isLoading: isInstLoading,
    refetch: refetchInstruments,
    isFetching,
  } = useQuery({
    queryKey: ["technical", "equipment", sectionFilter],
    queryFn: () =>
      api.getLabInstruments({
        section_id: sectionFilter !== "ALL" ? sectionFilter : undefined,
      }),
  });

  const { data: sectionsData } = useQuery({
    queryKey: ["lab", "sections"],
    queryFn: () => api.getLabSections(),
  });

  const { data: expiringData } = useQuery({
    queryKey: ["lab", "equipment", "expiring"],
    queryFn: () => api.getExpiringCalibrations({ within_days: 30, include_overdue: true }),
  });

  const instruments: LabInstrumentItem[] = instData?.items || [];
  const sections: LabSectionItem[] = sectionsData || [];
  const expiring = expiringData?.items || [];

  const todayStr = new Date().toISOString().slice(0, 10);

  // Status counters
  const totalCount = instruments.length;
  const overdueCount = instruments.filter(
    (i) => i.current_calibration_due && i.current_calibration_due < todayStr
  ).length;
  const readyCount = instruments.filter(
    (i) =>
      i.status === "ACTIVE" && (!i.current_calibration_due || i.current_calibration_due >= todayStr)
  ).length;
  const expiringCount = expiring.filter((e) => !e.is_overdue).length;

  const filtered = instruments.filter((i) => {
    const matchSearch =
      i.name.toLowerCase().includes(search.toLowerCase()) ||
      i.instrument_id.toLowerCase().includes(search.toLowerCase()) ||
      (i.serial_number && i.serial_number.toLowerCase().includes(search.toLowerCase()));
    return matchSearch;
  });

  const columns: Column<LabInstrumentItem>[] = [
    {
      key: "code",
      header: "Asset Code & Instrument",
      render: (row) => (
        <div>
          <div className="font-semibold text-slate-900 flex items-center gap-2">
            <Cpu className="w-4 h-4 text-blue-600 shrink-0" />
            {row.name}
          </div>
          <div className="text-xs text-slate-500 font-mono mt-0.5">
            Asset ID: {row.instrument_id}
          </div>
        </div>
      ),
    },
    {
      key: "section",
      header: "Department / Section",
      render: (row) => (
        <span className="text-xs font-medium text-slate-600 bg-slate-50 px-2 py-1 rounded border border-slate-200">
          {row.section_name || "General"}
        </span>
      ),
    },
    {
      key: "compliance",
      header: "ISO 17025 Compliance Status",
      render: (row) => {
        const isOverdue = row.current_calibration_due && row.current_calibration_due < todayStr;
        if (isOverdue) {
          return (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200">
              <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
              Barred from Testing (Expired)
            </span>
          );
        }
        if (row.status !== "ACTIVE") {
          return (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
              <Wrench className="w-3.5 h-3.5 text-amber-600" />
              {row.status}
            </span>
          );
        }
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
            Authorized for Testing
          </span>
        );
      },
    },
    {
      key: "calibration",
      header: "Calibration Due Date",
      render: (row) => {
        if (!row.current_calibration_due) {
          return <span className="text-xs text-slate-400 italic">No calibration record</span>;
        }
        const isOverdue = row.current_calibration_due < todayStr;
        return (
          <div
            className={`text-xs font-mono flex items-center gap-1 ${
              isOverdue ? "text-rose-600 font-bold" : "text-slate-700"
            }`}
          >
            <Clock className="w-3 h-3" />
            {row.current_calibration_due}
          </div>
        );
      },
    },
    {
      key: "actions",
      header: "Technical Specifications",
      render: (row) => (
        <div className="flex items-center gap-2">
          <button
            onClick={() => setSelectedInst(row)}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-blue-700 bg-blue-50 border border-blue-200 rounded-lg hover:bg-blue-100 transition shadow-2xs"
          >
            Specs
            <ChevronRight className="w-3 h-3" />
          </button>
          <Link
            href={`/lab/equipment/${row.id}`}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-slate-700 bg-slate-50 border border-slate-200 rounded-lg hover:bg-slate-100 transition shadow-2xs"
          >
            History
          </Link>
        </div>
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
                <Cpu className="w-4 h-4" /> Technical Manager Workspace
              </div>
              <h1 className="text-2xl font-bold text-slate-900 tracking-tight mt-1">
                Equipment Availability & Calibration Health
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Monitor testing instrument readiness, ISO 17025 clause 6.4 compliance, and prevent
                sample testing on overdue equipment.
              </p>
            </div>
            <button
              onClick={() => refetchInstruments()}
              disabled={isFetching}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-2xs self-start sm:self-auto"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-blue-600" : ""}`}
              />
              Refresh Assets
            </button>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
            <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-2xs">
              <div className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Total Equipment
              </div>
              <div className="text-2xl font-bold text-slate-900 mt-1">{totalCount}</div>
              <div className="text-xs text-slate-400 mt-1">Registered testing apparatus</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-emerald-200 bg-emerald-50/20 shadow-2xs">
              <div className="text-xs font-medium text-emerald-700 uppercase tracking-wider">
                Testing Authorized
              </div>
              <div className="text-2xl font-bold text-emerald-600 mt-1">{readyCount}</div>
              <div className="text-xs text-emerald-600 mt-1">ISO 17025 compliant</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-rose-200 bg-rose-50/20 shadow-2xs">
              <div className="text-xs font-medium text-rose-700 uppercase tracking-wider">
                Barred from Testing
              </div>
              <div className="text-2xl font-bold text-rose-600 mt-1">{overdueCount}</div>
              <div className="text-xs text-rose-600 mt-1">Calibration overdue</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-amber-200 bg-amber-50/20 shadow-2xs">
              <div className="text-xs font-medium text-amber-700 uppercase tracking-wider">
                Expiring Soon (&lt; 30d)
              </div>
              <div className="text-2xl font-bold text-amber-600 mt-1">{expiringCount}</div>
              <div className="text-xs text-amber-600 mt-1">Notice issued</div>
            </div>
          </div>

          {/* Overdue Warning Alert Banner if any */}
          {overdueCount > 0 && (
            <div className="bg-rose-50 border border-rose-200 p-4 rounded-xl flex items-start gap-3">
              <AlertOctagon className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
              <div>
                <h4 className="text-xs font-bold text-rose-900">
                  ISO 17025 Testing Block in Effect: {overdueCount} Overdue Instrument(s)
                </h4>
                <p className="text-xs text-rose-700 mt-0.5">
                  Analytical testing and job-card assignment on expired instruments are locked.
                  Quality Head override or accredited calibration is required to clear.
                </p>
              </div>
            </div>
          )}

          {/* Filters & Search */}
          <div className="flex flex-col sm:flex-row gap-3 items-center justify-between bg-white p-4 rounded-xl border border-slate-200 shadow-2xs">
            <div className="relative w-full sm:w-80">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search instrument name, asset code, serial..."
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
                <option value="ALL">All Sections ({instruments.length})</option>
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
            data={filtered}
            columns={columns}
            isLoading={isInstLoading}
            emptyTitle="No Instruments Found"
            emptyDescription="No instruments found matching filter criteria."
          />

          {/* Specs Modal */}
          {selectedInst && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-2xs">
              <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl border border-slate-200 space-y-5 animate-in fade-in zoom-in-95 duration-100">
                <div className="flex items-start justify-between">
                  <div>
                    <span className="inline-flex items-center px-2 py-0.5 rounded text-2xs font-semibold bg-blue-50 text-blue-700 border border-blue-200 font-mono">
                      {selectedInst.instrument_id}
                    </span>
                    <h3 className="text-lg font-bold text-slate-900 mt-1">{selectedInst.name}</h3>
                  </div>
                  <button
                    onClick={() => setSelectedInst(null)}
                    className="text-slate-400 hover:text-slate-600 transition"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>

                <div className="space-y-3 bg-slate-50 p-4 rounded-xl border border-slate-200 text-xs">
                  <div className="flex justify-between py-1 border-b border-slate-200">
                    <span className="text-slate-500">Manufacturer & Model:</span>
                    <span className="font-semibold text-slate-800">
                      {selectedInst.manufacturer || "N/A"} ({selectedInst.model_number || "N/A"})
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-slate-200">
                    <span className="text-slate-500">Serial Number:</span>
                    <span className="font-semibold text-slate-800 font-mono">
                      {selectedInst.serial_number || "N/A"}
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-slate-200">
                    <span className="text-slate-500">Operational Measuring Range:</span>
                    <span className="font-semibold text-slate-800 font-mono">
                      {selectedInst.range_minimum ?? 0} to {selectedInst.range_maximum ?? "—"}
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-slate-200">
                    <span className="text-slate-500">Resolution / Least Count:</span>
                    <span className="font-semibold text-slate-800 font-mono">
                      {selectedInst.least_count ?? "—"}
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-slate-200">
                    <span className="text-slate-500">Calibration Cycle:</span>
                    <span className="font-semibold text-slate-800 font-mono">
                      Every {selectedInst.calibration_frequency_days} Days
                    </span>
                  </div>
                  <div className="flex justify-between py-1">
                    <span className="text-slate-500">Current Due Date:</span>
                    <span className="font-semibold text-slate-800 font-mono">
                      {selectedInst.current_calibration_due || "Not Calibrated"}
                    </span>
                  </div>
                </div>

                <div className="pt-2 flex justify-end gap-2">
                  <Link
                    href={`/lab/equipment/${selectedInst.id}`}
                    className="px-4 py-2 text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-2xs"
                  >
                    View Calibration Dossier
                  </Link>
                  <button
                    onClick={() => setSelectedInst(null)}
                    className="px-4 py-2 text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-lg transition"
                  >
                    Close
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
