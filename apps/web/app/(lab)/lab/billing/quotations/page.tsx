"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Plus, Trash2 } from "lucide-react";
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
import { BillingStatusPill } from "@/components/billing/BillingStatusPill";
import { CustomerSelector } from "@/components/billing/CustomerSelector";

interface QuotationRow {
  id: string;
  quotation_number: string;
  quotation_date: string;
  validity_date: string;
  customer_id: string;
  currency_code: string;
  subtotal_amount?: string;
  discount_amount?: string;
  tax_amount?: string;
  total_payable_amount: string;
  status: string;
  requires_discount_approval: boolean;
}

interface LabTestOption {
  id: string;
  master_test_code?: string;
  master_test_name?: string;
  sac_code?: string;
  standard_price?: string;
}

interface TaxConfigOption {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
}

export default function QuotationManagementPage() {
  const { getWorkflowStates, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [selectedTestId, setSelectedTestId] = useState("");
  const [description, setDescription] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [unitRate, setUnitRate] = useState("");
  const [discountPct, setDiscountPct] = useState("0");
  const [gstApplicable, setGstApplicable] = useState(true);
  const [taxConfigId, setTaxConfigId] = useState("");
  const [supplyCategory, setSupplyCategory] = useState("");
  const [pricingHint, setPricingHint] = useState("");
  const [previewTotals, setPreviewTotals] = useState<{
    discount_amount: string;
    taxable_amount: string;
    tax_amount: string;
    grand_total: string;
  } | null>(null);

  const quotesQ = useQuery<QuotationRow[]>({
    queryKey: ["billing-quotations", statusFilter],
    queryFn: () =>
      api.get<QuotationRow[]>("/api/v1/lab/billing/quotations", {
        params: statusFilter ? { status: statusFilter } : undefined,
      }),
  });

  const testsQ = useQuery<LabTestOption[]>({
    queryKey: ["lab-tests-catalogue-lookup"],
    queryFn: async () => {
      const res = await api.get<{ items?: LabTestOption[] } | LabTestOption[]>(
        "/api/v1/lab/billing/pricing/tests"
      );
      return Array.isArray(res) ? res : res?.items || [];
    },
  });

  const taxConfigsQ = useQuery<TaxConfigOption[]>({
    queryKey: ["billing-tax-configs"],
    queryFn: () => api.get<TaxConfigOption[]>("/api/v1/lab/billing/tax/configurations"),
  });

  // Autofetch customer-specific pricing + GST breakup when test/customer/qty/GST mode changes
  useEffect(() => {
    if (!selectedTestId) {
      setPricingHint("");
      setPreviewTotals(null);
      return;
    }
    const test = (testsQ.data || []).find((t) => t.id === selectedTestId);
    if (test) {
      setDescription(
        `${test.master_test_name || "Lab Test"}${
          test.master_test_code ? ` (${test.master_test_code})` : ""
        }`
      );
    }
    let cancelled = false;
    void api
      .post<{
        discount_amount: string;
        taxable_amount: string;
        tax_amount: string;
        grand_total: string;
        lines: Array<{
          pricing_source: string;
          applied_unit_rate: string;
          discount_percent: string;
        }>;
      }>("/api/v1/lab/billing/pricing/preview", {
        customer_id: customerId || undefined,
        allow_legacy_rate_fallback: true,
        gst_applicable: gstApplicable,
        override_supply_category: supplyCategory || undefined,
        lines: [
          {
            lab_test_id: selectedTestId,
            quantity: quantity || "1",
            override_tax_configuration_id: taxConfigId || undefined,
          },
        ],
      })
      .then((res) => {
        if (cancelled) return;
        const first = res.lines?.[0];
        if (first) {
          setUnitRate(first.applied_unit_rate);
          setDiscountPct(first.discount_percent || "0");
          setPricingHint(
            `Rate source: ${first.pricing_source}${
              Number(first.discount_percent) > 0 ? ` (${first.discount_percent}% discount)` : ""
            }`
          );
        }
        setPreviewTotals({
          discount_amount: res.discount_amount,
          taxable_amount: res.taxable_amount,
          tax_amount: res.tax_amount,
          grand_total: res.grand_total,
        });
      })
      .catch(() => {
        if (!cancelled && test?.standard_price) {
          setUnitRate(test.standard_price);
          setPricingHint("Standard catalogue price");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [
    selectedTestId,
    customerId,
    quantity,
    gstApplicable,
    taxConfigId,
    supplyCategory,
    testsQ.data,
  ]);

  const createMut = useMutation({
    mutationFn: () =>
      api.post<QuotationRow>("/api/v1/lab/billing/quotations", {
        customer_id: customerId,
        gst_applicable: gstApplicable,
        tax_configuration_id: taxConfigId || undefined,
        override_supply_category: supplyCategory || undefined,
        lines: [
          {
            lab_test_id: selectedTestId || undefined,
            description: description.trim(),
            quantity,
            unit_rate: unitRate,
            discount_percent: discountPct || "0",
          },
        ],
      }),
    onSuccess: (q) => {
      toastSuccess(`Quotation ${q.quotation_number} created.`);
      setSelectedTestId("");
      setDescription("");
      setUnitRate("");
      setDiscountPct("0");
      setPricingHint("");
      setPreviewTotals(null);
      void qc.invalidateQueries({ queryKey: ["billing-quotations"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to create quotation"),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/lab/billing/quotations/${id}`),
    onSuccess: () => {
      toastSuccess("Draft quotation deleted.");
      void qc.invalidateQueries({ queryKey: ["billing-quotations"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Delete failed"),
  });

  const columns: Column<QuotationRow>[] = [
    {
      key: "quotation_number",
      header: "Quotation #",
      render: (r) => (
        <Link
          href={`/lab/billing/quotations/${r.id}`}
          className="font-mono font-bold text-blue-700 hover:underline"
        >
          {r.quotation_number}
        </Link>
      ),
    },
    {
      key: "quotation_date",
      header: "Date",
      render: (r) => formatDate(r.quotation_date, settings),
    },
    {
      key: "validity_date",
      header: "Valid Until",
      render: (r) => formatDate(r.validity_date, settings),
    },
    {
      key: "discount_amount",
      header: "Discount",
      align: "right",
      render: (r) => (
        <span className="font-mono text-emerald-700">
          {formatCurrency(r.discount_amount || "0.00", settings, r.currency_code)}
        </span>
      ),
    },
    {
      key: "tax_amount",
      header: "Tax",
      align: "right",
      render: (r) => (
        <span className="font-mono text-slate-600">
          {formatCurrency(r.tax_amount || "0.00", settings, r.currency_code)}
        </span>
      ),
    },
    {
      key: "total_payable_amount",
      header: "Total",
      align: "right",
      render: (r) => (
        <span className="font-mono font-semibold">
          {formatCurrency(r.total_payable_amount, settings, r.currency_code)}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <BillingStatusPill workflowCode="QUOTATION" stateCode={r.status} />,
    },
    {
      key: "actions",
      header: "Actions",
      render: (r) => (
        <div className="flex flex-wrap gap-1.5">
          <Link
            href={`/lab/billing/quotations/${r.id}`}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <span>Open</span>
            <ExternalLink className="h-3 w-3" />
          </Link>
          {r.status === "DRAFT" && hasPermission("Billing:edit:all") && (
            <button
              type="button"
              onClick={() => deleteMut.mutate(r.id)}
              disabled={deleteMut.isPending}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-xs font-semibold text-rose-700"
            >
              <Trash2 className="h-3 w-3" />
              <span>Delete</span>
            </button>
          )}
        </div>
      ),
    },
  ];

  const states = getWorkflowStates("QUOTATION");

  return (
    <BillingShell
      title="Quotation Management"
      subtitle="Pre-testing commercial estimates, validity tracking, approval workflows, and conversion."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
      actions={
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold"
        >
          <option value="">All Statuses</option>
          {states.map((s) => (
            <option key={s.state_code} value={s.state_code}>
              {s.display_name}
            </option>
          ))}
        </select>
      }
    >
      {hasPermission("Billing:create:all") && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"
        >
          <div className="grid grid-cols-1 gap-3 md:grid-cols-6">
            <div className="md:col-span-2">
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                Customer
              </label>
              <CustomerSelector value={customerId} onChange={setCustomerId} required />
            </div>
            <div className="md:col-span-2">
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                Catalogue Test (Auto-Fetches Customer Price &amp; Discount)
              </label>
              <select
                value={selectedTestId}
                onChange={(e) => setSelectedTestId(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
              >
                <option value="">Custom manual line...</option>
                {(testsQ.data || []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.master_test_code ? `${t.master_test_code} — ` : ""}
                    {t.master_test_name || "Lab Test"}
                  </option>
                ))}
              </select>
            </div>
            <div className="md:col-span-2">
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                Service / Test Line Description
              </label>
              <input
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                required
                placeholder="Testing line description"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-6">
            <div>
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                Qty &amp; Rate
              </label>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  step="0.001"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  required
                  className="w-1/3 rounded-xl border border-slate-300 px-2 py-2 text-xs"
                />
                <input
                  type="number"
                  step="0.01"
                  value={unitRate}
                  onChange={(e) => setUnitRate(e.target.value)}
                  required
                  placeholder="Rate"
                  className="w-2/3 rounded-xl border border-slate-300 px-2.5 py-2 text-xs"
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                Discount %
              </label>
              <input
                type="number"
                step="0.01"
                value={discountPct}
                onChange={(e) => setDiscountPct(e.target.value)}
                placeholder="Disc %"
                className="w-full rounded-xl border border-slate-300 px-2.5 py-2 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                GST Mode
              </label>
              <div className="flex overflow-hidden rounded-xl border border-slate-300 bg-slate-50 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setGstApplicable(true)}
                  className={`flex-1 px-2.5 py-2 ${
                    gstApplicable ? "bg-slate-900 text-white" : "text-slate-700"
                  }`}
                >
                  With GST
                </button>
                <button
                  type="button"
                  onClick={() => setGstApplicable(false)}
                  className={`flex-1 px-2.5 py-2 ${
                    !gstApplicable ? "bg-slate-900 text-white" : "text-slate-700"
                  }`}
                >
                  Without GST
                </button>
              </div>
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                Tax Regime
              </label>
              <select
                value={taxConfigId}
                disabled={!gstApplicable}
                onChange={(e) => setTaxConfigId(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs disabled:opacity-50"
              >
                <option value="">Auto Active GST</option>
                {(taxConfigsQ.data || [])
                  .filter((c) => c.is_active)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.code} — {c.name}
                    </option>
                  ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                GST Supply Type
              </label>
              <select
                value={supplyCategory}
                disabled={!gstApplicable}
                onChange={(e) => setSupplyCategory(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-xs disabled:opacity-50"
              >
                <option value="">Auto (CGST+SGST / IGST)</option>
                <option value="INTRA_STATE">Intra-State (CGST + SGST)</option>
                <option value="INTER_STATE">Inter-State (IGST)</option>
                <option value="EXEMPT">Exempt (0%)</option>
                <option value="NIL_RATED">Nil-Rated (0%)</option>
                <option value="EXPORT">Export / LUT (0%)</option>
              </select>
            </div>
            <div className="flex items-end">
              <button
                type="submit"
                disabled={createMut.isPending}
                className="inline-flex w-full items-center justify-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Create Quote</span>
              </button>
            </div>
          </div>

          {(pricingHint || previewTotals) && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-700">
              <span className="font-medium text-blue-700">{pricingHint}</span>
              {previewTotals && (
                <span className="font-mono">
                  Discount: {formatCurrency(previewTotals.discount_amount, settings)} • Taxable:{" "}
                  {formatCurrency(previewTotals.taxable_amount, settings)} • GST:{" "}
                  {formatCurrency(previewTotals.tax_amount, settings)} • Est. Total:{" "}
                  <strong>{formatCurrency(previewTotals.grand_total, settings)}</strong>
                </span>
              )}
            </div>
          )}
        </form>
      )}

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={quotesQ.data || []} isLoading={quotesQ.isLoading} />
      </div>
    </BillingShell>
  );
}
