"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Calculator, Pencil, Plus, Power } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { formatCurrency, useBillingMetadata, usePermissions } from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";

interface PricingRuleRow {
  id: string;
  laboratory_enabled_test_id: string;
  pricing_dimension: string;
  customer_id?: string | null;
  material_category_code?: string | null;
  min_quantity?: string | null;
  rate?: string | null;
  discount_percent?: string | null;
  priority_order: number;
  is_active: boolean;
}

interface ChargeRuleRow {
  id: string;
  charge_type: string;
  code: string;
  display_name: string;
  calculation_mode: string;
  amount_or_percent: string;
  is_active: boolean;
}

interface LabTestOption {
  id: string;
  master_test_code?: string;
  master_test_name?: string;
  test_code?: string;
  code?: string;
  test_name?: string;
  name?: string;
  master_test_id?: string;
}

export default function PricingManagementPage() {
  const { metadata, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [labTestId, setLabTestId] = useState("");
  const [dimension, setDimension] = useState("");
  const [rate, setRate] = useState("");
  const [discountPct, setDiscountPct] = useState("0.00");
  const [minQty, setMinQty] = useState("1");
  const [effectiveFrom, setEffectiveFrom] = useState(() => new Date().toISOString().slice(0, 10));

  const [editingRule, setEditingRule] = useState<{
    id: string;
    rate: string;
    discount_percent: string;
  } | null>(null);

  const [chargeCode, setChargeCode] = useState("");
  const [chargeName, setChargeName] = useState("");
  const [chargeType, setChargeType] = useState("");
  const [calcMode, setCalcMode] = useState("");
  const [chargeVal, setChargeVal] = useState("");

  const dimensions = metadata?.pricing_dimensions || [];
  const chargeTypes = metadata?.charge_types || [];
  const calcModes = metadata?.calculation_modes || [];
  const triggerModes = metadata?.trigger_modes || [];
  const effDimension = dimension || dimensions[0]?.code || "";
  const effChargeType = chargeType || chargeTypes[0]?.code || "";
  const effCalcMode = calcMode || calcModes[0]?.code || "";

  const [triggerMode, setTriggerMode] = useState("");
  const [excludeRetests, setExcludeRetests] = useState(true);
  const [autoCreateInvoice, setAutoCreateInvoice] = useState<boolean | null>(null);
  const [autoIssueInvoice, setAutoIssueInvoice] = useState<boolean | null>(null);
  const [defaultGstApplicable, setDefaultGstApplicable] = useState<boolean | null>(null);

  const [previewTestId, setPreviewTestId] = useState("");
  const [previewQty, setPreviewQty] = useState("1");
  const [previewGst, setPreviewGst] = useState(true);
  const [previewResult, setPreviewResult] = useState<Record<string, unknown> | null>(null);

  const rulesQ = useQuery<PricingRuleRow[]>({
    queryKey: ["billing-pricing-rules"],
    queryFn: () => api.get<PricingRuleRow[]>("/api/v1/lab/billing/pricing/rules"),
  });

  const chargesQ = useQuery<ChargeRuleRow[]>({
    queryKey: ["billing-charge-rules"],
    queryFn: () => api.get<ChargeRuleRow[]>("/api/v1/lab/billing/pricing/charge-rules"),
  });

  const triggerQ = useQuery<{ trigger_mode: string; exclude_internal_retests: boolean }>({
    queryKey: ["billing-trigger-policy"],
    queryFn: () => api.get("/api/v1/lab/billing/pricing/trigger-policy"),
  });

  const autoPolicyQ = useQuery<{
    auto_create_invoice_on_trigger: boolean;
    auto_issue_invoice_on_trigger: boolean;
    default_gst_applicable: boolean;
  }>({
    queryKey: ["billing-automation-policy"],
    queryFn: () => api.get("/api/v1/lab/billing/automations/policy"),
  });

  const effAutoCreate =
    autoCreateInvoice ?? autoPolicyQ.data?.auto_create_invoice_on_trigger ?? true;
  const effAutoIssue = autoIssueInvoice ?? autoPolicyQ.data?.auto_issue_invoice_on_trigger ?? true;
  const effDefaultGst = defaultGstApplicable ?? autoPolicyQ.data?.default_gst_applicable ?? true;

  const testsQ = useQuery<LabTestOption[]>({
    queryKey: ["lab-tests-catalogue-lookup"],
    queryFn: async () => {
      const res = await api.get<{ items?: LabTestOption[] } | LabTestOption[]>(
        "/api/v1/lab/billing/pricing/tests"
      );
      return Array.isArray(res) ? res : res?.items || [];
    },
  });

  const createRuleMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/pricing/rules", {
        laboratory_enabled_test_id: labTestId,
        pricing_dimension: effDimension,
        rate: rate || "0.00",
        discount_percent: discountPct || "0.00",
        min_quantity: Number(minQty) || 1,
        effective_from: effectiveFrom || new Date().toISOString().slice(0, 10),
      }),
    onSuccess: () => {
      toastSuccess("Pricing rule added.");
      setRate("");
      void qc.invalidateQueries({ queryKey: ["billing-pricing-rules"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to save rule"),
  });

  const updateRuleMut = useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: {
        rate?: string;
        discount_percent?: string;
        is_active?: boolean;
        change_reason?: string;
      };
    }) => api.patch(`/api/v1/lab/billing/pricing/rules/${id}`, payload),
    onSuccess: () => {
      toastSuccess("Pricing rule updated.");
      setEditingRule(null);
      void qc.invalidateQueries({ queryKey: ["billing-pricing-rules"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to update rule"),
  });

  const createChargeMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/pricing/charge-rules", {
        charge_type: effChargeType,
        code: chargeCode.trim().toUpperCase(),
        display_name: chargeName.trim(),
        calculation_mode: effCalcMode,
        amount_or_percent: chargeVal,
      }),
    onSuccess: () => {
      toastSuccess("Charge rule created.");
      setChargeCode("");
      setChargeName("");
      setChargeVal("");
      void qc.invalidateQueries({ queryKey: ["billing-charge-rules"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to save charge rule"),
  });

  const toggleChargeMut = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      api.patch(`/api/v1/lab/billing/pricing/charge-rules/${id}`, {
        is_active,
        change_reason: is_active ? "Activated in Pricing UI" : "Deactivated in Pricing UI",
      }),
    onSuccess: () => {
      toastSuccess("Charge rule status updated.");
      void qc.invalidateQueries({ queryKey: ["billing-charge-rules"] });
    },
    onError: (err) =>
      toastError(err instanceof Error ? err.message : "Failed to update charge rule"),
  });

  const triggerMut = useMutation({
    mutationFn: async () => {
      await api.put("/api/v1/lab/billing/pricing/trigger-policy", {
        trigger_mode: triggerMode || triggerQ.data?.trigger_mode,
        exclude_internal_retests: excludeRetests,
        change_reason: "Updated from Pricing Management UI",
      });
      await api.put("/api/v1/lab/billing/automations/policy", {
        auto_create_invoice_on_trigger: effAutoCreate,
        auto_issue_invoice_on_trigger: effAutoIssue,
        default_gst_applicable: effDefaultGst,
      });
    },
    onSuccess: () => {
      toastSuccess("Billing trigger & automation policy saved.");
      void qc.invalidateQueries({ queryKey: ["billing-trigger-policy"] });
      void qc.invalidateQueries({ queryKey: ["billing-automation-policy"] });
    },
    onError: (err) =>
      toastError(err instanceof Error ? err.message : "Failed to update trigger policy"),
  });

  const previewMut = useMutation({
    mutationFn: () =>
      api.post<Record<string, unknown>>("/api/v1/lab/billing/pricing/preview", {
        allow_legacy_rate_fallback: true,
        gst_applicable: previewGst,
        lines: [{ lab_test_id: previewTestId, quantity: previewQty }],
      }),
    onSuccess: (res) => setPreviewResult(res),
    onError: (err) => toastError(err instanceof Error ? err.message : "Preview failed"),
  });

  const ruleCols: Column<PricingRuleRow>[] = [
    {
      key: "pricing_dimension",
      header: "Dimension",
      render: (r) => <span className="font-semibold">{r.pricing_dimension}</span>,
    },
    {
      key: "laboratory_enabled_test_id",
      header: "Test ID",
      render: (r) => (
        <span className="font-mono text-[11px]">{r.laboratory_enabled_test_id.slice(0, 8)}</span>
      ),
    },
    {
      key: "rate",
      header: "Rate",
      align: "right",
      render: (r) => (r.rate ? formatCurrency(r.rate, settings) : "—"),
    },
    {
      key: "discount_percent",
      header: "Discount %",
      align: "right",
      render: (r) => `${r.discount_percent || "0.00"}%`,
    },
    { key: "priority_order", header: "Priority", align: "right" },
    {
      key: "is_active",
      header: "Status",
      render: (r) => (
        <span
          className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
            r.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"
          }`}
        >
          {r.is_active ? "Active" : "Inactive"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (r) =>
        hasPermission("Billing:configure:all") ? (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() =>
                setEditingRule({
                  id: r.id,
                  rate: String(r.rate || "0.00"),
                  discount_percent: String(r.discount_percent || "0.00"),
                })
              }
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-700"
            >
              <Pencil className="h-3 w-3" />
              <span>Edit</span>
            </button>
            <button
              type="button"
              onClick={() =>
                updateRuleMut.mutate({
                  id: r.id,
                  payload: {
                    is_active: !r.is_active,
                    change_reason: r.is_active ? "Deactivated in UI" : "Activated in UI",
                  },
                })
              }
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-700"
            >
              <Power className="h-3 w-3" />
              <span>{r.is_active ? "Disable" : "Enable"}</span>
            </button>
          </div>
        ) : (
          "—"
        ),
    },
  ];

  return (
    <BillingShell
      title="Pricing Management"
      subtitle="Multi-dimension test rate rules, urgent/sampling surcharges, trigger policy, and price simulator."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
    >
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {hasPermission("Billing:configure:all") && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createRuleMut.mutate();
            }}
            className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <h2 className="text-sm font-bold text-slate-900">Add Test Pricing Rule</h2>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <select
                value={labTestId}
                onChange={(e) => setLabTestId(e.target.value)}
                required
                className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
              >
                <option value="">Select lab test...</option>
                {(testsQ.data || []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.master_test_code || t.test_code || t.code || t.id.slice(0, 8)} —{" "}
                    {t.master_test_name || t.test_name || t.name || "Lab Test"}
                  </option>
                ))}
              </select>
              <select
                value={effDimension}
                onChange={(e) => setDimension(e.target.value)}
                required
                className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
              >
                {dimensions.map((d) => (
                  <option key={d.code} value={d.code}>
                    {d.display_name}
                  </option>
                ))}
              </select>
              <input
                type="number"
                step="0.01"
                value={rate}
                onChange={(e) => setRate(e.target.value)}
                placeholder="Fixed Unit Rate"
                className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
              <input
                type="number"
                step="0.01"
                value={discountPct}
                onChange={(e) => setDiscountPct(e.target.value)}
                placeholder="Discount %"
                className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
              <input
                type="number"
                step="1"
                value={minQty}
                onChange={(e) => setMinQty(e.target.value)}
                placeholder="Min Quantity"
                className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
              <input
                type="date"
                value={effectiveFrom}
                onChange={(e) => setEffectiveFrom(e.target.value)}
                required
                className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
              <button
                type="submit"
                disabled={createRuleMut.isPending}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white sm:col-span-2"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Save Pricing Rule</span>
              </button>
            </div>
          </form>
        )}

        {/* Billing Trigger Policy & Calculator */}
        <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900">
            Billing Trigger Policy &amp; Automation
          </h2>
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={triggerMode || triggerQ.data?.trigger_mode || triggerModes[0]?.code || ""}
                onChange={(e) => setTriggerMode(e.target.value)}
                className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
              >
                {triggerModes.map((m) => (
                  <option key={m.code} value={m.code}>
                    {m.display_name}
                  </option>
                ))}
              </select>
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={excludeRetests}
                  onChange={(e) => setExcludeRetests(e.target.checked)}
                />
                <span>Exclude internal retests</span>
              </label>
              {hasPermission("Billing:configure:all") && (
                <button
                  type="button"
                  onClick={() => triggerMut.mutate()}
                  disabled={triggerMut.isPending}
                  className="rounded-xl bg-blue-600 px-3 py-2 text-xs font-semibold text-white"
                >
                  Save Trigger Policy
                </button>
              )}
            </div>
            <div className="flex flex-wrap gap-4 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-700">
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={effAutoCreate}
                  onChange={(e) => setAutoCreateInvoice(e.target.checked)}
                />
                <span>Auto-generate bills at trigger stage</span>
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={effAutoIssue}
                  onChange={(e) => setAutoIssueInvoice(e.target.checked)}
                />
                <span>Auto-issue generated invoices</span>
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={effDefaultGst}
                  onChange={(e) => setDefaultGstApplicable(e.target.checked)}
                />
                <span>Bill with GST by default</span>
              </label>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
            <select
              value={previewTestId}
              onChange={(e) => setPreviewTestId(e.target.value)}
              className="flex-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              <option value="">Select test to simulate price...</option>
              {(testsQ.data || []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.master_test_code || t.test_code || t.code || t.id.slice(0, 8)} —{" "}
                  {t.master_test_name || t.test_name || t.name || "Lab Test"}
                </option>
              ))}
            </select>
            <input
              type="number"
              min="1"
              value={previewQty}
              onChange={(e) => setPreviewQty(e.target.value)}
              className="w-20 rounded-xl border border-slate-300 px-2.5 py-2 text-xs"
            />
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={previewGst}
                onChange={(e) => setPreviewGst(e.target.checked)}
              />
              <span>With GST</span>
            </label>
            <button
              type="button"
              disabled={!previewTestId}
              onClick={() => previewMut.mutate()}
              className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800"
            >
              <Calculator className="h-3.5 w-3.5" />
              <span>Preview</span>
            </button>
          </div>

          {previewResult && (
            <div className="rounded-xl bg-slate-50 p-3 font-mono text-xs text-slate-800">
              Taxable: {formatCurrency(String(previewResult.taxable_amount || 0), settings)} | Tax:{" "}
              {formatCurrency(String(previewResult.tax_amount || 0), settings)} | Grand Total:{" "}
              <strong>{formatCurrency(String(previewResult.grand_total || 0), settings)}</strong>
            </div>
          )}
        </div>
      </div>

      {/* Charge Rules */}
      {hasPermission("Billing:configure:all") && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createChargeMut.mutate();
          }}
          className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-6"
        >
          <select
            value={effChargeType}
            onChange={(e) => setChargeType(e.target.value)}
            required
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            {chargeTypes.map((ct) => (
              <option key={ct.code} value={ct.code}>
                {ct.display_name}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={chargeCode}
            onChange={(e) => setChargeCode(e.target.value)}
            required
            placeholder="Code"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={chargeName}
            onChange={(e) => setChargeName(e.target.value)}
            required
            placeholder="Display Name"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <select
            value={effCalcMode}
            onChange={(e) => setCalcMode(e.target.value)}
            required
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            {calcModes.map((cm) => (
              <option key={cm.code} value={cm.code}>
                {cm.display_name}
              </option>
            ))}
          </select>
          <input
            type="number"
            step="0.01"
            value={chargeVal}
            onChange={(e) => setChargeVal(e.target.value)}
            required
            placeholder="Amount / %"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <button
            type="submit"
            className="rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
          >
            Add Surcharge Rule
          </button>
        </form>
      )}

      {editingRule && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            updateRuleMut.mutate({
              id: editingRule.id,
              payload: {
                rate: editingRule.rate,
                discount_percent: editingRule.discount_percent,
                change_reason: "Edited rate from Pricing UI",
              },
            });
          }}
          className="flex flex-wrap items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 p-4 shadow-sm"
        >
          <span className="text-xs font-bold text-slate-800">Edit Rule Rate / Discount:</span>
          <input
            type="number"
            step="0.01"
            value={editingRule.rate}
            onChange={(e) =>
              setEditingRule((prev) => (prev ? { ...prev, rate: e.target.value } : null))
            }
            placeholder="Rate"
            className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs"
          />
          <input
            type="number"
            step="0.01"
            value={editingRule.discount_percent}
            onChange={(e) =>
              setEditingRule((prev) =>
                prev ? { ...prev, discount_percent: e.target.value } : null
              )
            }
            placeholder="Discount %"
            className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs"
          />
          <button
            type="submit"
            disabled={updateRuleMut.isPending}
            className="rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white"
          >
            Save Changes
          </button>
          <button
            type="button"
            onClick={() => setEditingRule(null)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700"
          >
            Cancel
          </button>
        </form>
      )}

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={ruleCols} data={rulesQ.data || []} isLoading={rulesQ.isLoading} />
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h3 className="mb-2 text-xs font-bold uppercase text-slate-500">Additional Charge Rules</h3>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          {(chargesQ.data || []).map((c) => (
            <div
              key={c.id}
              className="flex items-start justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs"
            >
              <div>
                <div className="font-bold text-slate-900">
                  {c.code} — {c.display_name}
                </div>
                <div className="text-[11px] text-slate-600">
                  {c.charge_type} • {c.calculation_mode} ({c.amount_or_percent})
                </div>
              </div>
              {hasPermission("Billing:configure:all") && (
                <button
                  type="button"
                  onClick={() => toggleChargeMut.mutate({ id: c.id, is_active: !c.is_active })}
                  className={`rounded-lg px-2 py-1 text-[10px] font-semibold ${
                    c.is_active
                      ? "border border-slate-200 bg-white text-slate-700"
                      : "bg-emerald-600 text-white"
                  }`}
                >
                  {c.is_active ? "Disable" : "Enable"}
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </BillingShell>
  );
}
