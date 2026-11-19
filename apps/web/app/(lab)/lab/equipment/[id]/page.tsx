"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  AlertOctagon,
  ArrowLeft,
  Award,
  Cpu,
  FileCheck2,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { useToast } from "@/components/ui/Toast";
import { LoadingSpinner } from "@/components/feedback/LoadingSpinner";
import { ErrorState } from "@/components/ui/ErrorState";
import type { CalibrationItem } from "@lims/shared-types";

export default function EquipmentDetailPage() {
  const routeParams = useParams();
  const id = String(routeParams?.id || "");
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [isCalibModalOpen, setIsCalibModalOpen] = useState(false);
  const [isOverrideModalOpen, setIsOverrideModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Calibration Form State
  const [calibForm, setCalibForm] = useState({
    calibrated_by_agency: "",
    certificate_number: "",
    calibration_date: new Date().toISOString().slice(0, 10),
    due_date: new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10),
    uncertainty_measurement: "+/- 0.5% at k=2",
    traceability_details: "National Physical Laboratory (NPL) Primary Standards",
  });

  // Override Form State
  const [overrideReason, setOverrideReason] = useState("");

  // Queries
  const {
    data: instrument,
    isLoading: isInstLoading,
    error: instError,
    refetch: refetchInst,
  } = useQuery({
    queryKey: ["lab", "equipment", id],
    queryFn: () => api.getLabInstrument(id),
    enabled: !!id,
  });

  const { data: readiness, refetch: refetchReadiness } = useQuery({
    queryKey: ["lab", "equipment", id, "readiness"],
    queryFn: () => api.getInstrumentReadiness(id),
    enabled: !!id,
  });

  const {
    data: calibrationsData,
    isLoading: isCalibsLoading,
    refetch: refetchCalibs,
  } = useQuery({
    queryKey: ["lab", "equipment", id, "calibrations"],
    queryFn: () => api.getInstrumentCalibrations(id),
    enabled: !!id,
  });

  const isReadyForTesting = Boolean(
    readiness?.is_ready_for_testing ?? (readiness as any)?.is_usable_for_testing
  );

  const handleRecordCalibration = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!calibForm.calibrated_by_agency || !calibForm.certificate_number) {
      toastError("Validation Error", "Agency and certificate number are required.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.createInstrumentCalibration(id, {
        calibrated_by_agency: calibForm.calibrated_by_agency.trim(),
        certificate_number: calibForm.certificate_number.trim(),
        calibration_date: calibForm.calibration_date,
        due_date: calibForm.due_date || undefined,
        uncertainty_measurement: calibForm.uncertainty_measurement.trim() || undefined,
        traceability_details: calibForm.traceability_details.trim() || undefined,
      });

      toastSuccess("Calibration Recorded", `Certificate ${calibForm.certificate_number} recorded.`);
      setIsCalibModalOpen(false);
      refetchInst();
      refetchReadiness();
      refetchCalibs();
    } catch (err: any) {
      toastError("Submission Failed", err?.message || "Failed to record calibration.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleOverrideCalibration = async (e: React.FormEvent) => {
    e.preventDefault();
    if (overrideReason.trim().length < 10) {
      toastError("Validation Error", "Please provide detailed justification (min 10 characters).");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.overrideInstrumentCalibration(id, {
        override_reason: overrideReason.trim(),
      });

      toastSuccess("Override Authorized", "Quality Head override recorded in audit log.");
      setIsOverrideModalOpen(false);
      setOverrideReason("");
      refetchInst();
      refetchReadiness();
      refetchCalibs();
    } catch (err: any) {
      toastError("Override Failed", err?.message || "Failed to record override.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const calibColumns: Column<CalibrationItem>[] = [
    {
      key: "certificate_number",
      header: "Certificate Ref",
      render: (c) => (
        <span className="font-mono font-bold text-xs text-blue-700 bg-blue-50 border border-blue-200 px-2 py-0.5 rounded">
          {c.certificate_number}
        </span>
      ),
    },
    {
      key: "calibrated_by_agency",
      header: "Calibrating Metrology Agency",
      render: (c) => (
        <div>
          <div className="font-medium text-slate-900 text-xs">{c.calibrated_by_agency}</div>
          {c.traceability_details && (
            <div className="text-[11px] text-slate-500 line-clamp-1 mt-0.5">
              Traceability: {c.traceability_details}
            </div>
          )}
        </div>
      ),
    },
    {
      key: "calibration_date",
      header: "Date Executed",
      render: (c) => <span className="font-mono text-xs text-slate-700">{c.calibration_date}</span>,
    },
    {
      key: "due_date",
      header: "Valid Until",
      render: (c) => {
        const isExp = c.due_date ? new Date(c.due_date) < new Date() : false;
        return (
          <span
            className={`font-mono text-xs font-semibold ${
              isExp ? "text-red-700" : "text-emerald-700"
            }`}
          >
            {c.due_date ? `${c.due_date} (${c.days_until_expiry ?? 0}d)` : "N/A"}
          </span>
        );
      },
    },
    {
      key: "uncertainty_measurement",
      header: "Uncertainty (k=2)",
      render: (c) => (
        <span className="font-mono text-xs text-slate-600">
          {c.uncertainty_measurement || "Unspecified"}
        </span>
      ),
    },
    {
      key: "status",
      header: "Compliance Status",
      render: (c) => <StatusBadge status={c.status} size="sm" />,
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
          {/* Breadcrumb Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <Link
                href="/lab/equipment"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800 transition mb-2"
              >
                <ArrowLeft className="w-3.5 h-3.5" /> Back to Equipment Register
              </Link>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-3">
                <span className="font-mono text-blue-700 bg-blue-50 border border-blue-200 px-3 py-1 rounded-xl text-lg">
                  {instrument?.instrument_id || "Loading..."}
                </span>
                <span>{instrument?.name || "Equipment Specifications"}</span>
              </h1>
            </div>

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => {
                  refetchInst();
                  refetchReadiness();
                  refetchCalibs();
                }}
                className="p-2 bg-white text-slate-600 hover:text-slate-900 border border-slate-300 rounded-lg shadow-2xs hover:bg-slate-50 transition"
              >
                <RefreshCw className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setIsCalibModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-blue-600 rounded-lg hover:bg-blue-700 transition shadow-sm"
              >
                <Plus className="w-4 h-4" />
                Record Calibration
              </button>
            </div>
          </div>

          {isInstLoading ? (
            <div className="p-12 text-center flex flex-col items-center justify-center">
              <LoadingSpinner size="lg" />
              <p className="mt-3 text-xs text-slate-500">Loading equipment asset details...</p>
            </div>
          ) : instError || !instrument ? (
            <ErrorState
              title="Equipment Asset Not Found"
              message="The requested equipment asset could not be loaded or may have been decommissioned."
              onRetry={() => refetchInst()}
            />
          ) : (
            <>
              {/* ISO 17025 Testing Readiness Card */}
              {readiness && (
                <div
                  className={`p-5 rounded-2xl border transition shadow-sm flex flex-col md:flex-row items-center justify-between gap-4 ${
                    isReadyForTesting
                      ? "bg-emerald-50/70 border-emerald-200"
                      : "bg-red-50/70 border-red-200"
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <div
                      className={`p-3 rounded-xl text-white ${
                        isReadyForTesting ? "bg-emerald-600" : "bg-red-600"
                      }`}
                    >
                      {isReadyForTesting ? (
                        <ShieldCheck className="w-6 h-6" />
                      ) : (
                        <AlertOctagon className="w-6 h-6" />
                      )}
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-sm font-bold text-slate-900">
                          ISO/IEC 17025 Clause 6.4 Testing Readiness Status:
                        </h3>
                        <span
                          className={`text-xs font-bold px-2 py-0.5 rounded ${
                            isReadyForTesting
                              ? "bg-emerald-200 text-emerald-900"
                              : "bg-red-200 text-red-900"
                          }`}
                        >
                          {isReadyForTesting ? "READY FOR TESTING" : "TESTING BLOCKED"}
                        </span>
                      </div>
                      <p className="text-xs text-slate-600 mt-0.5">
                        {isReadyForTesting
                          ? "Metrological calibration is valid and verified. Instrument is authorized for specimen testing."
                          : `Calibration status: ${readiness.calibration_status}. ${
                              readiness.blocking_reasons?.join(" • ") ||
                              "Requires certified calibration."
                            }`}
                      </p>
                    </div>
                  </div>

                  {!isReadyForTesting && (
                    <button
                      type="button"
                      onClick={() => setIsOverrideModalOpen(true)}
                      className="px-4 py-2 text-xs font-bold text-amber-900 bg-amber-100 hover:bg-amber-200 border border-amber-300 rounded-lg transition shadow-2xs flex items-center gap-1.5 shrink-0"
                    >
                      <ShieldAlert className="w-4 h-4 text-amber-700" />
                      Quality Head Override
                    </button>
                  )}
                </div>
              )}

              {/* Technical Specifications Grid */}
              <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-4">
                <h3 className="text-base font-bold text-slate-900 border-b border-slate-100 pb-3 flex items-center gap-2">
                  <Cpu className="w-5 h-5 text-blue-600" />
                  Technical & Metrological Specifications
                </h3>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <span className="text-slate-500 block">Manufacturer</span>
                    <span className="font-semibold text-slate-900 text-sm mt-0.5 block">
                      {instrument.manufacturer || "—"}
                    </span>
                  </div>
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <span className="text-slate-500 block">Model Number</span>
                    <span className="font-semibold text-slate-900 text-sm mt-0.5 block">
                      {instrument.model_number || "—"}
                    </span>
                  </div>
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <span className="text-slate-500 block">Serial Number</span>
                    <span className="font-semibold font-mono text-slate-900 text-sm mt-0.5 block">
                      {instrument.serial_number || "—"}
                    </span>
                  </div>
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <span className="text-slate-500 block">Operating Section</span>
                    <span className="font-semibold text-slate-900 text-sm mt-0.5 block">
                      {instrument.section_name || "General Lab"}
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <span className="text-slate-500 block">Operational Range</span>
                    <span className="font-semibold font-mono text-slate-900 text-sm mt-0.5 block">
                      {instrument.range_minimum != null && instrument.range_maximum != null
                        ? `${instrument.range_minimum} – ${instrument.range_maximum} ${
                            instrument.unit_symbol || ""
                          }`
                        : "Unbounded"}
                    </span>
                  </div>
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <span className="text-slate-500 block">Least Count / Resolution</span>
                    <span className="font-semibold font-mono text-slate-900 text-sm mt-0.5 block">
                      {instrument.least_count != null ? instrument.least_count : "—"}
                    </span>
                  </div>
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <span className="text-slate-500 block">Commissioning Date</span>
                    <span className="font-semibold text-slate-900 text-sm mt-0.5 block">
                      {instrument.installation_date || "—"}
                    </span>
                  </div>
                  <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                    <span className="text-slate-500 block">Calibration Frequency</span>
                    <span className="font-semibold text-slate-900 text-sm mt-0.5 block">
                      Every {instrument.calibration_frequency_days} Days
                    </span>
                  </div>
                </div>
              </div>

              {/* Calibration History Table */}
              <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
                <div className="p-5 border-b border-slate-200 flex items-center justify-between">
                  <div>
                    <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                      <FileCheck2 className="w-5 h-5 text-blue-600" />
                      Metrological Calibration History
                    </h3>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Records of external certifications, calibration certificates, and
                      traceabilities.
                    </p>
                  </div>
                </div>

                <DataTable
                  columns={calibColumns}
                  data={calibrationsData?.items || []}
                  isLoading={isCalibsLoading}
                  emptyTitle="No calibration records found"
                  emptyDescription="No calibration certificates have been recorded for this asset."
                />
              </div>
            </>
          )}
        </div>

        {/* Record Calibration Modal */}
        {isCalibModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150">
              <div className="flex items-center justify-between pb-4 border-b border-slate-200">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <Award className="w-5 h-5 text-blue-600" />
                  Record Calibration Event
                </h3>
                <button
                  type="button"
                  onClick={() => setIsCalibModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleRecordCalibration} className="space-y-4 pt-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Certificate Reference Number *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. CAL-2026-981"
                      value={calibForm.certificate_number}
                      onChange={(e) =>
                        setCalibForm({ ...calibForm, certificate_number: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Calibrating Metrology Agency *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. National Metrology Centre / Aimil"
                      value={calibForm.calibrated_by_agency}
                      onChange={(e) =>
                        setCalibForm({ ...calibForm, calibrated_by_agency: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Calibration Execution Date *
                    </label>
                    <input
                      type="date"
                      required
                      value={calibForm.calibration_date}
                      onChange={(e) =>
                        setCalibForm({ ...calibForm, calibration_date: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Next Expiry Due Date *
                    </label>
                    <input
                      type="date"
                      required
                      value={calibForm.due_date}
                      onChange={(e) => setCalibForm({ ...calibForm, due_date: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Measurement Uncertainty (e.g. at k=2, 95% confidence)
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. +/- 0.5% at k=2"
                    value={calibForm.uncertainty_measurement}
                    onChange={(e) =>
                      setCalibForm({ ...calibForm, uncertainty_measurement: e.target.value })
                    }
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Metrological Traceability Details
                  </label>
                  <textarea
                    rows={2}
                    placeholder="e.g. Traceable to primary national standards maintained at NPL India"
                    value={calibForm.traceability_details}
                    onChange={(e) =>
                      setCalibForm({ ...calibForm, traceability_details: e.target.value })
                    }
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-200">
                  <button
                    type="button"
                    onClick={() => setIsCalibModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-sm disabled:opacity-50"
                  >
                    {isSubmitting ? "Saving..." : "Record Certificate"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Quality Head Override Modal */}
        {isOverrideModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-red-200 animate-in fade-in zoom-in duration-150">
              <div className="flex items-center justify-between pb-4 border-b border-slate-200">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <ShieldAlert className="w-5 h-5 text-amber-600" />
                  Quality Head Emergency Calibration Override
                </h3>
                <button
                  type="button"
                  onClick={() => setIsOverrideModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleOverrideCalibration} className="space-y-4 pt-4">
                <div className="p-3.5 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-900">
                  <span className="font-bold">ISO/IEC 17025 Compliance Notice:</span> Overriding an
                  expired instrument requires technical justification from the Quality Head. This
                  action is permanently recorded in the tenant audit log and referenced on
                  subsequent test certificates.
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Formal Technical Justification * (Min. 10 chars)
                  </label>
                  <textarea
                    rows={4}
                    required
                    placeholder="Provide specific technical justification for provisional testing (e.g. In-house daily verification check passed against master standard; agency recalibration scheduled for 18-Nov-2026)..."
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-amber-500 text-slate-900"
                  />
                </div>

                <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-200">
                  <button
                    type="button"
                    onClick={() => setIsOverrideModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-bold text-white bg-amber-600 hover:bg-amber-700 rounded-lg transition shadow-sm disabled:opacity-50"
                  >
                    {isSubmitting ? "Authorizing..." : "Authorize Override"}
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
