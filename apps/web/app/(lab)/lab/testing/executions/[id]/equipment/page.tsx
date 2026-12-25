"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  Cpu,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface EquipmentUsageItem {
  id: string;
  instrument_id: string;
  instrument_name?: string | null;
  instrument_serial?: string | null;
  is_calibration_valid: boolean;
  calibration_expiry_date?: string | null;
  calibration_certificate_number?: string | null;
  override_applied: boolean;
  override_justification?: string | null;
  supervisor_user_id?: string | null;
  usage_start_time?: string | null;
  usage_end_time?: string | null;
  created_at: string;
}

export default function TestEquipmentConsolePage() {
  const { id } = useParams<{ id: string }>();
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getReasonsByCategory, settings } = useTestingMetadata();

  const [equipmentList, setEquipmentList] = useState<EquipmentUsageItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  // Add Equipment Modal State
  const [showAddModal, setShowAddModal] = useState(false);
  const [instrumentId, setInstrumentId] = useState("");
  const [startTime, setStartTime] = useState("");
  const [endTime, setEndTime] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Supervisor Override State (if calibration expired)
  const [requiresOverride, setRequiresOverride] = useState(false);
  const [overrideReasonId, setOverrideReasonId] = useState("");
  const [overrideJustification, setOverrideJustification] = useState("");
  const [supervisorUserId, setSupervisorUserId] = useState("");

  const calibrationReasons = getReasonsByCategory("CALIBRATION_OVERRIDE");

  const loadEquipment = async () => {
    try {
      setIsLoading(true);
      const res = (await api.get(`/api/v1/lab/executions/${id}/equipment`)) as EquipmentUsageItem[];
      setEquipmentList(res);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load equipment usage");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadEquipment();
  }, [id]);

  const handleRecordUsage = async () => {
    if (!instrumentId) {
      toastError("Please enter or select a valid Instrument ID");
      return;
    }
    if (requiresOverride && (!overrideReasonId || !overrideJustification)) {
      toastError(
        "Supervisor justification and reason catalogue item are required for calibration override"
      );
      return;
    }

    try {
      setIsSubmitting(true);
      await api.post(`/api/v1/lab/executions/${id}/equipment`, {
        instrument_id: instrumentId,
        usage_start_time: startTime ? new Date(startTime).toISOString() : undefined,
        usage_end_time: endTime ? new Date(endTime).toISOString() : undefined,
        override_reason_id: requiresOverride ? overrideReasonId : undefined,
        override_justification: requiresOverride ? overrideJustification : undefined,
        supervisor_user_id: requiresOverride ? supervisorUserId || undefined : undefined,
      });

      toastSuccess("Equipment usage recorded successfully");
      setShowAddModal(false);
      setInstrumentId("");
      setStartTime("");
      setEndTime("");
      setRequiresOverride(false);
      setOverrideJustification("");
      loadEquipment();
    } catch (err: any) {
      if (err?.message?.includes("Calibration expired") || err?.status === 400) {
        setRequiresOverride(true);
        toastError("Instrument calibration expired. Supervisor override authorization required.");
      } else {
        toastError(err instanceof Error ? err.message : "Failed to record equipment usage");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Technician"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-line pb-4">
            <div className="flex items-center gap-3">
              <Link
                href={`/lab/testing/executions/${id}`}
                className="p-2 rounded-lg border border-line hover:bg-canvas transition-colors"
                title="Back to Execution"
              >
                <ArrowLeft className="w-5 h-5 text-ink-muted" />
              </Link>
              <div>
                <h1 className="text-xl font-bold text-ink tracking-tight">
                  Equipment & Calibration Console
                </h1>
                <p className="text-xs text-ink-subtle mt-0.5">
                  Execution ID: {id} | Calibration Policy:{" "}
                  <span className="font-semibold text-primary">
                    {settings?.equipment_calibration_enforcement || "STRICT"}
                  </span>
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadEquipment}
                disabled={isLoading}
                className="px-3 py-1.5 text-xs font-medium border border-line rounded-lg text-ink-muted hover:bg-canvas flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>

              <button
                type="button"
                onClick={() => setShowAddModal(true)}
                className="px-3.5 py-1.5 text-xs font-semibold bg-primary text-white rounded-lg hover:bg-primary-700 flex items-center gap-1.5"
              >
                <Plus className="w-3.5 h-3.5" />
                Record Instrument Usage
              </button>
            </div>
          </div>

          {/* Active Instruments Table */}
          <div className="bg-white border border-line rounded-xl p-5  space-y-4">
            <h2 className="text-xs font-bold text-ink-subtle uppercase tracking-wider">
              Instruments Bound to Test Execution
            </h2>

            {equipmentList.length > 0 ? (
              <div className="overflow-x-auto border border-line rounded-lg">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-canvas border-b border-line text-ink-subtle font-semibold">
                      <th className="p-3">Instrument</th>
                      <th className="p-3">Calibration Status</th>
                      <th className="p-3">Certificate #</th>
                      <th className="p-3">Calibration Expiry</th>
                      <th className="p-3">Supervisor Override</th>
                      <th className="p-3">Recorded At</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {equipmentList.map((item) => (
                      <tr key={item.id} className="hover:bg-canvas/50">
                        <td className="p-3 font-semibold text-ink">
                          <div className="flex items-center gap-2">
                            <Cpu className="w-4 h-4 text-primary" />
                            <div>
                              <span>{item.instrument_name || "Testing Instrument"}</span>
                              <span className="block text-3xs font-mono text-ink-subtle">
                                ID: {item.instrument_id}
                              </span>
                            </div>
                          </div>
                        </td>
                        <td className="p-3">
                          {item.is_calibration_valid ? (
                            <span className="inline-flex items-center gap-1 text-2xs font-bold text-status-success-ink bg-status-success-tint px-2 py-0.5 rounded border border-status-success/25">
                              <ShieldCheck className="w-3 h-3 text-status-success" />
                              Valid Calibration
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-2xs font-bold text-status-error-ink bg-status-error-tint px-2 py-0.5 rounded border border-status-error/25">
                              <ShieldAlert className="w-3 h-3 text-status-error" />
                              Expired / Out of Cal
                            </span>
                          )}
                        </td>
                        <td className="p-3 font-mono text-ink-muted">
                          {item.calibration_certificate_number || "—"}
                        </td>
                        <td className="p-3 text-ink-muted">
                          {item.calibration_expiry_date
                            ? new Date(item.calibration_expiry_date).toLocaleDateString()
                            : "—"}
                        </td>
                        <td className="p-3">
                          {item.override_applied ? (
                            <div>
                              <span className="inline-flex items-center gap-1 text-2xs font-bold text-status-warning-ink bg-status-warning-tint px-2 py-0.5 rounded border border-signal-yellow/40">
                                <UserCheck className="w-3 h-3" /> Override Granted
                              </span>
                              {item.override_justification && (
                                <p className="text-3xs text-ink-subtle mt-0.5 italic">
                                  &ldquo;{item.override_justification}&rdquo;
                                </p>
                              )}
                            </div>
                          ) : (
                            <span className="text-3xs text-ink-subtle">Standard</span>
                          )}
                        </td>
                        <td className="p-3 text-3xs text-ink-subtle">
                          {new Date(item.created_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-8 text-center border-2 border-dashed border-line rounded-xl space-y-2">
                <Cpu className="w-8 h-8 mx-auto text-line-strong" />
                <p className="text-xs text-ink-subtle">
                  No instruments bound to this test execution yet.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Record Equipment Modal */}
        {showAddModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-primary">
                <Cpu className="w-6 h-6" />
                <h3 className="text-base font-bold text-ink">Record Equipment Usage</h3>
              </div>
              <p className="text-xs text-ink-subtle">
                Equipment usage binds traceable calibration records to this test run for ISO/IEC
                17025 compliance.
              </p>

              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Instrument UUID or Identifier <span className="text-status-error">*</span>
                  </label>
                  <input
                    type="text"
                    value={instrumentId}
                    onChange={(e) => setInstrumentId(e.target.value)}
                    placeholder="Enter instrument UUID from equipment master..."
                    className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink focus:ring-1 focus:ring-primary"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Usage Start Time
                    </label>
                    <input
                      type="datetime-local"
                      value={startTime}
                      onChange={(e) => setStartTime(e.target.value)}
                      className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Usage End Time
                    </label>
                    <input
                      type="datetime-local"
                      value={endTime}
                      onChange={(e) => setEndTime(e.target.value)}
                      className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink"
                    />
                  </div>
                </div>

                {/* Supervisor Override Drawer if instrument calibration expired */}
                {requiresOverride && (
                  <div className="p-3.5 bg-status-warning-tint border border-signal-yellow/40 rounded-xl space-y-2.5 text-xs">
                    <div className="flex items-center gap-1.5 font-bold text-status-warning-ink">
                      <AlertTriangle className="w-4 h-4 text-status-warning-ink shrink-0" />
                      <span>Calibration Lockout: Supervisor Override Required</span>
                    </div>
                    <p className="text-3xs text-status-warning-ink">
                      This instrument has an expired calibration. Under strict policy, usage is
                      prohibited unless authorized with formal justification.
                    </p>

                    <div>
                      <label className="block text-xs font-semibold text-ink-muted mb-1">
                        Override Reason Catalogue <span className="text-status-error">*</span>
                      </label>
                      <select
                        value={overrideReasonId}
                        onChange={(e) => setOverrideReasonId(e.target.value)}
                        className="w-full text-xs border border-signal-yellow/50 rounded-lg p-2 bg-white text-ink"
                      >
                        <option value="">Select calibration override reason...</option>
                        {calibrationReasons.map((r) => (
                          <option key={r.id} value={r.id}>
                            {r.title} ({r.code})
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label className="block text-xs font-semibold text-ink-muted mb-1">
                        Technical Justification <span className="text-status-error">*</span>
                      </label>
                      <textarea
                        rows={2}
                        value={overrideJustification}
                        onChange={(e) => setOverrideJustification(e.target.value)}
                        placeholder="Document verified reference standard, emergency authorization, or tolerance check..."
                        className="w-full text-xs border border-signal-yellow/50 rounded-lg p-2 bg-white text-ink"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-semibold text-ink-muted mb-1">
                        Authorizing Supervisor UUID
                      </label>
                      <input
                        type="text"
                        value={supervisorUserId}
                        onChange={(e) => setSupervisorUserId(e.target.value)}
                        placeholder="Supervisor user UUID..."
                        className="w-full text-xs border border-signal-yellow/50 rounded-lg p-2 bg-white text-ink"
                      />
                    </div>
                  </div>
                )}
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-ink-subtle hover:bg-canvas rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleRecordUsage}
                  disabled={isSubmitting}
                  className="px-4 py-2 text-xs font-semibold bg-primary text-white rounded-lg hover:bg-primary-700"
                >
                  {isSubmitting ? "Recording..." : "Save Equipment Usage"}
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
