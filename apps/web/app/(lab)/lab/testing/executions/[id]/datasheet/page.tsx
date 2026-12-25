"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Lock,
  Plus,
  RefreshCw,
  Save,
  Send,
  Sigma,
  Trash2,
  Unlock,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabRoleCategory, labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface ParameterDefinition {
  id: string;
  code: string;
  name: string;
  type: string; // TEXT, INTEGER, DECIMAL, SELECT, BOOLEAN, DATETIME, CALCULATED, TABLE
  unit?: string | null;
  required?: boolean;
  min_value?: number | null;
  max_value?: number | null;
  options?: string[] | null;
  description?: string | null;
}

interface FieldValueState {
  parameter_id: string;
  field_type: string;
  text_value?: string | null;
  numeric_value?: number | string | null;
  boolean_value?: boolean | null;
  datetime_value?: string | null;
  json_value?: any;
  unit_symbol?: string | null;
  is_calculated?: boolean;
  is_out_of_range?: boolean;
}

interface ObservationRowState {
  row_index: number;
  specimen_identifier?: string | null;
  observation_data: Record<string, any>;
  is_retest?: boolean;
}

interface DatasheetRenderData {
  datasheet_id: string;
  test_record_id: string;
  execution_id: string;
  template_id: string;
  template_code: string;
  template_name: string;
  template_version: number;
  version: number;
  status: string;
  is_locked: boolean;
  parameters: ParameterDefinition[];
  field_values: FieldValueState[];
  observations: ObservationRowState[];
}

interface ValidationItem {
  code: string;
  message: string;
  parameter_id?: string | null;
  row_index?: number | null;
  severity: string;
}

interface ValidationOutcome {
  is_valid: boolean;
  status: string;
  blocking_errors: ValidationItem[];
  warnings: ValidationItem[];
  out_of_range_action: string;
  requires_supervisor_approval: boolean;
}

