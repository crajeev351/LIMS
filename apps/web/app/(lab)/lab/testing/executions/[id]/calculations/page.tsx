"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AlertCircle, ArrowLeft, Code, Play, Sigma } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";

interface CalculatedParam {
  parameter_id: string;
  calculated_value: number | string;
  formatted_value: string;
  unit_symbol?: string | null;
  is_out_of_range: boolean;
}

interface CalculationResponse {
  datasheet_id: string;
  calculation_record_id: string;
  formula_id: string;
  formula_version_id: string;
  formula_version_number: number;
  status: string;
  inputs: Record<string, any>;
  outputs: Record<string, any>;
  results: CalculatedParam[];
  rounding_places: number;
  calculated_at: string;
  error_message?: string | null;
}

export default function TestCalculationsInspectorPage() {
  const { id } = useParams<{ id: string }>();
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [datasheetId, setDatasheetId] = useState<string | null>(null);
  const [calculationData, setCalculationData] = useState<CalculationResponse | null>(null);
  const [roundingOverride, setRoundingOverride] = useState<number>(4);
  const [isLoading, setIsLoading] = useState(true);
  const [isExecuting, setIsExecuting] = useState(false);

  const loadCalculationContext = async () => {
    try {
      setIsLoading(true);
      const ds = (await api.get(`/api/v1/lab/datasheets/by-execution/${id}`)) as any;
      if (!ds?.datasheet_id) return;
      setDatasheetId(ds.datasheet_id);

      // Perform a calculation fetch or execution
      try {
        const calcRes = (await api.post(`/api/v1/lab/datasheets/${ds.datasheet_id}/calculate`, {
          rounding_places: roundingOverride,
        })) as CalculationResponse;
        setCalculationData(calcRes);
      } catch (calcErr: any) {
        console.warn("Formula calculation status note:", calcErr);
      }
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load formula calculation");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadCalculationContext();
  }, [id]);

  const handleRecalculate = async () => {
    if (!datasheetId) return;
    try {
      setIsExecuting(true);
      const calcRes = (await api.post(`/api/v1/lab/datasheets/${datasheetId}/calculate`, {
        rounding_places: Number(roundingOverride),
      })) as CalculationResponse;
      setCalculationData(calcRes);
      toastSuccess("AST Calculation evaluated successfully");
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Calculation evaluation failed");
    } finally {
      setIsExecuting(false);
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
                  AST Formula Calculation Inspector
                </h1>
                <p className="text-xs text-[#718096] mt-0.5">
                  Execution ID: {id} | Arbitrary-Precision Decimal Arithmetic | ISO 17025 Traceable
                </p>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <div className="flex items-center gap-2">
                <label className="text-xs font-semibold text-[#4A5568]">Rounding Places:</label>
                <input
                  type="number"
                  min={0}
                  max={8}
                  value={roundingOverride}
                  onChange={(e) => setRoundingOverride(Number(e.target.value))}
                  className="w-16 text-xs border border-[#EDF0F3] rounded-lg p-1.5 bg-white text-center"
                />
              </div>

              <button
                type="button"
                onClick={handleRecalculate}
                disabled={isExecuting || isLoading || !datasheetId}
                className="px-3.5 py-1.5 text-xs font-semibold bg-[#059669] text-white rounded-lg hover:bg-[#047857] flex items-center gap-1.5 shadow-sm"
              >
                <Play className={`w-3.5 h-3.5 ${isExecuting ? "animate-spin" : ""}`} />
                {isLoading ? "Loading..." : "Evaluate Formula"}
              </button>
            </div>
          </div>

          {/* Status Banner */}
          {calculationData?.status === "NOT_CONFIGURED" ? (
            <div className="p-4 bg-blue-50 border border-blue-200 rounded-xl text-xs text-blue-800 flex items-center gap-3">
              <AlertCircle className="w-5 h-5 text-blue-600 shrink-0" />
              <div>
                <span className="font-bold">Formula Note: </span>
                <span>
                  {calculationData.error_message ||
                    "No mathematical formula is configured for this test method. Raw observations are recorded directly on the datasheet."}
                </span>
              </div>
            </div>
          ) : calculationData?.error_message ? (
            <div className="p-4 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-800 flex items-center gap-3">
              <AlertCircle className="w-5 h-5 text-amber-600 shrink-0" />
              <div>
                <span className="font-bold">Evaluation Note: </span>
                <span>{calculationData.error_message}</span>
              </div>
            </div>
          ) : null}

          {/* Results Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {/* Meta info */}
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <h2 className="text-xs font-bold text-[#718096] uppercase tracking-wider">
                Formula Ledger
              </h2>
              <div className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <span className="text-[#718096]">Calculation Status:</span>
                  <span
                    className={`font-bold px-2 py-0.5 rounded text-3xs ${
                      calculationData?.status === "SUCCESS"
                        ? "bg-emerald-100 text-emerald-800"
                        : calculationData?.status === "NOT_CONFIGURED"
                          ? "bg-slate-100 text-slate-700"
                          : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {calculationData?.status || "PENDING"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#718096]">Formula ID:</span>
                  <span className="font-mono text-[#1A202C]">
                    {calculationData?.formula_id || "—"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#718096]">Formula Version:</span>
                  <span className="font-semibold text-[#1A202C]">
                    v{calculationData?.formula_version_number ?? 1}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#718096]">Rounding Precision:</span>
                  <span className="text-[#1A202C]">
                    {calculationData?.rounding_places} decimals
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#718096]">Evaluated At:</span>
                  <span className="text-[#1A202C]">
                    {calculationData?.calculated_at
                      ? new Date(calculationData.calculated_at).toLocaleString()
                      : "—"}
                  </span>
                </div>
              </div>
            </div>

            {/* Calculated Parameters Output */}
            <div className="md:col-span-2 bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <h2 className="text-xs font-bold text-[#718096] uppercase tracking-wider">
                Evaluated Parameter Outputs
              </h2>

              {calculationData?.results && calculationData.results.length > 0 ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {calculationData.results.map((res) => (
                    <div
                      key={res.parameter_id}
                      className="p-3.5 rounded-xl border border-[#EDF0F3] bg-[#F8FAFC] space-y-1.5"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-[#1A202C]">{res.parameter_id}</span>
                        {res.is_out_of_range && (
                          <span className="text-3xs font-bold text-red-600 bg-red-100 px-1.5 py-0.5 rounded">
                            Out of Range
                          </span>
                        )}
                      </div>
                      <div className="flex items-baseline gap-1.5">
                        <span className="text-xl font-black text-[#059669]">
                          {res.formatted_value}
                        </span>
                        {res.unit_symbol && (
                          <span className="text-xs text-[#718096]">{res.unit_symbol}</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[#718096]">
                  No calculated parameters returned for this datasheet template.
                </p>
              )}
            </div>
          </div>

          {/* Raw AST Inputs & Outputs JSON Payload Viewers */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-2">
              <div className="flex items-center gap-2 text-xs font-bold text-[#4A5568]">
                <Code className="w-4 h-4 text-[#003EED]" />
                <span>AST Evaluation Inputs</span>
              </div>
              <pre className="p-3 bg-[#1E293B] text-emerald-400 font-mono text-3xs rounded-lg overflow-x-auto max-h-64">
                {JSON.stringify(calculationData?.inputs || {}, null, 2)}
              </pre>
            </div>

            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-2">
              <div className="flex items-center gap-2 text-xs font-bold text-[#4A5568]">
                <Sigma className="w-4 h-4 text-[#059669]" />
                <span>Computed Outputs</span>
              </div>
              <pre className="p-3 bg-[#1E293B] text-emerald-400 font-mono text-3xs rounded-lg overflow-x-auto max-h-64">
                {JSON.stringify(calculationData?.outputs || {}, null, 2)}
              </pre>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
