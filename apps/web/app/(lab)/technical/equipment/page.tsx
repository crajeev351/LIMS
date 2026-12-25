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
          <div className="font-semibold text-ink flex items-center gap-2">
            <Cpu className="w-4 h-4 text-primary shrink-0" />
            {row.name}
          </div>
          <div className="text-xs text-ink-muted font-mono mt-0.5">
            Asset ID: {row.instrument_id}
          </div>
        </div>
      ),
    },
    {
      key: "section",
      header: "Department / Section",
      render: (row) => (
        <span className="text-xs font-medium text-ink-muted bg-canvas px-2 py-1 rounded border border-line">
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
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-status-error-tint text-status-error-ink border border-status-error/25">
              <ShieldAlert className="w-3.5 h-3.5 text-status-error" />
              Barred from Testing (Expired)
            </span>
          );
        }
        if (row.status !== "ACTIVE") {
          return (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-status-warning-tint text-status-warning-ink border border-signal-yellow/40">
              <Wrench className="w-3.5 h-3.5 text-status-warning-ink" />
              {row.status}
            </span>
          );
        }
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-status-success-tint text-status-success-ink border border-status-success/25">
            <ShieldCheck className="w-3.5 h-3.5 text-status-success" />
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
          return <span className="text-xs text-ink-subtle italic">No calibration record</span>;
        }
        const isOverdue = row.current_calibration_due < todayStr;
        return (
          <div
            className={`text-xs font-mono flex items-center gap-1 ${
              isOverdue ? "text-status-error font-bold" : "text-ink-muted"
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
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-primary bg-status-info-tint border border-primary/20 rounded-lg hover:bg-status-info-tint transition "
          >
            Specs
            <ChevronRight className="w-3 h-3" />
          </button>
          <Link
            href={`/lab/equipment/${row.id}`}
            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-ink-muted bg-canvas border border-line rounded-lg hover:bg-surface-muted/80 transition "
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
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-line pb-5">
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-primary">
                <Cpu className="w-4 h-4" /> Technical Manager Workspace
              </div>
              <h1 className="text-2xl font-bold text-ink tracking-tight mt-1">
                Equipment Availability & Calibration Health
              </h1>
              <p className="text-sm text-ink-muted mt-1">
                Monitor testing instrument readiness, ISO 17025 clause 6.4 compliance, and prevent
                sample testing on overdue equipment.
              </p>
            </div>
            <button
              onClick={() => refetchInstruments()}
              disabled={isFetching}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-medium text-ink-muted bg-white border border-line-strong rounded-lg hover:bg-surface-subtle transition  self-start sm:self-auto"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-primary" : ""}`}
              />
              Refresh Assets
            </button>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
            <div className="bg-white p-4 rounded-xl border border-line ">
              <div className="text-xs font-medium text-ink-muted uppercase tracking-wider">
                Total Equipment
              </div>
              <div className="text-2xl font-bold text-ink mt-1">{totalCount}</div>
              <div className="text-xs text-ink-subtle mt-1">Registered testing apparatus</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-status-success/25 bg-status-success-tint/20 ">
              <div className="text-xs font-medium text-status-success-ink uppercase tracking-wider">
                Testing Authorized
              </div>
              <div className="text-2xl font-bold text-status-success mt-1">{readyCount}</div>
              <div className="text-xs text-status-success mt-1">ISO 17025 compliant</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-status-error/25 bg-status-error-tint/20 ">
              <div className="text-xs font-medium text-status-error-ink uppercase tracking-wider">
                Barred from Testing
              </div>
              <div className="text-2xl font-bold text-status-error mt-1">{overdueCount}</div>
              <div className="text-xs text-status-error mt-1">Calibration overdue</div>
            </div>
            <div className="bg-white p-4 rounded-xl border border-signal-yellow/40 bg-status-warning-tint/20 ">
              <div className="text-xs font-medium text-status-warning-ink uppercase tracking-wider">
                Expiring Soon (&lt; 30d)
              </div>
              <div className="text-2xl font-bold text-status-warning-ink mt-1">{expiringCount}</div>
              <div className="text-xs text-status-warning-ink mt-1">Notice issued</div>
            </div>
          </div>

          {/* Overdue Warning Alert Banner if any */}
          {overdueCount > 0 && (
            <div className="bg-status-error-tint border border-status-error/25 p-4 rounded-xl flex items-start gap-3">
              <AlertOctagon className="w-5 h-5 text-status-error shrink-0 mt-0.5" />
              <div>
                <h4 className="text-xs font-bold text-status-error-ink">
                  ISO 17025 Testing Block in Effect: {overdueCount} Overdue Instrument(s)
                </h4>
                <p className="text-xs text-status-error-ink mt-0.5">
                  Analytical testing and job-card assignment on expired instruments are locked.
                  Quality Head override or accredited calibration is required to clear.
                </p>
              </div>
            </div>
          )}

          {/* Filters & Search */}
          <div className="flex flex-col sm:flex-row gap-3 items-center justify-between bg-white p-4 rounded-xl border border-line ">
            <div className="relative w-full sm:w-80">
              <Search className="w-4 h-4 text-ink-subtle absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search instrument name, asset code, serial..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-3 py-1.5 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white"
              />
            </div>
            <div className="flex items-center gap-2 w-full sm:w-auto">
              <Filter className="w-4 h-4 text-ink-subtle" />
              <select
                value={sectionFilter}
                onChange={(e) => setSectionFilter(e.target.value)}
                className="text-xs border border-line-strong rounded-lg px-3 py-1.5 bg-white text-ink-muted focus:outline-none focus:ring-2 focus:ring-primary/15 w-full sm:w-auto"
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
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4">
              <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl border border-line space-y-5 animate-in fade-in zoom-in-95 duration-100">
                <div className="flex items-start justify-between">
                  <div>
                    <span className="inline-flex items-center px-2 py-0.5 rounded text-2xs font-semibold bg-status-info-tint text-primary border border-primary/20 font-mono">
                      {selectedInst.instrument_id}
                    </span>
                    <h3 className="text-lg font-bold text-ink mt-1">{selectedInst.name}</h3>
                  </div>
                  <button
                    onClick={() => setSelectedInst(null)}
                    className="text-ink-subtle hover:text-ink-muted transition"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>

                <div className="space-y-3 bg-canvas p-4 rounded-xl border border-line text-xs">
                  <div className="flex justify-between py-1 border-b border-line">
                    <span className="text-ink-muted">Manufacturer & Model:</span>
                    <span className="font-semibold text-ink">
                      {selectedInst.manufacturer || "N/A"} ({selectedInst.model_number || "N/A"})
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-line">
                    <span className="text-ink-muted">Serial Number:</span>
                    <span className="font-semibold text-ink font-mono">
                      {selectedInst.serial_number || "N/A"}
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-line">
                    <span className="text-ink-muted">Operational Measuring Range:</span>
                    <span className="font-semibold text-ink font-mono">
                      {selectedInst.range_minimum ?? 0} to {selectedInst.range_maximum ?? "—"}
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-line">
                    <span className="text-ink-muted">Resolution / Least Count:</span>
                    <span className="font-semibold text-ink font-mono">
                      {selectedInst.least_count ?? "—"}
                    </span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-line">
                    <span className="text-ink-muted">Calibration Cycle:</span>
                    <span className="font-semibold text-ink font-mono">
                      Every {selectedInst.calibration_frequency_days} Days
                    </span>
                  </div>
                  <div className="flex justify-between py-1">
                    <span className="text-ink-muted">Current Due Date:</span>
                    <span className="font-semibold text-ink font-mono">
                      {selectedInst.current_calibration_due || "Not Calibrated"}
                    </span>
                  </div>
                </div>

                <div className="pt-2 flex justify-end gap-2">
                  <Link
                    href={`/lab/equipment/${selectedInst.id}`}
                    className="px-4 py-2 text-xs font-semibold text-white bg-primary hover:bg-primary-700 rounded-lg transition "
                  >
                    View Calibration Dossier
                  </Link>
                  <button
                    onClick={() => setSelectedInst(null)}
                    className="px-4 py-2 text-xs font-medium text-ink-muted bg-surface-muted hover:bg-surface-muted rounded-lg transition"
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
