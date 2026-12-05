"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  formatCurrency,
  formatDate,
  useBillingMetadata,
  usePermissions,
} from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { CustomerSelector } from "@/components/billing/CustomerSelector";

interface CustomerPricingRule {
  id: string;
  laboratory_enabled_test_id: string;
  pricing_dimension: string;
  customer_id?: string | null;
  rate?: string | null;
  discount_percent?: string | null;
  effective_from?: string | null;
  effective_to?: string | null;
  is_active: boolean;
}

interface LabTestLookup {
  id: string;
  master_test_code?: string;
  master_test_name?: string;
  test_code?: string;
  code?: string;
  test_name?: string;
  name?: string;
}

export default function CustomerPricingPage() {
  const { settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [customerId, setCustomerId] = useState("");
  const [labTestId, setLabTestId] = useState("");
  const [rate, setRate] = useState("");
  const [discountPct, setDiscountPct] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState(() => new Date().toISOString().slice(0, 10));

  const rulesQ = useQuery<CustomerPricingRule[]>({
    queryKey: ["billing-customer-pricing", customerId],
    queryFn: () =>
      api.get<CustomerPricingRule[]>("/api/v1/lab/billing/pricing/rules", {
        params: customerId ? { customer_id: customerId } : undefined,
      }),
  });

  const testsQ = useQuery<LabTestLookup[]>({
    queryKey: ["lab-tests-customer-pricing"],
    queryFn: async () => {
      const res = await api.get<{ items?: LabTestLookup[] } | LabTestLookup[]>(
        "/api/v1/lab/billing/pricing/tests"
      );
      return Array.isArray(res) ? res : res?.items || [];
    },
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/pricing/rules", {
        laboratory_enabled_test_id: labTestId,
        pricing_dimension: "CUSTOMER_RATE",
        customer_id: customerId,
        rate: rate || "0.00",
        discount_percent: discountPct || undefined,
        effective_from: effectiveFrom || new Date().toISOString().slice(0, 10),
        priority_order: 10,
      }),
    onSuccess: () => {
      toastSuccess("Customer special pricing rule saved.");
      setRate("");
      setDiscountPct("");
      void qc.invalidateQueries({ queryKey: ["billing-customer-pricing"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to add rule"),
  });

  const columns: Column<CustomerPricingRule>[] = [
    { key: "pricing_dimension", header: "Rule Scope" },
    {
      key: "laboratory_enabled_test_id",
      header: "Test",
      render: (r) => {
        const t = (testsQ.data || []).find((x) => x.id === r.laboratory_enabled_test_id);
        const label = t
          ? `${t.master_test_code || t.test_code || t.code || ""} — ${
              t.master_test_name || t.test_name || t.name || "Lab Test"
            }`
          : r.laboratory_enabled_test_id.slice(0, 8);
        return <span className="text-xs font-medium text-slate-800">{label}</span>;
      },
    },
    {
      key: "rate",
      header: "Special Rate",
      align: "right",
      render: (r) => (r.rate ? formatCurrency(r.rate, settings) : "—"),
    },
    {
      key: "discount_percent",
      header: "Discount %",
      align: "right",
      render: (r) => (r.discount_percent ? `${r.discount_percent}%` : "—"),
    },
    {
      key: "effective_from",
      header: "Effective From",
      render: (r) => formatDate(r.effective_from, settings),
    },
  ];

  const rows = (rulesQ.data || []).filter((r) => Boolean(r.customer_id));

  return (
    <BillingShell
      title="Customer Specific Pricing & Contracts"
      subtitle="Configure customer-negotiated rates, contract discounts, and effective date windows."
      backHref="/lab/billing/pricing"
      backLabel="Pricing Management"
    >
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-6">
          <div className="md:col-span-2">
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Customer
            </label>
            <CustomerSelector
              value={customerId}
              onChange={setCustomerId}
              includeAllOption
              allLabel="All Customers"
            />
          </div>
          {hasPermission("Billing:configure:all") && (
            <>
              <div className="md:col-span-2">
                <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                  Test
                </label>
                <select
                  value={labTestId}
                  onChange={(e) => setLabTestId(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                >
                  <option value="">Select test...</option>
                  {(testsQ.data || []).map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.master_test_code || t.test_code || t.code || t.id.slice(0, 8)} —{" "}
                      {t.master_test_name || t.test_name || t.name || "Lab Test"}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                  Rate / Discount %
                </label>
                <div className="flex gap-1.5">
                  <input
                    type="number"
                    step="0.01"
                    value={rate}
                    onChange={(e) => setRate(e.target.value)}
                    placeholder="Rate"
                    className="w-1/2 rounded-xl border border-slate-300 px-2.5 py-2 text-xs"
                  />
                  <input
                    type="number"
                    step="0.01"
                    value={discountPct}
                    onChange={(e) => setDiscountPct(e.target.value)}
                    placeholder="%"
                    className="w-1/2 rounded-xl border border-slate-300 px-2.5 py-2 text-xs"
                  />
                </div>
              </div>
              <div className="flex flex-col justify-end">
                <button
                  type="button"
                  disabled={!customerId || !labTestId || createMut.isPending}
                  onClick={() => createMut.mutate()}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span>Assign Rate</span>
                </button>
              </div>
              <div className="md:col-span-2">
                <input
                  type="date"
                  value={effectiveFrom}
                  onChange={(e) => setEffectiveFrom(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
            </>
          )}
        </div>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={rows} isLoading={rulesQ.isLoading} />
      </div>
    </BillingShell>
  );
}
