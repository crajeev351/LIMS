"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, CheckCircle2, Info, RefreshCw, Repeat, ShieldAlert } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface RetestItemOutcome {
  retest_record_id: string;
  original_test_record_id: string;
  new_test_record_id: string;
  new_test_id_number: string;
  retest_type: string;
  status: string;
  initiated_at: string;
}

export default function TestRetestHubPage() {
  const { id } = useParams<{ id: string }>();
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getReasonsByCategory } = useTestingMetadata();

  const [datasheetId, setDatasheetId] = useState<string | null>(null);
  const [retestOutcome, setRetestOutcome] = useState<RetestItemOutcome | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Retest Initiation Modal
  const [showModal, setShowModal] = useState(false);
  const [retestType, setRetestType] = useState("FULL_TEST_REPEAT");
  const [reasonId, setReasonId] = useState("");
  const [justification, setJustification] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const retestReasons = getReasonsByCategory("RETEST");

  const loadRetestContext = async () => {
    try {
      setIsLoading(true);
      const ds = (await api.get(`/api/v1/lab/datasheets/by-execution/${id}`)) as any;
      setDatasheetId(ds.datasheet_id);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load retest context");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadRetestContext();
  }, [id]);

  const handleInitiateRetest = async () => {
    if (!datasheetId) return;
    if (!reasonId) {
      toastError("Please select a retest reason from the reason catalogue");
      return;
    }
    if (justification.trim().length < 5) {
      toastError("Please provide a thorough justification for the non-conformance retest");
      return;
    }

    try {
      setIsSubmitting(true);
      const res = (await api.post(`/api/v1/lab/datasheets/${datasheetId}/retest`, {
        retest_type: retestType,
        reason_id: reasonId,
        justification: justification,
      })) as RetestItemOutcome;

      setRetestOutcome(res);
      toastSuccess(`Retest spawned with suffix: ${res.new_test_id_number}`);
      setShowModal(false);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to initiate retest");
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
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-[#EDF0F3] pb-4">
            <div className="flex items-center gap-3">
              <Link
                href={`/lab/testing/executions/${id}`}
                className="p-2 rounded-lg border border-[#EDF0F3] hover:bg-[#F8FAFC] transition-colors"
                title="Back to Execution"
              >
                <ArrowLeft className="w-5 h-5 text-[#4A5568]" />
              </Link>
              <div>
                <h1 className="text-xl font-bold text-[#1A202C] tracking-tight">
                  Retest Initiation & Traceable Resampling Hub
                </h1>
                <p className="text-xs text-[#718096] mt-0.5">
                  Execution ID: {id} | ISO/IEC 17025 Clause 7.7 Non-conformance Retesting
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadRetestContext}
                disabled={isLoading}
                className="px-3 py-1.5 text-xs font-medium border border-[#EDF0F3] rounded-lg text-[#4A5568] hover:bg-[#F8FAFC] flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>

              <button
                type="button"
                onClick={() => setShowModal(true)}
                disabled={!datasheetId || isLoading}
                className="px-3.5 py-1.5 text-xs font-semibold bg-[#DC2626] text-white rounded-lg hover:bg-[#B91C1C] flex items-center gap-1.5 shadow-sm"
              >
                <Repeat className="w-3.5 h-3.5" />
                Initiate Test Retest
              </button>
            </div>
          </div>

          {/* Success Banner if Retest Created */}
          {retestOutcome && (
            <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-xl space-y-2 text-xs text-emerald-800">
              <div className="flex items-center gap-2 font-bold text-sm">
                <CheckCircle2 className="w-5 h-5 text-emerald-600" />
                <span>Retest Successfully Commissioned!</span>
              </div>
              <p>
                A child TestRecord has been spawned with identifier{" "}
                <span className="font-mono font-bold bg-white px-2 py-0.5 rounded border border-emerald-300">
                  {retestOutcome.new_test_id_number}
                </span>{" "}
                and linked to the parent test in the retest audit ledger.
              </p>
              <div className="flex items-center gap-4 text-3xs text-[#718096] pt-1">
                <span>Retest Type: {retestOutcome.retest_type}</span>
                <span>Status: {retestOutcome.status}</span>
                <span>Initiated: {new Date(retestOutcome.initiated_at).toLocaleString()}</span>
              </div>
            </div>
          )}

          {/* Information & Guidelines Card */}
          <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
            <h2 className="text-xs font-bold text-[#718096] uppercase tracking-wider">
              ISO/IEC 17025 Retest Quality Policy
            </h2>
            <div className="space-y-3 text-xs text-[#4A5568]">
              <div className="flex items-start gap-3 p-3 bg-[#F8FAFC] rounded-lg border border-[#EDF0F3]">
                <Info className="w-5 h-5 text-[#003EED] shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold text-[#1A202C]">
                    Full Test Repeat vs Observation Repeat:
                  </span>
                  <p className="mt-0.5">
                    A <strong>Full Test Repeat</strong> generates a new traceable child TestRecord
                    (e.g. TR-1004-R1) preserving original test data while commissioning a clean
                    physical run. An <strong>Observation Repeat</strong> retains the current run and
                    marks sub-sample rows as retests.
                  </p>
                </div>
              </div>

              <div className="flex items-start gap-3 p-3 bg-[#F8FAFC] rounded-lg border border-[#EDF0F3]">
                <ShieldAlert className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold text-[#1A202C]">
                    Audit Trail & Non-Conformance Rationale:
                  </span>
                  <p className="mt-0.5">
                    All retests require selecting an authorized reason from the Reason Catalogue and
                    documenting a comprehensive technical justification for customer audit scrutiny.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Retest Initiation Modal */}
        {showModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#DC2626]">
                <Repeat className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">Initiate Test Retest</h3>
              </div>
              <p className="text-xs text-[#718096]">
                Commission a child test run with automatic revision suffix (-R1) linked to this
                original test.
              </p>

              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Retest Scope
                  </label>
                  <select
                    value={retestType}
                    onChange={(e) => setRetestType(e.target.value)}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  >
                    <option value="FULL_TEST_REPEAT">
                      Full Test Repeat (New Child Test Record)
                    </option>
                    <option value="OBSERVATION_REPEAT">Sub-Sample Replicate Repeat</option>
                    <option value="OTHER">Other Specialized Repeat Scope</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Retest Reason from Catalogue <span className="text-red-500">*</span>
                  </label>
                  <select
                    value={reasonId}
                    onChange={(e) => setReasonId(e.target.value)}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  >
                    <option value="">Select reason code...</option>
                    {retestReasons.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title} ({r.code})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Technical Justification <span className="text-red-500">*</span>
                  </label>
                  <textarea
                    rows={3}
                    value={justification}
                    onChange={(e) => setJustification(e.target.value)}
                    placeholder="Document suspected machine vibration, specimen defect, or anomalous baseline..."
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleInitiateRetest}
                  disabled={isSubmitting}
                  className="px-4 py-2 text-xs font-semibold bg-[#DC2626] text-white rounded-lg hover:bg-[#B91C1C]"
                >
                  {isSubmitting ? "Initiating..." : "Confirm & Spawn Retest"}
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
