"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  FileSpreadsheet,
  FlaskConical,
  PlayCircle,
  QrCode,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface TestExecutionSummary {
  id: string;
  test_record_id: string;
  status: string;
  technician_id: string;
}

interface TestItemContext {
  test_record_id: string;
  test_id_number: string;
  test_name: string;
  specimen_number: string;
  template_id?: string | null;
  template_version?: number | null;
  status: string;
  execution?: TestExecutionSummary | null;
}

interface JobCardContext {
  job_card_id: string;
  job_card_number: string;
  scheduled_date: string;
  status: string;
  section_name: string;
  technician_id?: string | null;
  technician_name?: string | null;
  items?: TestItemContext[];
  test_items?: TestItemContext[];
  required_verification_checks?: string[];
  required_sample_checks?: string[];
}

export default function JobCardExecutionContextPage() {
  const params = useParams();
  const id =
    typeof params?.id === "string" ? params.id : Array.isArray(params?.id) ? params.id[0] : "";
  const router = useRouter();
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getStateMeta } = useTestingMetadata();

  const [context, setContext] = useState<JobCardContext | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Verification modal state
  const [selectedTestRecordId, setSelectedTestRecordId] = useState<string | null>(null);
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const [remarks, setRemarks] = useState("");
  const [isStarting, setIsStarting] = useState(false);

  const testItems = context?.items ?? context?.test_items ?? [];
  const requiredChecks =
    context?.required_verification_checks ?? context?.required_sample_checks ?? [];

  const loadContext = async () => {
    try {
      setIsLoading(true);
      const res = (await api.get(
        `/api/v1/lab/job-cards/${id}/execution-context`
      )) as JobCardContext;
      setContext(res);

      // Initialize verification checks based on tenant configuration
      const checkList = res.required_verification_checks ?? res.required_sample_checks ?? [];
      const initialChecks: Record<string, boolean> = {};
      checkList.forEach((c) => {
        initialChecks[c] = true;
      });
      setChecks(initialChecks);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load job card context");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadContext();
  }, [id]);

  const handleStartTesting = async () => {
    if (!selectedTestRecordId || !context) return;
    try {
      setIsStarting(true);
      const checkItems = Object.entries(checks).map(([check_code, passed]) => ({
        check_code,
        passed,
      }));
      const overallPassed = checkItems.every((c) => c.passed);

      const payload = {
        job_card_id: context.job_card_id,
        test_record_id: selectedTestRecordId,
        verification: {
          overall_passed: overallPassed,
          checks: checkItems,
          remarks: remarks || undefined,
        },
      };

      const res = (await api.post("/api/v1/lab/executions/start", payload)) as {
        id: string;
      };
      toastSuccess("Testing execution initialized — opening dynamic datasheet");
      router.push(`/lab/testing/executions/${res.id}/datasheet`);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to start execution");
    } finally {
      setIsStarting(false);
    }
  };

  const cardMeta = getStateMeta(context?.status || "", "JOB_CARD");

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
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-white p-6 rounded-xl border border-slate-200 shadow-sm">
            <div className="space-y-1">
              <Link
                href="/lab/testing"
                className="inline-flex items-center gap-1 text-xs font-semibold text-slate-500 hover:text-slate-800 transition-colors"
              >
                <ArrowLeft className="w-3.5 h-3.5" /> Back to Testing Workbench
              </Link>
              <div className="flex items-center gap-2 pt-1">
                <span className="p-2 bg-blue-50 text-blue-700 rounded-lg">
                  <FileSpreadsheet className="w-6 h-6" />
                </span>
                <div>
                  <div className="flex items-center gap-2">
                    <h1 className="text-xl font-bold text-slate-900 font-mono">
                      {context?.job_card_number || "Loading..."}
                    </h1>
                    {context && (
                      <span
                        className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider"
                        style={{
                          backgroundColor: `${cardMeta.colorCode}15`,
                          color: cardMeta.colorCode,
                        }}
                      >
                        {cardMeta.displayName}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500">
                    Section: {context?.section_name} • Scheduled: {context?.scheduled_date}
                  </p>
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={loadContext}
              disabled={isLoading}
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors shadow-sm self-start sm:self-auto"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isLoading ? "animate-spin text-blue-600" : ""}`}
              />
              Reload Context
            </button>
          </div>

          {/* Test Items Table */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <FlaskConical className="w-4 h-4 text-blue-600" />
                Scheduled Test Records ({testItems.length})
              </h2>
            </div>
            <div className="divide-y divide-slate-100">
              {testItems.length === 0 ? (
                <div className="p-8 text-center text-xs text-slate-400">
                  {isLoading
                    ? "Loading scheduled test records..."
                    : "No scheduled test records assigned to this Job Card."}
                </div>
              ) : (
                testItems.map((item) => {
                  const trMeta = getStateMeta(item.status || "ASSIGNED", "TEST_RECORD");
                  const hasActiveExecution = Boolean(item.execution);

                  return (
                    <div
                      key={item.test_record_id}
                      className="p-6 flex flex-col md:flex-row md:items-center md:justify-between gap-4 hover:bg-slate-50/50 transition-colors"
                    >
                      <div className="space-y-2">
                        <div className="flex items-center gap-2.5">
                          <span className="font-mono text-sm font-bold text-blue-700 bg-blue-50 px-2 py-0.5 rounded border border-blue-200">
                            {item.test_id_number}
                          </span>
                          <span
                            className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider"
                            style={{
                              backgroundColor: `${trMeta.colorCode}15`,
                              color: trMeta.colorCode,
                            }}
                          >
                            {trMeta.displayName}
                          </span>
                        </div>
                        <div className="text-sm font-semibold text-slate-800">{item.test_name}</div>
                        <div className="text-xs text-slate-500 flex flex-wrap items-center gap-3">
                          <span className="flex items-center gap-1 font-mono">
                            <QrCode className="w-3.5 h-3.5 text-slate-400" />
                            Specimen: {item.specimen_number}
                          </span>
                          {item.template_version && (
                            <span className="text-slate-400">
                              Template v{item.template_version}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        {hasActiveExecution && item.execution ? (
                          <>
                            <Link
                              href={`/lab/testing/executions/${item.execution.id}`}
                              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors shadow-sm"
                            >
                              Console
                            </Link>
                            <Link
                              href={`/lab/testing/executions/${item.execution.id}/datasheet`}
                              className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-blue-600 rounded-lg hover:bg-blue-700 transition-colors shadow-sm"
                            >
                              <FlaskConical className="w-3.5 h-3.5" />
                              Open Datasheet
                            </Link>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setSelectedTestRecordId(item.test_record_id)}
                            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-emerald-600 rounded-lg hover:bg-emerald-700 transition-colors shadow-sm"
                          >
                            <PlayCircle className="w-3.5 h-3.5" />
                            Verify & Start Testing
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* Sample Verification Modal */}
          {selectedTestRecordId && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 backdrop-blur-sm p-4">
              <div className="bg-white rounded-xl shadow-xl border border-slate-200 max-w-lg w-full overflow-hidden">
                <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="w-5 h-5 text-emerald-600" />
                    <h3 className="text-sm font-bold text-slate-900">
                      Physical Sample Verification (ISO/IEC 17025)
                    </h3>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedTestRecordId(null)}
                    className="text-slate-400 hover:text-slate-600"
                  >
                    <XCircle className="w-5 h-5" />
                  </button>
                </div>
                <div className="p-6 space-y-4">
                  <p className="text-xs text-slate-600">
                    Mandatory sample condition and integrity checks before test execution commences.
                  </p>
                  <div className="space-y-2.5 bg-slate-50 p-4 rounded-lg border border-slate-200">
                    {requiredChecks.length === 0 ? (
                      <div className="text-xs text-slate-500 py-1 flex items-center gap-1.5">
                        <ShieldCheck className="w-4 h-4 text-emerald-500 shrink-0" />
                        <span>Standard sample integrity verified. Ready to proceed.</span>
                      </div>
                    ) : (
                      requiredChecks.map((code) => (
                        <label
                          key={code}
                          className="flex items-center justify-between text-xs font-medium text-slate-700 cursor-pointer"
                        >
                          <span className="uppercase">{code} Verification Check</span>
                          <input
                            type="checkbox"
                            checked={checks[code] ?? true}
                            onChange={(e) =>
                              setChecks((prev) => ({ ...prev, [code]: e.target.checked }))
                            }
                            className="w-4 h-4 text-emerald-600 rounded border-slate-300 focus:ring-emerald-500"
                          />
                        </label>
                      ))
                    )}
                  </div>

                  <div className="space-y-1">
                    <label className="text-xs font-semibold text-slate-700">
                      Sample Inspection Remarks (Optional)
                    </label>
                    <textarea
                      value={remarks}
                      onChange={(e) => setRemarks(e.target.value)}
                      placeholder="Enter visible condition, seal status, or remarks..."
                      rows={2}
                      className="w-full text-xs p-2.5 border border-slate-300 rounded-lg focus:ring-1 focus:ring-blue-500"
                    />
                  </div>
                </div>
                <div className="px-6 py-3.5 bg-slate-50 border-t border-slate-200 flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedTestRecordId(null)}
                    className="px-3.5 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={handleStartTesting}
                    disabled={isStarting}
                    className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-emerald-600 rounded-lg hover:bg-emerald-700 disabled:opacity-50"
                  >
                    <PlayCircle className="w-3.5 h-3.5" />
                    {isStarting ? "Initializing..." : "Confirm & Start Testing"}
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
