"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  Plus,
  RefreshCw,
  UserCheck,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface DeviationItem {
  id: string;
  execution_id: string;
  deviation_type: string;
  description: string;
  reason_id?: string | null;
  parameter_id?: string | null;
  severity: string;
  immediate_action_taken?: string | null;
  reported_by_user_id: string;
  approved_by_user_id?: string | null;
  approved_at?: string | null;
  created_at: string;
}

export default function TestDeviationsConsolePage() {
  const { id } = useParams<{ id: string }>();
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getReasonsByCategory } = useTestingMetadata();

  const [deviations, setDeviations] = useState<DeviationItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  // Log Deviation Modal
  const [showLogModal, setShowLogModal] = useState(false);
  const [deviationType, setDeviationType] = useState("PROCEDURAL");
  const [severity, setSeverity] = useState("MAJOR");
  const [reasonId, setReasonId] = useState("");
  const [description, setDescription] = useState("");
  const [parameterId, setParameterId] = useState("");
  const [immediateAction, setImmediateAction] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const deviationReasons = getReasonsByCategory("DEVIATION");

  const loadDeviations = async () => {
    try {
      setIsLoading(true);
      const res = (await api.get(`/api/v1/lab/executions/${id}/deviations`)) as DeviationItem[];
      setDeviations(res);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load test deviations");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadDeviations();
  }, [id]);

  const handleRecordDeviation = async () => {
    if (!description) {
      toastError("Please enter a detailed description of the procedure deviation");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.post(`/api/v1/lab/executions/${id}/deviations`, {
        deviation_type: deviationType,
        severity: severity,
        description: description,
        reason_id: reasonId || undefined,
        parameter_id: parameterId || undefined,
        immediate_action_taken: immediateAction || undefined,
      });

      toastSuccess("Deviation logged and flagged for supervisor review");
      setShowLogModal(false);
      setDescription("");
      setReasonId("");
      setParameterId("");
      setImmediateAction("");
      loadDeviations();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to record deviation");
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
                  Method Deviation & Non-Conformance Log
                </h1>
                <p className="text-xs text-ink-subtle mt-0.5">
                  Execution ID: {id} | ISO/IEC 17025 Clause 7.10 Control of Nonconforming Work
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadDeviations}
                disabled={isLoading}
                className="px-3 py-1.5 text-xs font-medium border border-line rounded-lg text-ink-muted hover:bg-canvas flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>

              <button
                type="button"
                onClick={() => setShowLogModal(true)}
                className="px-3.5 py-1.5 text-xs font-semibold bg-signal-yellow text-white rounded-lg hover:bg-status-warning-ink flex items-center gap-1.5"
              >
                <Plus className="w-3.5 h-3.5" />
                Log Method Deviation
              </button>
            </div>
          </div>

          {/* Deviations List */}
          <div className="bg-white border border-line rounded-xl p-5  space-y-4">
            <h2 className="text-xs font-bold text-ink-subtle uppercase tracking-wider">
              Recorded Deviations ({deviations.length})
            </h2>

            {deviations.length > 0 ? (
              <div className="overflow-x-auto border border-line rounded-lg">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-canvas border-b border-line text-ink-subtle font-semibold">
                      <th className="p-3">Type & Severity</th>
                      <th className="p-3">Description</th>
                      <th className="p-3">Immediate Action</th>
                      <th className="p-3">Supervisor Sign-Off</th>
                      <th className="p-3">Reported At</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {deviations.map((item) => (
                      <tr key={item.id} className="hover:bg-canvas/50">
                        <td className="p-3">
                          <div className="space-y-1">
                            <span className="font-bold text-ink block">{item.deviation_type}</span>
                            <span
                              className={`inline-flex px-2 py-0.5 rounded text-3xs font-bold ${
                                item.severity === "CRITICAL"
                                  ? "bg-status-error-tint text-status-error-ink"
                                  : item.severity === "MAJOR"
                                    ? "bg-status-warning-tint text-status-warning-ink"
                                    : "bg-status-info-tint text-primary-800"
                              }`}
                            >
                              {item.severity}
                            </span>
                          </div>
                        </td>
                        <td className="p-3 text-ink">
                          <p className="max-w-md">{item.description}</p>
                          {item.parameter_id && (
                            <span className="text-3xs text-ink-subtle mt-0.5 block">
                              Param: {item.parameter_id}
                            </span>
                          )}
                        </td>
                        <td className="p-3 text-ink-muted">{item.immediate_action_taken || "—"}</td>
                        <td className="p-3">
                          {item.approved_by_user_id ? (
                            <span className="inline-flex items-center gap-1 text-2xs font-bold text-status-success-ink bg-status-success-tint px-2 py-0.5 rounded border border-status-success/25">
                              <UserCheck className="w-3 h-3 text-status-success" />
                              Approved
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-2xs font-bold text-status-warning-ink bg-status-warning-tint px-2 py-0.5 rounded border border-signal-yellow/40">
                              <Clock className="w-3 h-3 text-status-warning-ink" />
                              Pending Approval
                            </span>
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
                <CheckCircle2 className="w-8 h-8 mx-auto text-status-success" />
                <p className="text-xs text-ink-subtle">
                  No method deviations or non-conformances recorded.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Log Deviation Modal */}
        {showLogModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-status-warning-ink">
                <AlertTriangle className="w-6 h-6" />
                <h3 className="text-base font-bold text-ink">Log Method Deviation</h3>
              </div>
              <p className="text-xs text-ink-subtle">
                Formally record standard test deviations, environmental anomalies, or equipment
                substitutions for ISO 17025 compliance.
              </p>

              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Deviation Type
                    </label>
                    <select
                      value={deviationType}
                      onChange={(e) => setDeviationType(e.target.value)}
                      className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink"
                    >
                      <option value="PROCEDURAL">Procedural Deviation</option>
                      <option value="ENVIRONMENTAL">Environmental Tolerance Breach</option>
                      <option value="EQUIPMENT">Equipment Substitution</option>
                      <option value="SAMPLE_CONDITION">Specimen Anomaly</option>
                      <option value="OTHER">Other Deviation</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Severity
                    </label>
                    <select
                      value={severity}
                      onChange={(e) => setSeverity(e.target.value)}
                      className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink"
                    >
                      <option value="MINOR">Minor (No impact on validity)</option>
                      <option value="MAJOR">Major (Potential measurement impact)</option>
                      <option value="CRITICAL">Critical (Non-conforming work)</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Reason from Catalogue
                  </label>
                  <select
                    value={reasonId}
                    onChange={(e) => setReasonId(e.target.value)}
                    className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink"
                  >
                    <option value="">Select reason from catalogue...</option>
                    {deviationReasons.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title} ({r.code})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Detailed Description <span className="text-status-error">*</span>
                  </label>
                  <textarea
                    rows={3}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Describe specific standard clause violated or unexpected condition..."
                    className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Immediate Action Taken
                  </label>
                  <input
                    type="text"
                    value={immediateAction}
                    onChange={(e) => setImmediateAction(e.target.value)}
                    placeholder="e.g. Recalibrated baseline, paused test..."
                    className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowLogModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-ink-subtle hover:bg-canvas rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleRecordDeviation}
                  disabled={isSubmitting}
                  className="px-4 py-2 text-xs font-semibold bg-signal-yellow text-white rounded-lg hover:bg-status-warning-ink"
                >
                  {isSubmitting ? "Logging..." : "Log Deviation"}
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