export default function DynamicDatasheetEditorPage() {
  const { id } = useParams<{ id: string }>();
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getStateMeta } = useTestingMetadata();

  const [datasheet, setDatasheet] = useState<DatasheetRenderData | null>(null);
  const [fieldValues, setFieldValues] = useState<Record<string, any>>({});
  const [observations, setObservations] = useState<ObservationRowState[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved" | "conflict">("idle");
  const [isCalculating, setIsCalculating] = useState(false);
  const [isValidating, setIsValidating] = useState(false);
  const [validationResult, setValidationResult] = useState<ValidationOutcome | null>(null);
  const [calcOutput, setCalcOutput] = useState<{
    status: string;
    value?: string | null;
    unit?: string | null;
    error?: string | null;
  } | null>(null);
  const [showObservations, setShowObservations] = useState(false);

  // Submit Modal State
  const [showSubmitModal, setShowSubmitModal] = useState(false);
  const [submissionRemarks, setSubmissionRemarks] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const debounceTimerRef = useRef<NodeJS.Timeout | null>(null);
  const lastSavedPayloadRef = useRef<string>("");

  const loadDatasheet = async () => {
    try {
      setIsLoading(true);
      // Fetch by execution id
      const res = (await api.get(
        `/api/v1/lab/datasheets/by-execution/${id}`
      )) as DatasheetRenderData;
      setDatasheet(res);

      // Map field values into dictionary
      const fvMap: Record<string, any> = {};
      let latestCalcValue: string | null = null;
      let latestCalcUnit: string | null = null;
      (res.field_values || []).forEach((fv) => {
        if (!fv.parameter_id || fv.parameter_id === "undefined") return;
        if (fv.numeric_value !== null && fv.numeric_value !== undefined) {
          fvMap[fv.parameter_id] = fv.numeric_value;
        } else if (fv.boolean_value !== null && fv.boolean_value !== undefined) {
          fvMap[fv.parameter_id] = fv.boolean_value;
        } else if (fv.datetime_value) {
          fvMap[fv.parameter_id] = fv.datetime_value;
        } else if (fv.text_value !== null && fv.text_value !== undefined) {
          fvMap[fv.parameter_id] = fv.text_value;
        } else if (fv.json_value !== null && fv.json_value !== undefined) {
          fvMap[fv.parameter_id] = fv.json_value;
        }
        if (fv.is_calculated && (fv.numeric_value !== null || fv.text_value)) {
          latestCalcValue = String(fv.numeric_value ?? fv.text_value);
          latestCalcUnit = fv.unit_symbol || (res as any).output_unit_symbol || null;
        }
      });
      setFieldValues(fvMap);
      if (latestCalcValue !== null) {
        setCalcOutput({ status: "SUCCESS", value: latestCalcValue, unit: latestCalcUnit });
      }
      const obsList = res.observations || [];
      setObservations(obsList);
      setShowObservations(obsList.length > 0);
      setSaveStatus("saved");
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load datasheet");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadDatasheet();
  }, [id]);

  // Draft Save Handler
  const triggerSave = async (
    currentFv: Record<string, any>,
    currentObs: ObservationRowState[],
    isExplicit: boolean = false
  ) => {
    if (!datasheet || datasheet.is_locked) return;

    // Convert fieldValues map to FieldValueInput[]
    const payloadFieldValues = Object.entries(currentFv)
      .filter(([paramId]) => paramId && paramId !== "undefined")
      .map(([paramId, val]) => {
        const param = datasheet.parameters.find((p) => {
          const anyP = p as any;
          return (anyP.id || anyP.parameter_id || anyP.code) === paramId || anyP.code === paramId;
        }) as any;
        const pType = String(param?.field_type || param?.type || "").toUpperCase();
        const isNum = ["DECIMAL", "NUMERIC", "NUMBER", "INTEGER"].includes(pType);
        const isBool = pType === "BOOLEAN" || pType === "CHECKBOX";
        const isCalc = pType === "CALCULATED";
        return {
          parameter_id: paramId,
          text_value: !isNum && !isBool && typeof val === "string" ? val : undefined,
          numeric_value:
            isNum && val !== "" && val !== null && !Number.isNaN(Number(val))
              ? Number(val)
              : undefined,
          boolean_value: isBool ? Boolean(val) : undefined,
          unit_symbol: param?.unit_symbol || param?.unit || undefined,
          is_calculated: isCalc,
        };
      });

    const payloadObservations = currentObs.map((obs, idx) => ({
      row_index: idx + 1,
      specimen_identifier: obs.specimen_identifier || `SP-${idx + 1}`,
      observation_data: obs.observation_data || {},
      is_retest: Boolean(obs.is_retest),
    }));

    const payloadString = JSON.stringify({ payloadFieldValues, payloadObservations });
    if (payloadString === lastSavedPayloadRef.current && !isExplicit) {
      return;
    }

    try {
      setSaveStatus("saving");
      const res = (await api.post(`/api/v1/lab/datasheets/${datasheet.datasheet_id}/draft`, {
        version: datasheet.version,
        field_values: payloadFieldValues,
        observations: payloadObservations,
        change_reason: isExplicit ? "Technician manual save" : "Autosave",
      })) as DatasheetRenderData;

      lastSavedPayloadRef.current = payloadString;
      setDatasheet((prev) => (prev ? { ...prev, version: res.version } : prev));
      setSaveStatus("saved");
      if (isExplicit) toastSuccess("Draft saved successfully");
    } catch (err: any) {
      if (err?.status === 409 || err?.message?.includes("conflict")) {
        setSaveStatus("conflict");
        toastError("Version conflict: another save occurred. Please refresh.");
      } else {
        setSaveStatus("idle");
        toastError(err instanceof Error ? err.message : "Draft autosave failed");
      }
    }
  };

  const handleFieldChange = (paramId: string, val: any) => {
    const nextFv = { ...fieldValues, [paramId]: val };
    setFieldValues(nextFv);
    setSaveStatus("idle");

    if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    debounceTimerRef.current = setTimeout(() => {
      triggerSave(nextFv, observations, false);
    }, 1500);
  };

  const handleAddObservationRow = () => {
    if (!datasheet || datasheet.is_locked) return;
    const nextIndex = observations.length + 1;
    const newRow: ObservationRowState = {
      row_index: nextIndex,
      specimen_identifier: `SP-${nextIndex}`,
      observation_data: {},
      is_retest: false,
    };
    const nextObs = [...observations, newRow];
    setObservations(nextObs);
    triggerSave(fieldValues, nextObs, true);
  };

  const handleObservationCellChange = (rowIndex: number, colKey: string, val: any) => {
    const nextObs = observations.map((r) => {
      if (r.row_index === rowIndex) {
        return {
          ...r,
          observation_data: {
            ...r.observation_data,
            [colKey]: val,
          },
        };
      }
      return r;
    });
    setObservations(nextObs);
    setSaveStatus("idle");

    if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    debounceTimerRef.current = setTimeout(() => {
      triggerSave(fieldValues, nextObs, false);
    }, 1500);
  };

  const handleDeleteObservationRow = (rowIndex: number) => {
    if (!datasheet || datasheet.is_locked) return;
    const nextObs = observations
      .filter((r) => r.row_index !== rowIndex)
      .map((r, i) => ({ ...r, row_index: i + 1 }));
    setObservations(nextObs);
    triggerSave(fieldValues, nextObs, true);
  };

  // Safe Calculation Handler
  const handleCalculate = async () => {
    if (!datasheet) return;
    try {
      setIsCalculating(true);
      // Ensure draft is saved first silently
      await triggerSave(fieldValues, observations, false);

      const calcRes = (await api.post(
        `/api/v1/lab/datasheets/${datasheet.datasheet_id}/calculate`,
        {}
      )) as any;

      if (calcRes.status === "ERROR") {
        setCalcOutput({
          status: "ERROR",
          error: calcRes.error_message || "Missing or invalid input values for calculation.",
        });
        toastError(calcRes.error_message || "Formula calculation could not complete");
        return;
      }

      if (calcRes.status === "NOT_CONFIGURED") {
        setCalcOutput({ status: "NOT_CONFIGURED", error: calcRes.error_message });
        toastSuccess("No formula linked; observations saved.");
        return;
      }

      toastSuccess("Formula result calculated successfully");

      // Update field values with calculated outputs
      const updatedFv = { ...fieldValues };
      let firstVal: string | null = null;
      let firstUnit: string | null = dsMeta?.output_unit_symbol || null;
      if (calcRes.results && calcRes.results.length > 0) {
        calcRes.results.forEach((r: any) => {
          updatedFv[r.parameter_id] = r.formatted_value ?? r.calculated_value;
          if (firstVal === null) {
            firstVal = String(r.formatted_value ?? r.calculated_value);
            firstUnit = r.unit_symbol || firstUnit;
          }
        });
      } else if (calcRes.outputs && Object.keys(calcRes.outputs).length > 0) {
        const firstKey = Object.keys(calcRes.outputs)[0];
        if (firstKey) {
          firstVal = String(calcRes.outputs[firstKey]);
          updatedFv[firstKey] = firstVal;
        }
      }
      setFieldValues(updatedFv);
      setCalcOutput({ status: "SUCCESS", value: firstVal, unit: firstUnit });
      await loadDatasheet();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Calculation failed");
    } finally {
      setIsCalculating(false);
    }
  };

  // Pre-Submission Validation Handler
  const handleValidate = async () => {
    if (!datasheet) return;
    try {
      setIsValidating(true);
      await triggerSave(fieldValues, observations, false);

      const valRes = (await api.post(
        `/api/v1/lab/datasheets/${datasheet.datasheet_id}/validate`,
        {}
      )) as ValidationOutcome;

      setValidationResult(valRes);
      if (valRes.is_valid) {
        toastSuccess("Datasheet passed all quality validations!");
      } else {
        toastError(
          `Validation found ${valRes.blocking_errors.length} blocking error(s). Review drawer.`
        );
      }
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Validation failed");
    } finally {
      setIsValidating(false);
    }
  };

  // Submit Handler (automatically runs AST formula calculation & validation before locking for Technical Manager)
  const handleSubmit = async () => {
    if (!datasheet) return;
    try {
      setIsSubmitting(true);
      await triggerSave(fieldValues, observations, false);
      await api.post(`/api/v1/lab/datasheets/${datasheet.datasheet_id}/submit`, {
        remarks: submissionRemarks || undefined,
        auto_validate: true,
      });
      toastSuccess(
        "Datasheet submitted to Technical Manager",
        "Locked and queued for technical review."
      );
      setShowSubmitModal(false);
      loadDatasheet();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Submission failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  const statusMeta = getStateMeta(datasheet?.status || "DRAFT", "DATASHEET");
  const dsMeta = datasheet as any;
  const roleCategory = getLabRoleCategory(user?.role, user?.roleName);
  const backHref =
    roleCategory === "MANAGER"
      ? "/lab/testing/review-queue"
      : id
        ? `/lab/testing/executions/${id}`
        : "/lab/testing";
  const isManagerViewOnly = roleCategory === "MANAGER";
  const isReadOnly = Boolean(datasheet?.is_locked) || isManagerViewOnly;

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Technician"}
        userEmail={user?.email || ""}
        userRole={user?.role || "Staff"}
        onLogout={logout}
      >
        <div className="space-y-6">
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 bg-surface rounded-xl border border-line p-5">
            <div className="flex items-start gap-3">
              <Link
                href={backHref}
                className="mt-0.5 inline-flex items-center justify-center w-8 h-8 rounded-lg border border-line-strong bg-surface text-ink-muted hover:text-ink hover:bg-surface-muted/60 transition-colors shrink-0"
                title={
                  roleCategory === "MANAGER"
                    ? "Back to Datasheet Review Portal"
                    : "Back to Test Execution"
                }
              >
                <ArrowLeft className="w-4 h-4" />
              </Link>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="text-[22px] font-bold text-ink tracking-[-0.02em]">
                    {dsMeta?.test_name || datasheet?.template_name || "Dynamic Formula Datasheet"}
                  </h1>
                  {dsMeta?.test_id_number && (
                    <span className="font-mono text-xs font-medium px-2 py-0.5 rounded-md bg-status-info-tint text-primary">
                      {dsMeta.test_id_number}
                    </span>
                  )}
                  <span
                    className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-[11px] font-medium border"
                    style={{
                      backgroundColor: `${statusMeta.colorCode}15`,
                      color: statusMeta.colorCode,
                      borderColor: `${statusMeta.colorCode}35`,
                    }}
                  >
                    {statusMeta.displayName}
                  </span>
                  {datasheet?.is_locked ? (
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-status-warning-ink bg-status-warning-tint px-2 py-0.5 rounded-md border border-signal-yellow/40">
                      <Lock className="w-3 h-3" /> Locked v{datasheet?.version}
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-status-success-ink bg-status-success-tint px-2 py-0.5 rounded-md border border-status-success/25">
                      <Unlock className="w-3 h-3" /> Draft v{datasheet?.version}
                    </span>
                  )}
                </div>
                <p className="text-[13px] text-ink-muted mt-1">
                  {dsMeta?.sample_reference ? `Sample: ${dsMeta.sample_reference} • ` : ""}
                  {dsMeta?.customer_name ? `Client: ${dsMeta.customer_name} • ` : ""}
                  Template: <span className="font-mono text-xs">{datasheet?.template_code}</span> (v
                  {datasheet?.template_version})
                </p>
              </div>
            </div>

            {/* Action Buttons */}
            <div className="flex items-center gap-2 flex-wrap">
              {/* Autosave status indicator */}
              <div className="text-xs px-2.5 py-1 text-ink-subtle flex items-center gap-1.5">
                {isLoading && (
                  <>
                    <RefreshCw className="w-3 h-3 animate-spin text-ink-subtle" />
                    <span>Loading...</span>
                  </>
                )}
                {saveStatus === "saving" && (
                  <>
                    <RefreshCw className="w-3 h-3 animate-spin text-primary" />
                    <span>Autosaving draft...</span>
                  </>
                )}
                {saveStatus === "saved" && (
                  <>
                    <CheckCircle2 className="w-3 h-3 text-status-success" />
                    <span>Saved</span>
                  </>
                )}
                {saveStatus === "conflict" && (
                  <>
                    <AlertTriangle className="w-3 h-3 text-status-error" />
                    <span className="text-status-error font-semibold">Conflict: Reload</span>
                  </>
                )}
              </div>

              {!isReadOnly && (
                <>
                  <button
                    type="button"
                    onClick={() => triggerSave(fieldValues, observations, true)}
                    className="px-3 py-1.5 text-xs font-medium border border-line rounded-lg text-ink-muted hover:bg-canvas flex items-center gap-1.5"
                  >
                    <Save className="w-3.5 h-3.5" />
                    Save Draft
                  </button>

                  <button
                    type="button"
                    onClick={handleCalculate}
                    disabled={isCalculating}
                    className="px-3 py-1.5 text-xs font-semibold bg-primary/10 text-primary border border-primary/30 rounded-lg hover:bg-primary/20 flex items-center gap-1.5"
                  >
                    <Sigma className={`w-3.5 h-3.5 ${isCalculating ? "animate-spin" : ""}`} />
                    Generate Formula Result
                  </button>

                  <button
                    type="button"
                    onClick={handleValidate}
                    disabled={isValidating}
                    className="px-3 py-1.5 text-xs font-semibold bg-primary/10 text-primary border border-primary/30 rounded-lg hover:bg-primary/20 flex items-center gap-1.5"
                  >
                    <CheckCircle2 className={`w-3.5 h-3.5 ${isValidating ? "animate-spin" : ""}`} />
                    Validate
                  </button>

                  <button
                    type="button"
                    onClick={() => setShowSubmitModal(true)}
                    className="px-3.5 py-1.5 text-xs font-semibold bg-primary text-white rounded-lg hover:bg-primary-800 flex items-center gap-1.5"
                  >
                    <Send className="w-3.5 h-3.5" />
                    Send to Technical Manager
                  </button>
                </>
              )}
            </div>
          </div>

          {/* Submitted Confirmation Banner */}
          {datasheet?.status === "SUBMITTED" && (
            <div className="p-4 rounded-xl bg-status-success-tint border border-status-success/25 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-status-success-ink">
              <div className="space-y-0.5">
                <div className="font-bold flex items-center gap-1.5">
                  <CheckCircle2 className="w-4 h-4 text-status-success" />
                  Datasheet Submitted &amp; Queued for Technical Manager Review
                </div>
                <p className="text-status-success-ink">
                  Values are locked as an immutable ISO/IEC 17025 snapshot. Technical Manager can
                  now review, approve, or return this datasheet.
                </p>
              </div>
              <Link
                href={backHref}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 font-semibold bg-status-success text-white rounded-lg hover:bg-status-success-ink shrink-0"
              >
                {roleCategory === "MANAGER" ? "Go to Review Queue" : "Back to Workbench"}
              </Link>
            </div>
          )}

          {/* Returned for Correction Banner */}
          {dsMeta?.return_remarks && (
            <div className="p-4 rounded-xl bg-status-warning-tint border border-signal-yellow/50 text-xs text-status-warning-ink space-y-1">
              <div className="font-bold flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4 text-status-warning-ink" />
                Returned by Technical Manager for Correction
              </div>
              <p className="leading-relaxed">{dsMeta.return_remarks}</p>
              <p className="text-2xs text-status-warning-ink">
                Re-enter the parameter readings below, click Generate Formula Result, and send back
                to manager.
              </p>
            </div>
          )}

          {/* Linked Formula Banner */}
          {dsMeta?.formula_expression && (
            <div className="p-4 rounded-xl bg-surface-muted/70 border border-line-strong flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="space-y-1">
                <div className="text-xs font-bold text-ink flex items-center gap-1.5">
                  <Sigma className="w-4 h-4 text-ink" />
                  Formula Linked: {dsMeta.formula_name || dsMeta.formula_code} (v
                  {dsMeta.formula_version || 1})
                </div>
                <div className="font-mono text-xs text-ink bg-white/90 px-2.5 py-1 rounded border border-line-strong inline-block">
                  {dsMeta.formula_expression}
                </div>
              </div>
              <div className="text-2xs text-ink">
                Parameter inputs below dynamically reflect this linked formula.
              </div>
            </div>
          )}

          {/* Validation Banner Drawer (if validated) */}
          {validationResult && (
            <div
              className={`p-4 rounded-xl border text-xs space-y-2 ${
                validationResult.is_valid
                  ? "bg-status-success-tint border-status-success/25 text-status-success-ink"
                  : "bg-status-error-tint border-status-error/25 text-status-error-ink"
              }`}
            >
              <div className="flex items-center justify-between font-bold">
                <div className="flex items-center gap-2">
                  {validationResult.is_valid ? (
                    <CheckCircle2 className="w-4 h-4 text-status-success" />
                  ) : (
                    <AlertCircle className="w-4 h-4 text-status-error" />
                  )}
                  <span>
                    Validation Status: {validationResult.is_valid ? "PASSED" : "FAILED"} (Action:{" "}
                    {validationResult.out_of_range_action})
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setValidationResult(null)}
                  className="text-xs hover:underline"
                >
                  Dismiss
                </button>
              </div>

              {validationResult.blocking_errors.length > 0 && (
                <div className="space-y-1">
                  <span className="font-semibold text-status-error-ink">Blocking Errors:</span>
                  <ul className="list-disc pl-5 space-y-0.5">
                    {validationResult.blocking_errors.map((e, idx) => (
                      <li key={idx}>
                        [{e.code}] {e.message} {e.parameter_id ? `(Field: ${e.parameter_id})` : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {validationResult.warnings.length > 0 && (
                <div className="space-y-1">
                  <span className="font-semibold text-status-warning-ink">Warnings:</span>
                  <ul className="list-disc pl-5 space-y-0.5">
                    {validationResult.warnings.map((w, idx) => (
                      <li key={idx}>
                        [{w.code}] {w.message}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {/* Section 1: Template & Dynamic Formula Scalar Parameters */}
          <div className="bg-white border border-line rounded-xl p-5  space-y-4">
            <h2 className="text-xs font-bold text-ink-subtle uppercase tracking-wider">
              Test Parameters & Dynamic Formula Inputs
            </h2>

            {datasheet?.parameters && datasheet.parameters.length > 0 ? (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {datasheet.parameters.map((rawParam) => {
                  const p = rawParam as any;
                  const paramId = p.id || p.parameter_id || p.code;
                  const paramLabel = p.label || p.name || paramId;
                  const paramType = String(p.field_type || p.type || "TEXT").toUpperCase();
                  const paramUnit = p.unit_symbol || p.unit || "";
                  const isReq = p.is_required ?? p.required;
                  const val = fieldValues[paramId] ?? fieldValues[p.code] ?? "";
                  const isLocked = isReadOnly;
                  const isCalculated = paramType === "CALCULATED";

                  return (
                    <div
                      key={paramId}
                      className={`p-3 rounded-lg border text-xs space-y-1.5 ${
                        isCalculated
                          ? "bg-status-info-tint/20 border-primary/30"
                          : "bg-white border-line"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <label className="font-semibold text-ink">
                          {paramLabel}{" "}
                          {paramUnit && <span className="text-ink-subtle">({paramUnit})</span>}
                          {isReq && !isCalculated && (
                            <span className="text-status-error ml-0.5">*</span>
                          )}
                        </label>
                        {isCalculated && (
                          <span className="text-3xs font-bold text-primary bg-status-info-tint px-1.5 py-0.5 rounded">
                            Formula Result
                          </span>
                        )}
                      </div>

                      {p.description && <p className="text-3xs text-ink-subtle">{p.description}</p>}

                      {/* Render input by type */}
                      {paramType === "BOOLEAN" || paramType === "CHECKBOX" ? (
                        <label className="flex items-center gap-2 cursor-pointer mt-2">
                          <input
                            type="checkbox"
                            checked={Boolean(val)}
                            disabled={isLocked || isCalculated}
                            onChange={(e) => handleFieldChange(paramId, e.target.checked)}
                            className="rounded border-line text-primary focus:ring-primary"
                          />
                          <span className="text-xs text-ink-muted">
                            {Boolean(val) ? "Verified / Pass" : "Unverified / Fail"}
                          </span>
                        </label>
                      ) : paramType === "SELECT" && p.options ? (
                        <select
                          value={val}
                          disabled={isLocked || isCalculated}
                          onChange={(e) => handleFieldChange(paramId, e.target.value)}
                          className="w-full text-xs border border-line rounded-lg p-2 bg-white text-ink"
                        >
                          <option value="">Select option...</option>
                          {p.options.map((opt: string) => (
                            <option key={opt} value={opt}>
                              {opt}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          type={
                            paramType === "DECIMAL" ||
                            paramType === "NUMERIC" ||
                            paramType === "NUMBER" ||
                            paramType === "INTEGER"
                              ? "number"
                              : "text"
                          }
                          step={
                            paramType === "DECIMAL" ||
                            paramType === "NUMERIC" ||
                            paramType === "NUMBER"
                              ? "any"
                              : "1"
                          }
                          value={val}
                          readOnly={isLocked || isCalculated}
                          onChange={(e) => handleFieldChange(paramId, e.target.value)}
                          placeholder={
                            isCalculated
                              ? "Click 'Generate Formula Result' to compute"
                              : `Enter ${String(paramLabel).toLowerCase()}...`
                          }
                          className={`w-full text-xs border rounded-lg p-2 ${
                            isCalculated
                              ? "bg-status-info-tint font-bold text-primary border-primary/30"
                              : "border-line bg-white text-ink"
                          } focus:ring-1 focus:ring-primary`}
                        />
                      )}
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="text-xs text-ink-subtle">
                No formula or template parameters defined for this test yet. Link a formula in Test
                Catalogue &amp; Formulas.
              </p>
            )}

            {/* Calculated Formula Result Highlight */}
            {(calcOutput || dsMeta?.formula_expression) && (
              <div
                className={`mt-4 p-4 rounded-xl border flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
                  calcOutput?.status === "ERROR"
                    ? "bg-status-error-tint border-status-error/25 text-status-error-ink"
                    : calcOutput?.value
                      ? "bg-status-success-tint border-status-success/25 text-status-success-ink"
                      : "bg-canvas border-line text-ink-muted"
                }`}
              >
                <div className="space-y-0.5">
                  <div className="text-xs font-bold uppercase tracking-wider flex items-center gap-1.5">
                    <Sigma className="w-4 h-4" />
                    Computed Formula Result
                  </div>
                  <div className="text-xs opacity-80">
                    {calcOutput?.status === "ERROR"
                      ? calcOutput.error
                      : calcOutput?.value
                        ? "Calculated via deterministic AST decimal evaluation."
                        : "Enter the parameter values above and click 'Generate Formula Result' (or 'Send to Technical Manager' to auto-compute)."}
                  </div>
                </div>
                {calcOutput?.value && (
                  <div className="text-2xl font-extrabold font-mono text-status-success-ink bg-white px-4 py-2 rounded-lg border border-status-success/25  shrink-0">
                    {calcOutput.value}
                    {calcOutput.unit ? (
                      <span className="text-xs font-semibold text-status-success ml-1.5">
                        {calcOutput.unit}
                      </span>
                    ) : null}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Section 2: Replicate Bench Observations */}
          <div className="bg-white border border-line rounded-xl  overflow-hidden">
            <div className="px-6 py-4 bg-surface-subtle border-b border-line flex items-center justify-between">
              <button
                type="button"
                onClick={() => setShowObservations((prev) => !prev)}
                className="flex items-center gap-2.5 text-left group focus:outline-none"
              >
                <div className="w-7 h-7 rounded-lg bg-primary/10 text-primary flex items-center justify-center font-bold text-xs group-hover:bg-primary/20 transition-colors">
                  {showObservations ? (
                    <ChevronDown className="w-4 h-4" />
                  ) : (
                    <ChevronRight className="w-4 h-4" />
                  )}
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-sm font-bold text-ink tracking-tight">
                      Replicate Bench Observations
                    </h2>
                    <span className="px-2 py-0.5 rounded-full text-2xs font-semibold bg-surface-muted text-ink-muted">
                      {observations.length} {observations.length === 1 ? "specimen" : "specimens"}
                    </span>
                  </div>
                  <p className="text-xs text-ink-muted mt-0.5">
                    Optional multi-specimen repeat notes and sub-readings for quality control or
                    retest verification.
                  </p>
                </div>
              </button>

              {!isReadOnly && (
                <button
                  type="button"
                  onClick={() => {
                    setShowObservations(true);
                    handleAddObservationRow();
                  }}
                  className="px-3.5 py-2 text-xs font-semibold bg-primary text-white rounded-lg hover:bg-primary-700  flex items-center gap-1.5 transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add Specimen Reading
                </button>
              )}
            </div>

            {showObservations && (
              <div className="p-6 space-y-4">
                {observations.length > 0 ? (
                  <div className="overflow-x-auto border border-line rounded-xl ">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-canvas/80 border-b border-line text-ink-muted font-semibold">
                          <th className="py-3 px-4 w-16 text-center">#</th>
                          <th className="py-3 px-4 w-48">Specimen Code</th>
                          <th className="py-3 px-4">Observation Data / Key-Value Readings</th>
                          <th className="py-3 px-4 w-32">Status / Type</th>
                          {!isReadOnly && <th className="py-3 px-4 w-20 text-center">Action</th>}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line bg-white">
                        {observations.map((row) => (
                          <tr key={row.row_index} className="hover:bg-canvas/60 transition-colors">
                            <td className="py-3.5 px-4 font-mono text-center font-semibold text-ink-muted">
                              {row.row_index}
                            </td>
                            <td className="py-3.5 px-4">
                              <input
                                type="text"
                                value={row.specimen_identifier || ""}
                                readOnly={isReadOnly}
                                placeholder="e.g. SP-1"
                                onChange={(e) => {
                                  const nextObs = observations.map((r) =>
                                    r.row_index === row.row_index
                                      ? { ...r, specimen_identifier: e.target.value }
                                      : r
                                  );
                                  setObservations(nextObs);
                                }}
                                className="w-full text-xs border border-line rounded-lg px-3 py-2 bg-white font-mono focus:border-primary focus:ring-1 focus:ring-primary outline-none transition-colors "
                              />
                            </td>
                            <td className="py-3.5 px-4">
                              <div className="space-y-1">
                                <input
                                  type="text"
                                  value={
                                    typeof row.observation_data === "object"
                                      ? JSON.stringify(row.observation_data)
                                      : String(row.observation_data || "")
                                  }
                                  readOnly={isReadOnly}
                                  onChange={(e) => {
                                    try {
                                      const parsed = JSON.parse(e.target.value);
                                      handleObservationCellChange(row.row_index, "raw", parsed);
                                    } catch {
                                      handleObservationCellChange(
                                        row.row_index,
                                        "reading",
                                        e.target.value
                                      );
                                    }
                                  }}
                                  placeholder='e.g. {"reading": 45.2, "unit": "MPa"}'
                                  className="w-full text-xs font-mono border border-line rounded-lg px-3 py-2 bg-white focus:border-primary focus:ring-1 focus:ring-primary outline-none transition-colors  text-ink"
                                />
                                <div className="text-3xs text-ink-subtle pl-0.5">
                                  Enter raw JSON object or comma-separated bench reading values.
                                </div>
                              </div>
                            </td>
                            <td className="py-3.5 px-4">
                              <button
                                type="button"
                                disabled={isReadOnly}
                                onClick={() => {
                                  if (isReadOnly) return;
                                  const nextObs = observations.map((r) =>
                                    r.row_index === row.row_index
                                      ? { ...r, is_retest: !r.is_retest }
                                      : r
                                  );
                                  setObservations(nextObs);
                                  triggerSave(fieldValues, nextObs, true);
                                }}
                                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                                  row.is_retest
                                    ? "bg-status-warning-tint text-status-warning-ink border border-signal-yellow/40 hover:bg-status-warning-tint"
                                    : "bg-surface-muted text-ink-muted border border-line hover:bg-surface-muted"
                                }`}
                                title="Click to toggle Retest / Original status"
                              >
                                <span
                                  className={`w-1.5 h-1.5 rounded-full ${
                                    row.is_retest ? "bg-signal-yellow" : "bg-ink-subtle"
                                  }`}
                                />
                                {row.is_retest ? "Retest" : "Original"}
                              </button>
                            </td>
                            {!isReadOnly && (
                              <td className="py-3.5 px-4 text-center">
                                <button
                                  type="button"
                                  onClick={() => handleDeleteObservationRow(row.row_index)}
                                  className="p-1.5 text-ink-subtle hover:text-status-error hover:bg-status-error-tint rounded-lg transition-colors"
                                  title="Delete Specimen Row"
                                >
                                  <Trash2 className="w-4 h-4" />
                                </button>
                              </td>
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="p-8 text-center border-2 border-dashed border-line rounded-xl bg-canvas">
                    <p className="text-xs font-medium text-ink-muted">
                      No replicate observation specimens added yet.
                    </p>
                    <p className="text-3xs text-ink-subtle mt-1">
                      Click &ldquo;Add Specimen Reading&rdquo; above to record multiple replicate
                      sub-readings.
                    </p>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Submit Confirmation Modal */}
        {showSubmitModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-primary">
                <Send className="w-6 h-6" />
                <h3 className="text-base font-bold text-ink">Submit Completed Datasheet</h3>
              </div>
              <p className="text-xs text-ink-subtle">
                Submitting creates an immutable revision snapshot (ISO/IEC 17025 compliance) and
                transfers the datasheet to the Section Head Review Queue. Modifications will be
                locked.
              </p>
              <div>
                <label className="block text-xs font-semibold text-ink-muted mb-1">
                  Submission Remarks (Optional)
                </label>
                <textarea
                  rows={3}
                  value={submissionRemarks}
                  onChange={(e) => setSubmissionRemarks(e.target.value)}
                  placeholder="Note environmental deviations, test notes, or technician remarks..."
                  className="w-full text-xs border border-line rounded-lg p-2.5 bg-white text-ink focus:ring-1 focus:ring-primary"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowSubmitModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-ink-subtle hover:bg-canvas rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleSubmit}
                  disabled={isSubmitting}
                  className="px-4 py-2 text-xs font-semibold bg-primary text-white rounded-lg hover:bg-primary-800"
                >
                  {isSubmitting ? "Submitting..." : "Lock & Submit"}
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
