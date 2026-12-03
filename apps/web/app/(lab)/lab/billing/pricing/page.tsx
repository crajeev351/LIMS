"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Calculator, Plus } from "lucide-react";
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
  test_code?: string;
  code?: string;
  test_name?: string;
  name?: string;
  master_test_id?: string;
}

export default function PricingManagementPage() {
  const { settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [labTestId, setLabTestId] = useState("");
  const [dimension, setDimension] = useState("STANDARD");
  const [rate, setRate] = useState("");
  const [discountPct, setDiscountPct] = useState("0.00");
  const [minQty, setMinQty] = useState("1");

  const [chargeCode, setChargeCode] = useState("");
  const [chargeName, setChargeName] = useState("");
  const [chargeType, setChargeType] = useState("URGENT_SURCHARGE");
  const [calcMode, setCalcMode] = useState("FIXED");
  const [chargeVal, setChargeVal] = useState("");

  const [triggerMode, setTriggerMode] = useState("");
  const [excludeRetests, setExcludeRetests] = useState(true);

  const [previewTestId, setPreviewTestId] = useState("");
  const [previewQty, setPreviewQty] = useState("1");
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

  const testsQ = useQuery<LabTestOption[]>({
    queryKey: ["lab-tests-catalogue-lookup"],
    queryFn: async () => {
      const res = await api.get<{ items?: LabTestOption[] } | LabTestOption[]>(
        "/api/v1/lab/catalogue/tests"
      );
      return Array.isArray(res) ? res : res?.items || [];
    },
  });

  const createRuleMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/pricing/rules", {
        laboratory_enabled_test_id: labTestId,
        pricing_dimension: dimension,
        rate: rate || undefined,
        discount_percent: discountPct || "0.00",
        min_quantity: minQty || undefined,
      }),
    onSuccess: () => {
      toastSuccess("Pricing rule added.");
      setRate("");
      void qc.invalidateQueries({ queryKey: ["billing-pricing-rules"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to save rule"),
  });

  const createChargeMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/pricing/charge-rules", {
        charge_type: chargeType,
        code: chargeCode.trim().toUpperCase(),
        display_name: chargeName.trim(),
        calculation_mode: calcMode,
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

  const triggerMut = useMutation({
    mutationFn: () =>
      api.put("/api/v1/lab/billing/pricing/trigger-policy", {
        trigger_mode: triggerMode || triggerQ.data?.trigger_mode,
        exclude_internal_retests: excludeRetests,
        change_reason: "Updated from Pricing Management UI",
      }),
    onSuccess: () => {
      toastSuccess("Billing trigger policy saved.");
      void qc.invalidateQueries({ queryKey: ["billing-trigger-policy"] });
    },
    onError: (err) =>
      toastError(err instanceof Error ? err.message : "Failed to update trigger policy"),
  });

  const previewMut = useMutation({
    mutationFn: () =>
      api.post<Record<string, unknown>>("/api/v1/lab/billing/pricing/preview", {
        allow_legacy_rate_fallback: true,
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
                    {t.test_code || t.code} — {t.test_name || t.name}
                  </option>
                ))}
              </select>
              <select
                value={dimension}
                onChange={(e) => setDimension(e.target.value)}
                className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
              >
                <option value="STANDARD">STANDARD</option>
                <option value="MATERIAL_CATEGORY">MATERIAL_CATEGORY</option>
                <option value="VOLUME_TIER">VOLUME_TIER</option>
                <option value="CONTRACT">CONTRACT</option>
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
              <button
                type="submit"
                disabled={createRuleMut.isPending}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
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
            Billing Trigger Policy &amp; Price Preview
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={triggerMode || triggerQ.data?.trigger_mode || ""}
              onChange={(e) => setTriggerMode(e.target.value)}
              className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              <option value="ON_INWARD_ACCEPTED">ON_INWARD_ACCEPTED</option>
              <option value="ON_TEST_CONFIRMED">ON_TEST_CONFIRMED</option>
              <option value="ON_REPORT_RELEASED">ON_REPORT_RELEASED</option>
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
                className="rounded-xl bg-blue-600 px-3 py-2 text-xs font-semibold text-white"
              >
                Update Trigger Policy
              </button>
            )}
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
                  {t.test_code || t.code} — {t.test_name || t.name}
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
            value={chargeType}
            onChange={(e) => setChargeType(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            <option value="URGENT_SURCHARGE">URGENT_SURCHARGE</option>
            <option value="SITE_VISIT_FEE">SITE_VISIT_FEE</option>
            <option value="SAMPLING_CHARGE">SAMPLING_CHARGE</option>
            <option value="MOBILIZATION_FEE">MOBILIZATION_FEE</option>
            <option value="MIN_BILLING_CHARGE">MIN_BILLING_CHARGE</option>
          </select>
          <input
            type="text"
            value={chargeCode}
            onChange={(e) => setChargeCode(e.target.value)}
            required
            placeholder="Code (e.g. URG_FEE)"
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
            value={calcMode}
            onChange={(e) => setCalcMode(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
          >
            <option value="FIXED">FIXED</option>
            <option value="PERCENT">PERCENT</option>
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

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={ruleCols} data={rulesQ.data || []} isLoading={rulesQ.isLoading} />
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h3 className="mb-2 text-xs font-bold uppercase text-slate-500">Additional Charge Rules</h3>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          {(chargesQ.data || []).map((c) => (
            <div key={c.id} className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
              <div className="font-bold text-slate-900">
                {c.code} — {c.display_name}
              </div>
              <div className="text-[11px] text-slate-600">
                {c.charge_type} • {c.calculation_mode} ({c.amount_or_percent})
              </div>
            </div>
          ))}
        </div>
      </div>
    </BillingShell>
  );
}
