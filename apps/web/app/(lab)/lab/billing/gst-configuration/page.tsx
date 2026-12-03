"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Lock, Plus, Power, ShieldCheck, Unlock } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { formatDate, useBillingMetadata, usePermissions } from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { BillingStatusPill } from "@/components/billing/BillingStatusPill";
import { StepUpConfirmModal } from "@/components/billing/StepUpConfirmModal";

interface TaxConfigRow {
  id: string;
  code: string;
  name: string;
  tax_regime: string;
  is_active: boolean;
  version: number;
  validated_by_professional_name?: string | null;
}

interface HsnRow {
  id: string;
  code: string;
  code_type: string;
  description: string;
  is_active: boolean;
}

interface PeriodRow {
  id: string;
  period_code: string;
  financial_year_label: string;
  period_start: string;
  period_end: string;
  status: string;
}

export default function GstConfigurationPage() {
  const { settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [gstinInput, setGstinInput] = useState("");
  const [gstinResult, setGstinResult] = useState<{
    is_valid: boolean;
    state_name?: string;
    errors: string[];
  } | null>(null);
  const [hsnCode, setHsnCode] = useState("");
  const [hsnDesc, setHsnDesc] = useState("");
  const [hsnType, setHsnType] = useState("SAC");

  const [taxConfirmTarget, setTaxConfirmTarget] = useState<{
    cfg: TaxConfigRow;
    activate: boolean;
  } | null>(null);
  const [periodConfirmTarget, setPeriodConfirmTarget] = useState<{
    period: PeriodRow;
    action: "CLOSE" | "REOPEN";
  } | null>(null);

  const taxQ = useQuery<TaxConfigRow[]>({
    queryKey: ["billing-tax-configs"],
    queryFn: () => api.get<TaxConfigRow[]>("/api/v1/lab/billing/tax/configurations"),
  });

  const hsnQ = useQuery<HsnRow[]>({
    queryKey: ["billing-hsn-sac"],
    queryFn: () => api.get<HsnRow[]>("/api/v1/lab/billing/tax/hsn-sac"),
  });

  const periodsQ = useQuery<PeriodRow[]>({
    queryKey: ["billing-financial-periods"],
    queryFn: () => api.get<PeriodRow[]>("/api/v1/lab/billing/periods"),
  });

  const validateGstinMut = useMutation({
    mutationFn: () =>
      api.post<{ is_valid: boolean; state_name?: string; errors: string[] }>(
        "/api/v1/lab/billing/tax/validate-gstin",
        { gstin: gstinInput.trim() }
      ),
    onSuccess: (res) => setGstinResult(res),
    onError: (err) => toastError(err instanceof Error ? err.message : "Validation failed"),
  });

  const addHsnMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/tax/hsn-sac", {
        code: hsnCode.trim(),
        code_type: hsnType,
        description: hsnDesc.trim(),
        default_tax_configuration_id: taxQ.data?.[0]?.id,
        is_active: true,
      }),
    onSuccess: () => {
      toastSuccess("HSN/SAC entry added.");
      setHsnCode("");
      setHsnDesc("");
      void qc.invalidateQueries({ queryKey: ["billing-hsn-sac"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to save HSN/SAC"),
  });

  const toggleHsnMut = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      api.patch(`/api/v1/lab/billing/tax/hsn-sac/${id}`, { is_active }),
    onSuccess: () => {
      toastSuccess("HSN/SAC status updated.");
      void qc.invalidateQueries({ queryKey: ["billing-hsn-sac"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to update HSN/SAC"),
  });

  const toggleTaxMut = useMutation({
    mutationFn: ({ id, activate, reason }: { id: string; activate: boolean; reason: string }) =>
      activate
        ? api.post(`/api/v1/lab/billing/tax/configurations/${id}/activate`, {
            validated_by_professional_name: reason,
            activate_rules: true,
            change_reason: reason,
          })
        : api.post(`/api/v1/lab/billing/tax/configurations/${id}/deactivate`, {}),
    onSuccess: () => {
      toastSuccess("Tax configuration state updated.");
      void qc.invalidateQueries({ queryKey: ["billing-tax-configs"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Tax toggle failed"),
  });

  const genPeriodsMut = useMutation({
    mutationFn: () => api.post("/api/v1/lab/billing/periods/generate-fy", {}),
    onSuccess: () => {
      toastSuccess("Financial year monthly periods generated.");
      void qc.invalidateQueries({ queryKey: ["billing-financial-periods"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Generation failed"),
  });

  const periodActionMut = useMutation({
    mutationFn: ({
      id,
      action,
      reason,
    }: {
      id: string;
      action: "CLOSE" | "REOPEN";
      reason: string;
    }) =>
      api.post(
        `/api/v1/lab/billing/periods/${id}/${
          action === "CLOSE" ? "request-close" : "request-reopen"
        }`,
        {
          reason,
        }
      ),
    onSuccess: () => {
      toastSuccess("Financial period action executed.");
      void qc.invalidateQueries({ queryKey: ["billing-financial-periods"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Period action failed"),
  });

  return (
    <BillingShell
      title="GST Configuration & Financial Governance"
      subtitle="Tax rate regimes (inactive until professional validation), HSN/SAC master, GSTIN Mod-36 validator, and period locks."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
    >
      {/* Tax Configurations */}
      <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-sm font-bold text-slate-900">Tax Rate Configurations</h2>
        <div className="space-y-2">
          {(taxQ.data || []).map((cfg) => (
            <div
              key={cfg.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs"
            >
              <div>
                <span className="font-bold text-slate-900">
                  {cfg.code} — {cfg.name} (v{cfg.version})
                </span>
                <span className="ml-2 text-slate-500">Regime: {cfg.tax_regime}</span>
                {cfg.validated_by_professional_name && (
                  <span className="ml-2 text-emerald-700">
                    Validated: {cfg.validated_by_professional_name}
                  </span>
                )}
              </div>
              {hasPermission("Billing:configure:all") && (
                <button
                  type="button"
                  onClick={() => setTaxConfirmTarget({ cfg, activate: !cfg.is_active })}
                  className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-[11px] font-semibold ${
                    cfg.is_active ? "bg-rose-600 text-white" : "bg-emerald-600 text-white"
                  }`}
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  <span>{cfg.is_active ? "Deactivate" : "Validate & Activate"}</span>
                </button>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* HSN/SAC & GSTIN Checker */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900">HSN / SAC Master</h2>
          {hasPermission("Billing:configure:all") && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                addHsnMut.mutate();
              }}
              className="grid grid-cols-1 gap-2 sm:grid-cols-4"
            >
              <select
                value={hsnType}
                onChange={(e) => setHsnType(e.target.value)}
                className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs"
              >
                <option value="SAC">SAC</option>
                <option value="HSN">HSN</option>
              </select>
              <input
                type="text"
                value={hsnCode}
                onChange={(e) => setHsnCode(e.target.value)}
                required
                placeholder="Code"
                className="rounded-xl border border-slate-300 px-2.5 py-2 text-xs font-mono"
              />
              <input
                type="text"
                value={hsnDesc}
                onChange={(e) => setHsnDesc(e.target.value)}
                required
                placeholder="Description"
                className="rounded-xl border border-slate-300 px-2.5 py-2 text-xs"
              />
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Add</span>
              </button>
            </form>
          )}
          <div className="max-h-52 space-y-1.5 overflow-y-auto">
            {(hsnQ.data || []).map((h) => (
              <div
                key={h.id}
                className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
              >
                <span>
                  <strong className="font-mono">{h.code}</strong> ({h.code_type}) — {h.description}
                </span>
                <div className="flex items-center gap-2">
                  <span className="text-[11px] font-semibold">
                    {h.is_active ? "Active" : "Inactive"}
                  </span>
                  {hasPermission("Billing:configure:all") && (
                    <button
                      type="button"
                      onClick={() => toggleHsnMut.mutate({ id: h.id, is_active: !h.is_active })}
                      className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-0.5 text-[10px] font-semibold text-slate-700"
                    >
                      <Power className="h-3 w-3" />
                      <span>{h.is_active ? "Disable" : "Enable"}</span>
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900">GSTIN Checksum Validator</h2>
          <div className="flex gap-2">
            <input
              type="text"
              value={gstinInput}
              onChange={(e) => setGstinInput(e.target.value)}
              placeholder="Enter 15-character GSTIN to validate Mod-36 checksum"
              className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs font-mono uppercase"
            />
            <button
              type="button"
              onClick={() => validateGstinMut.mutate()}
              className="rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Validate
            </button>
          </div>
          {gstinResult && (
            <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
              <CheckCircle2
                className={`h-4 w-4 ${gstinResult.is_valid ? "text-emerald-600" : "text-rose-600"}`}
              />
              <span>
                {gstinResult.is_valid
                  ? `Valid GSTIN (${gstinResult.state_name || "Verified"})`
                  : `Invalid: ${gstinResult.errors.join(", ")}`}
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Financial Periods */}
      <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-900">Financial Periods &amp; Period Locks</h2>
          {hasPermission("Billing:configure:all") && (
            <button
              type="button"
              onClick={() => genPeriodsMut.mutate()}
              className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800"
            >
              Generate FY Monthly Periods
            </button>
          )}
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {(periodsQ.data || []).map((p) => (
            <div
              key={p.id}
              className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs"
            >
              <div>
                <div className="font-mono font-bold text-slate-900">
                  {p.period_code} ({p.financial_year_label})
                </div>
                <div className="text-[11px] text-slate-500">
                  {formatDate(p.period_start, settings)} – {formatDate(p.period_end, settings)}
                </div>
                <div className="mt-1">
                  <BillingStatusPill workflowCode="FINANCIAL_PERIOD" stateCode={p.status} />
                </div>
              </div>
              {hasPermission("Billing:approve:all") && (
                <button
                  type="button"
                  onClick={() =>
                    setPeriodConfirmTarget({
                      period: p,
                      action: p.status === "OPEN" ? "CLOSE" : "REOPEN",
                    })
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-800"
                >
                  {p.status === "OPEN" ? (
                    <Lock className="h-3 w-3" />
                  ) : (
                    <Unlock className="h-3 w-3" />
                  )}
                  <span>{p.status === "OPEN" ? "Close Period" : "Reopen"}</span>
                </button>
              )}
            </div>
          ))}
        </div>
      </div>

      <StepUpConfirmModal
        isOpen={Boolean(taxConfirmTarget)}
        onClose={() => setTaxConfirmTarget(null)}
        onConfirm={async ({ reason }) => {
          if (!taxConfirmTarget) return;
          await toggleTaxMut.mutateAsync({
            id: taxConfirmTarget.cfg.id,
            activate: taxConfirmTarget.activate,
            reason: reason || "Tax professional validation",
          });
        }}
        title={
          taxConfirmTarget?.activate ? "Validate & Activate Tax Regime" : "Deactivate Tax Regime"
        }
        description="Enter tax professional validation sign-off or change justification."
        variant={taxConfirmTarget?.activate ? "primary" : "danger"}
      />

      <StepUpConfirmModal
        isOpen={Boolean(periodConfirmTarget)}
        onClose={() => setPeriodConfirmTarget(null)}
        onConfirm={async ({ reason }) => {
          if (!periodConfirmTarget) return;
          await periodActionMut.mutateAsync({
            id: periodConfirmTarget.period.id,
            action: periodConfirmTarget.action,
            reason: reason || "Financial governance action",
          });
        }}
        title={`${
          periodConfirmTarget?.action === "CLOSE" ? "Close" : "Request Reopen"
        } Financial Period ${periodConfirmTarget?.period.period_code || ""}`}
        description="Closing locks posting entries in the selected date range; reopening requires approval audit."
        variant="danger"
      />
    </BillingShell>
  );
}
