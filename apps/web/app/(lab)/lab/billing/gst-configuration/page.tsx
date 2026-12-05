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

interface TaxRuleRow {
  id: string;
  supply_category: string;
  place_of_supply_mode: string;
  component_rates_json: Array<{ component_code: string; rate_percent: string | number }>;
  is_reverse_charge: boolean;
  is_active: boolean;
}

interface TaxConfigRow {
  id: string;
  code: string;
  name: string;
  tax_regime: string;
  is_active: boolean;
  version: number;
  validated_by_professional_name?: string | null;
  rules?: TaxRuleRow[];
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
  const [ruleConfigId, setRuleConfigId] = useState("");
  const [ruleCategory, setRuleCategory] = useState("INTRA_STATE");
  const [cgstRate, setCgstRate] = useState("9.00");
  const [sgstRate, setSgstRate] = useState("9.00");
  const [igstRate, setIgstRate] = useState("18.00");
  const [ruleActive, setRuleActive] = useState(true);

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

  const addRuleMut = useMutation({
    mutationFn: () => {
      const targetConfigId = ruleConfigId || taxQ.data?.[0]?.id;
      if (!targetConfigId) throw new Error("No tax configuration available.");
      const component_rates =
        ruleCategory === "INTRA_STATE"
          ? [
              { component_code: "CGST", rate_percent: cgstRate || "0.00" },
              { component_code: "SGST", rate_percent: sgstRate || "0.00" },
            ]
          : ruleCategory === "INTER_STATE"
            ? [{ component_code: "IGST", rate_percent: igstRate || "0.00" }]
            : [];
      return api.post(`/api/v1/lab/billing/tax/configurations/${targetConfigId}/rules`, {
        supply_category: ruleCategory,
        place_of_supply_mode:
          ruleCategory === "INTRA_STATE" || ruleCategory === "INTER_STATE" ? ruleCategory : "ANY",
        component_rates,
        is_reverse_charge: false,
        is_active: ruleActive,
      });
    },
    onSuccess: () => {
      toastSuccess("GST / Tax rate rule added.");
      void qc.invalidateQueries({ queryKey: ["billing-tax-configs"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to add tax rule"),
  });

  const toggleRuleMut = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      api.patch(`/api/v1/lab/billing/tax/rules/${id}`, {
        is_active,
        change_reason: is_active ? "Activated in GST configuration UI" : "Deactivated in UI",
      }),
    onSuccess: () => {
      toastSuccess("Tax rate rule updated.");
      void qc.invalidateQueries({ queryKey: ["billing-tax-configs"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to update tax rule"),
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
      <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900">
              Tax Rate Configurations &amp; GST Rules (CGST / SGST / IGST)
            </h2>
            <p className="text-[11px] text-slate-500">
              Active GST supply rules applied to lab testing quotations, proformas, and invoices.
            </p>
          </div>
        </div>

        <div className="space-y-3">
          {(taxQ.data || []).map((cfg) => (
            <div
              key={cfg.id}
              className="space-y-2.5 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-3 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold text-slate-900">
                    {cfg.code} — {cfg.name} (v{cfg.version})
                  </span>
                  <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] font-semibold text-slate-700">
                    Regime: {cfg.tax_regime}
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                      cfg.is_active
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-amber-100 text-amber-800"
                    }`}
                  >
                    {cfg.is_active ? "Active" : "Inactive"}
                  </span>
                  {cfg.validated_by_professional_name && (
                    <span className="text-emerald-700">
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

              {(cfg.rules || []).length > 0 ? (
                <div className="grid grid-cols-1 gap-2 pt-1 md:grid-cols-2 lg:grid-cols-3">
                  {(cfg.rules || []).map((rule) => {
                    const rateSummary =
                      rule.component_rates_json && rule.component_rates_json.length > 0
                        ? rule.component_rates_json
                            .map((c) => `${c.component_code} ${c.rate_percent}%`)
                            .join(" + ")
                        : "0% (Zero-Rated / Exempt)";
                    return (
                      <div
                        key={rule.id}
                        className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2"
                      >
                        <div>
                          <div className="font-mono text-[11px] font-bold text-slate-900">
                            {rule.supply_category}
                          </div>
                          <div className="text-[11px] text-slate-600">
                            {rateSummary}
                            {rule.is_reverse_charge ? " • RCM" : ""}
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                              rule.is_active
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-slate-100 text-slate-500"
                            }`}
                          >
                            {rule.is_active ? "Active" : "Off"}
                          </span>
                          {hasPermission("Billing:configure:all") && (
                            <button
                              type="button"
                              onClick={() =>
                                toggleRuleMut.mutate({ id: rule.id, is_active: !rule.is_active })
                              }
                              className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-semibold text-slate-700 hover:bg-slate-100"
                            >
                              {rule.is_active ? "Disable" : "Enable"}
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="rounded-lg border border-dashed border-slate-300 bg-white px-3 py-2 text-[11px] text-slate-500">
                  No GST supply rules defined on this regime yet. Add a rule below.
                </div>
              )}
            </div>
          ))}
        </div>

        {hasPermission("Billing:configure:all") && (taxQ.data || []).length > 0 && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              addRuleMut.mutate();
            }}
            className="grid grid-cols-1 gap-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3 md:grid-cols-6"
          >
            <select
              value={ruleConfigId || taxQ.data?.[0]?.id || ""}
              onChange={(e) => setRuleConfigId(e.target.value)}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs md:col-span-2"
            >
              {(taxQ.data || []).map((cfg) => (
                <option key={cfg.id} value={cfg.id}>
                  {cfg.code} — {cfg.name}
                </option>
              ))}
            </select>
            <select
              value={ruleCategory}
              onChange={(e) => setRuleCategory(e.target.value)}
              className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs"
            >
              <option value="INTRA_STATE">Intra-State (CGST + SGST)</option>
              <option value="INTER_STATE">Inter-State (IGST)</option>
              <option value="EXEMPT">Exempt / Non-GST (0%)</option>
              <option value="NIL_RATED">Nil-Rated (0%)</option>
              <option value="EXPORT">Export / LUT (0%)</option>
            </select>
            {ruleCategory === "INTRA_STATE" ? (
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.01"
                  value={cgstRate}
                  onChange={(e) => setCgstRate(e.target.value)}
                  placeholder="CGST %"
                  className="w-1/2 rounded-xl border border-slate-300 bg-white px-2 py-2 text-xs"
                />
                <input
                  type="number"
                  step="0.01"
                  value={sgstRate}
                  onChange={(e) => setSgstRate(e.target.value)}
                  placeholder="SGST %"
                  className="w-1/2 rounded-xl border border-slate-300 bg-white px-2 py-2 text-xs"
                />
              </div>
            ) : ruleCategory === "INTER_STATE" ? (
              <input
                type="number"
                step="0.01"
                value={igstRate}
                onChange={(e) => setIgstRate(e.target.value)}
                placeholder="IGST %"
                className="rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs"
              />
            ) : (
              <div className="flex items-center rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-[11px] font-semibold text-slate-500">
                Zero-Rated (0.00%)
              </div>
            )}
            <label className="inline-flex items-center gap-1.5 px-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={ruleActive}
                onChange={(e) => setRuleActive(e.target.checked)}
              />
              <span>Active</span>
            </label>
            <button
              type="submit"
              disabled={addRuleMut.isPending}
              className="inline-flex items-center justify-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add GST Rule</span>
            </button>
          </form>
        )}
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
