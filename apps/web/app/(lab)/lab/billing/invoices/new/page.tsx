"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useForm, useFieldArray } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { formatCurrency, useBillingMetadata } from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { CustomerSelector } from "@/components/billing/CustomerSelector";
import { StepUpConfirmModal } from "@/components/billing/StepUpConfirmModal";

const invoiceLineSchema = z.object({
  lab_test_id: z.string().optional(),
  description: z.string().optional(),
  hsn_sac_code: z.string().optional(),
  quantity: z.string().optional(),
  unit_rate: z.string().optional(),
  discount_percent: z.string().optional(),
});

const invoiceFormSchema = z.object({
  customer_id: z.string().uuid("Select a valid customer"),
  purchase_order_number: z.string().optional(),
  customer_reference: z.string().optional(),
  place_of_supply_state_code: z.string().optional(),
  gst_applicable: z.boolean().default(true),
  tax_configuration_id: z.string().optional(),
  override_supply_category: z.string().optional(),
  is_reverse_charge: z.boolean().optional(),
  lines: z.array(invoiceLineSchema),
});

type InvoiceFormValues = z.infer<typeof invoiceFormSchema>;

interface BillableItem {
  source_type: string;
  source_id: string;
  inward_number?: string;
  test_code: string;
  test_name: string;
  quantity: string;
  estimated_taxable_amount: string;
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

export default function TaxInvoiceCreationPage() {
  const router = useRouter();
  const { settings } = useBillingMetadata();
  const { success: toastSuccess, error: toastError } = useToast();

  const [selectedSources, setSelectedSources] = useState<string[]>([]);
  const [confirmIssueOpen, setConfirmIssueOpen] = useState(false);
  const [createdDraftId, setCreatedDraftId] = useState<string | null>(null);
  const [lineHints, setLineHints] = useState<Record<number, string>>({});

  const form = useForm<InvoiceFormValues>({
    resolver: zodResolver(invoiceFormSchema),
    defaultValues: {
      customer_id: "",
      purchase_order_number: "",
      customer_reference: "",
      place_of_supply_state_code: "",
      gst_applicable: true,
      tax_configuration_id: "",
      override_supply_category: "",
      is_reverse_charge: false,
      lines: [
        {
          lab_test_id: "",
          description: "",
          hsn_sac_code: "",
          quantity: "1",
          unit_rate: "",
          discount_percent: "0",
        },
      ],
    },
  });

  const { fields, append, remove } = useFieldArray({ control: form.control, name: "lines" });
  const watchedCustomerId = form.watch("customer_id");
  const watchedGstApplicable = form.watch("gst_applicable");
  const watchedTaxConfigId = form.watch("tax_configuration_id");
  const watchedSupplyCategory = form.watch("override_supply_category");
  const watchedLines = form.watch("lines");

  const billableQ = useQuery<{ items: BillableItem[]; trigger_mode: string }>({
    queryKey: ["billing-billable-items", watchedCustomerId],
    queryFn: () =>
      api.get("/api/v1/lab/billing/pricing/billable-items", {
        params: { customer_id: watchedCustomerId },
      }),
    enabled: Boolean(watchedCustomerId),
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

  const totals = useMemo(() => {
    let manualSubtotal = 0;
    let manualDiscount = 0;
    for (const l of watchedLines || []) {
      const qty = parseFloat(l.quantity || "0") || 0;
      const rate = parseFloat(l.unit_rate || "0") || 0;
      const discPct = parseFloat(l.discount_percent || "0") || 0;
      const gross = qty * rate;
      const disc = gross * (discPct / 100);
      manualSubtotal += gross;
      manualDiscount += disc;
    }
    const sourceSubtotal = (billableQ.data?.items || [])
      .filter((it) => selectedSources.includes(it.source_id))
      .reduce((acc, it) => acc + (parseFloat(it.estimated_taxable_amount || "0") || 0), 0);

    const subtotal = manualSubtotal + sourceSubtotal;
    const taxable = Math.max(0, subtotal - manualDiscount);
    const estGstRate =
      !watchedGstApplicable ||
      ["EXEMPT", "NIL_RATED", "EXPORT"].includes(watchedSupplyCategory || "")
        ? 0
        : 0.18;
    const gstAmount = taxable * estGstRate;
    const rawGrand = taxable + gstAmount;
    const roundedGrand = Math.round(rawGrand);
    const roundOff = roundedGrand - rawGrand;

    return {
      subtotal,
      discount: manualDiscount,
      taxable,
      gstAmount,
      halfGst: gstAmount / 2,
      roundOff,
      grandTotal: roundedGrand,
    };
  }, [
    watchedLines,
    billableQ.data?.items,
    selectedSources,
    watchedGstApplicable,
    watchedSupplyCategory,
  ]);

  const autofillLinePrice = async (idx: number, testId: string, customerIdVal?: string) => {
    form.setValue(`lines.${idx}.lab_test_id`, testId);
    if (!testId) {
      setLineHints((prev) => {
        const next = { ...prev };
        delete next[idx];
        return next;
      });
      return;
    }
    const test = (testsQ.data || []).find((t) => t.id === testId);
    if (test) {
      form.setValue(
        `lines.${idx}.description`,
        `${test.master_test_name || "Lab Test"}${
          test.master_test_code ? ` (${test.master_test_code})` : ""
        }`
      );
      if (test.sac_code) {
        form.setValue(`lines.${idx}.hsn_sac_code`, test.sac_code);
      }
    }
    const qty = form.getValues(`lines.${idx}.quantity`) || "1";
    try {
      const preview = await api.post<{
        lines: Array<{
          pricing_source: string;
          applied_unit_rate: string;
          discount_percent: string;
          tax_amount: string;
        }>;
      }>("/api/v1/lab/billing/pricing/preview", {
        customer_id: customerIdVal || watchedCustomerId || undefined,
        allow_legacy_rate_fallback: true,
        gst_applicable: watchedGstApplicable,
        override_supply_category: watchedSupplyCategory || undefined,
        lines: [
          {
            lab_test_id: testId,
            quantity: qty,
            override_tax_configuration_id: watchedTaxConfigId || undefined,
          },
        ],
      });
      const first = preview.lines?.[0];
      if (first) {
        form.setValue(`lines.${idx}.unit_rate`, first.applied_unit_rate);
        form.setValue(`lines.${idx}.discount_percent`, first.discount_percent || "0");
        setLineHints((prev) => ({
          ...prev,
          [idx]: `Auto-fetched: ${first.pricing_source}${
            Number(first.discount_percent) > 0 ? ` • ${first.discount_percent}% disc.` : ""
          }`,
        }));
      }
    } catch {
      if (test?.standard_price) {
        form.setValue(`lines.${idx}.unit_rate`, test.standard_price);
      }
    }
  };

  const createDraftMut = useMutation({
    mutationFn: (values: InvoiceFormValues) => {
      const filledLines = values.lines
        .filter((l) => l.description?.trim() && l.unit_rate?.trim())
        .map((l) => ({
          lab_test_id: l.lab_test_id || undefined,
          description: l.description!.trim(),
          hsn_sac_code: l.hsn_sac_code || undefined,
          quantity: l.quantity || "1",
          unit_rate: l.unit_rate!,
          discount_percent: l.discount_percent || "0",
        }));

      if (filledLines.length === 0 && selectedSources.length === 0) {
        throw new Error(
          "Select at least one unbilled test or enter a manual invoice line (description & rate)."
        );
      }

      return api.post<{ id: string; draft_reference: string }>("/api/v1/lab/billing/invoices", {
        customer_id: values.customer_id,
        purchase_order_number: values.purchase_order_number || undefined,
        customer_reference: values.customer_reference || undefined,
        place_of_supply_state_code: values.place_of_supply_state_code || undefined,
        gst_applicable: values.gst_applicable,
        tax_configuration_id: values.gst_applicable
          ? values.tax_configuration_id || undefined
          : undefined,
        override_supply_category: values.gst_applicable
          ? values.override_supply_category || undefined
          : undefined,
        is_reverse_charge: Boolean(values.is_reverse_charge),
        source_ids: selectedSources,
        lines: filledLines,
      });
    },
    onError: (err) =>
      toastError(err instanceof Error ? err.message : "Failed to save draft invoice"),
  });

  const issueMut = useMutation({
    mutationFn: (draftId: string) =>
      api.post<{ id: string; invoice_number: string }>(
        `/api/v1/lab/billing/invoices/${draftId}/issue`,
        {
          idempotency_key: crypto.randomUUID(),
        }
      ),
    onSuccess: (res) => {
      toastSuccess(`Tax Invoice ${res.invoice_number} issued and locked.`);
      router.push(`/lab/billing/invoices/${res.id}`);
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Issuance failed"),
  });

  const saveDraftOnly = form.handleSubmit(async (values) => {
    const draft = await createDraftMut.mutateAsync(values);
    toastSuccess(`Draft ${draft.draft_reference} saved.`);
    router.push(`/lab/billing/invoices/${draft.id}`);
  });

  const prepareAndOpenIssue = form.handleSubmit(async (values) => {
    const draft = await createDraftMut.mutateAsync(values);
    setCreatedDraftId(draft.id);
    setConfirmIssueOpen(true);
  });

  const supplyBadge = !watchedGstApplicable
    ? "WITHOUT GST"
    : watchedSupplyCategory === "INTER_STATE"
      ? "INTER-STATE"
      : watchedSupplyCategory === "EXEMPT" ||
          watchedSupplyCategory === "NIL_RATED" ||
          watchedSupplyCategory === "EXPORT"
        ? watchedSupplyCategory
        : "INTRA-STATE";

  const inputCls =
    "w-full h-9 rounded-lg border border-line-strong bg-surface px-3 text-[13px] text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary disabled:opacity-50";

  return (
    <BillingShell
      title="Create Tax Invoice"
      subtitle="Generate GST-compliant tax invoice against verified test reports or manual testing lines."
      backHref="/lab/billing/invoices"
      backLabel="Invoice Register"
      actions={
        <div className="inline-flex rounded-lg border border-line-strong bg-surface-muted p-0.5 text-xs font-medium">
          <button
            type="button"
            onClick={() => form.setValue("gst_applicable", true)}
            className={`px-3 py-1 rounded-md transition-colors ${
              watchedGstApplicable
                ? "bg-surface text-ink border border-line"
                : "text-ink-muted hover:text-ink"
            }`}
          >
            Bill With GST
          </button>
          <button
            type="button"
            onClick={() => form.setValue("gst_applicable", false)}
            className={`px-3 py-1 rounded-md transition-colors ${
              !watchedGstApplicable
                ? "bg-surface text-ink border border-line"
                : "text-ink-muted hover:text-ink"
            }`}
          >
            Without GST
          </button>
        </div>
      }
    >
      <form className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Column (8 cols): Customer & Line Items */}
        <div className="lg:col-span-8 space-y-4">
          {/* Customer & Tax Setup Card */}
          <div className="rounded-xl border border-line bg-surface p-5 space-y-4">
            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-ink">Customer Account *</label>
              <CustomerSelector
                value={watchedCustomerId}
                onChange={(cid) => {
                  setSelectedSources([]);
                  setCreatedDraftId(null);
                  form.setValue("customer_id", cid, { shouldValidate: true });
                  const currentLines = form.getValues("lines") || [];
                  currentLines.forEach((ln, idx) => {
                    if (ln.lab_test_id) {
                      void autofillLinePrice(idx, ln.lab_test_id, cid);
                    }
                  });
                }}
                required
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-ink">PO No.</label>
                <input
                  {...form.register("purchase_order_number")}
                  placeholder="PO/2026/..."
                  className={`${inputCls} font-mono text-xs`}
                />
              </div>
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-ink">Place of Supply</label>
                <input
                  {...form.register("place_of_supply_state_code")}
                  placeholder="State code override (e.g. 27)"
                  className={inputCls}
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-ink">GST Configuration</label>
                <select
                  {...form.register("tax_configuration_id")}
                  disabled={!watchedGstApplicable}
                  className={inputCls}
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
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-ink">GST Supply Type</label>
                <select
                  {...form.register("override_supply_category")}
                  disabled={!watchedGstApplicable}
                  className={inputCls}
                >
                  <option value="">Auto (CGST+SGST / IGST)</option>
                  <option value="INTRA_STATE">Intra-State (CGST + SGST)</option>
                  <option value="INTER_STATE">Inter-State (IGST)</option>
                  <option value="EXEMPT">Exempt (0%)</option>
                  <option value="NIL_RATED">Nil-Rated (0%)</option>
                  <option value="EXPORT">Export / LUT (0%)</option>
                </select>
              </div>
            </div>

            <label className="inline-flex items-center gap-2 text-xs font-medium text-ink-muted cursor-pointer">
              <input
                type="checkbox"
                disabled={!watchedGstApplicable}
                {...form.register("is_reverse_charge")}
                className="rounded border-line-strong text-primary focus:ring-primary/20"
              />
              <span>Reverse Charge Mechanism (RCM)</span>
            </label>
          </div>

          {/* Optional Billable Inward Items */}
          {watchedCustomerId && (billableQ.data?.items || []).length > 0 && (
            <div className="rounded-xl border border-primary/20 bg-status-info-tint/50 p-4 space-y-2.5">
              <div className="text-xs font-semibold text-ink">
                Unbilled Billable Tests ({billableQ.data?.trigger_mode})
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {billableQ.data?.items.map((item) => {
                  const checked = selectedSources.includes(item.source_id);
                  return (
                    <label
                      key={item.source_id}
                      className={`flex cursor-pointer items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs transition-colors ${
                        checked
                          ? "border-primary bg-surface"
                          : "border-line bg-surface hover:border-line-strong"
                      }`}
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <input
                          type="checkbox"
                          checked={checked}
                          className="rounded border-line-strong text-primary"
                          onChange={(e) => {
                            setSelectedSources((prev) =>
                              e.target.checked
                                ? [...prev, item.source_id]
                                : prev.filter((id) => id !== item.source_id)
                            );
                          }}
                        />
                        <span className="truncate font-medium text-ink">
                          <span className="font-mono text-primary mr-1">
                            {item.inward_number || item.test_code}
                          </span>
                          {item.test_name}
                        </span>
                      </span>
                      <span className="font-mono font-semibold text-ink tabular-nums shrink-0">
                        {formatCurrency(item.estimated_taxable_amount, settings)}
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          {/* Billable Test Line Items Card (Dense Stitch Table Style) */}
          <div className="rounded-xl border border-line bg-surface overflow-hidden">
            <div className="px-5 py-3.5 border-b border-line flex items-center justify-between">
              <h2 className="text-sm font-semibold text-ink">Billable Test Line Items</h2>
              <button
                type="button"
                onClick={() =>
                  append({
                    lab_test_id: "",
                    description: "",
                    hsn_sac_code: "",
                    quantity: "1",
                    unit_rate: "",
                    discount_percent: "0",
                  })
                }
                className="inline-flex items-center gap-1 h-8 px-2.5 rounded-lg border border-line-strong bg-surface text-xs font-medium text-ink hover:bg-surface-muted/60 transition-colors"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Add Line Item</span>
              </button>
            </div>

            <div className="overflow-x-auto">
              <table className="min-w-full text-left border-collapse tabular-nums">
                <thead>
                  <tr className="bg-surface-muted text-ink-muted text-[11px] font-semibold uppercase tracking-[0.03em]">
                    <th className="py-2.5 px-4">Test &amp; Description</th>
                    <th className="py-2.5 px-3 w-24">SAC</th>
                    <th className="py-2.5 px-3 w-20">Qty</th>
                    <th className="py-2.5 px-3 w-28">Rate</th>
                    <th className="py-2.5 px-3 w-20">Disc %</th>
                    <th className="py-2.5 px-3 text-right w-28">Amount</th>
                    <th className="py-2.5 px-2 w-10" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {fields.map((field, idx) => {
                    const rowQty = parseFloat(form.watch(`lines.${idx}.quantity`) || "0") || 0;
                    const rowRate = parseFloat(form.watch(`lines.${idx}.unit_rate`) || "0") || 0;
                    const rowDisc =
                      parseFloat(form.watch(`lines.${idx}.discount_percent`) || "0") || 0;
                    const rowAmt = rowQty * rowRate * (1 - rowDisc / 100);
                    return (
                      <tr key={field.id} className="align-top">
                        <td className="py-3 px-4 space-y-1.5 min-w-[240px]">
                          <select
                            value={form.watch(`lines.${idx}.lab_test_id`) || ""}
                            onChange={(e) => void autofillLinePrice(idx, e.target.value)}
                            className="w-full h-8 rounded-lg border border-line-strong bg-surface px-2 text-xs text-ink focus:outline-none focus:border-primary"
                          >
                            <option value="">Custom line (or pick test)...</option>
                            {(testsQ.data || []).map((t) => (
                              <option key={t.id} value={t.id}>
                                {t.master_test_code ? `${t.master_test_code} — ` : ""}
                                {t.master_test_name || "Lab Test"}
                              </option>
                            ))}
                          </select>
                          <input
                            {...form.register(`lines.${idx}.description`)}
                            placeholder="Testing service description"
                            className="w-full h-8 rounded-lg border border-line bg-surface-subtle px-2.5 text-xs text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:bg-surface"
                          />
                          {lineHints[idx] && (
                            <div className="text-[11px] font-medium text-primary">
                              {lineHints[idx]}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-3">
                          <input
                            {...form.register(`lines.${idx}.hsn_sac_code`)}
                            placeholder="998346"
                            className="w-full h-8 rounded-lg border border-line-strong bg-surface px-2 font-mono text-xs text-ink focus:outline-none focus:border-primary"
                          />
                        </td>
                        <td className="py-3 px-3">
                          <input
                            {...form.register(`lines.${idx}.quantity`)}
                            type="number"
                            step="0.001"
                            className="w-full h-8 rounded-lg border border-line-strong bg-surface px-2 text-xs text-ink focus:outline-none focus:border-primary"
                          />
                        </td>
                        <td className="py-3 px-3">
                          <input
                            {...form.register(`lines.${idx}.unit_rate`)}
                            type="number"
                            step="0.01"
                            placeholder="0.00"
                            className="w-full h-8 rounded-lg border border-line-strong bg-surface px-2 text-xs text-ink focus:outline-none focus:border-primary"
                          />
                        </td>
                        <td className="py-3 px-3">
                          <input
                            {...form.register(`lines.${idx}.discount_percent`)}
                            type="number"
                            step="0.01"
                            className="w-full h-8 rounded-lg border border-line-strong bg-surface px-2 text-xs text-ink focus:outline-none focus:border-primary"
                          />
                        </td>
                        <td className="py-3 px-3 text-right font-mono text-xs font-semibold text-ink pt-4 whitespace-nowrap">
                          {formatCurrency(rowAmt.toFixed(2), settings)}
                        </td>
                        <td className="py-3 px-2 pt-3.5 text-center">
                          <button
                            type="button"
                            disabled={fields.length <= 1}
                            onClick={() => remove(idx)}
                            className="p-1 rounded-md text-ink-subtle hover:text-status-error hover:bg-status-error-tint disabled:opacity-30 transition-colors"
                            aria-label="Remove line"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* Right Column (4 cols): Sticky Tax Summary Panel (Matches Stitch) */}
        <div className="lg:col-span-4 rounded-xl border border-line bg-surface p-5 space-y-4 lg:sticky lg:top-4">
          <div className="flex items-center justify-between gap-2 pb-3 border-b border-line">
            <h2 className="text-sm font-semibold text-ink">Tax Summary</h2>
            <span className="px-2 py-0.5 rounded-md bg-status-info-tint text-primary font-mono text-[10.5px] font-semibold">
              {supplyBadge}
            </span>
          </div>

          <div className="space-y-2.5 text-[13px] tabular-nums">
            <div className="flex items-center justify-between text-ink-muted">
              <span>Subtotal</span>
              <span className="font-mono text-ink">
                {formatCurrency(totals.subtotal.toFixed(2), settings)}
              </span>
            </div>
            <div className="flex items-center justify-between text-ink-muted">
              <span>Discount</span>
              <span className="font-mono text-ink">
                -{formatCurrency(totals.discount.toFixed(2), settings)}
              </span>
            </div>
            {watchedGstApplicable && watchedSupplyCategory === "INTER_STATE" ? (
              <div className="flex items-center justify-between text-ink-muted">
                <span>Est. IGST (18%)</span>
                <span className="font-mono text-ink">
                  {formatCurrency(totals.gstAmount.toFixed(2), settings)}
                </span>
              </div>
            ) : watchedGstApplicable &&
              !["EXEMPT", "NIL_RATED", "EXPORT"].includes(watchedSupplyCategory || "") ? (
              <>
                <div className="flex items-center justify-between text-ink-muted">
                  <span>Est. CGST (9%)</span>
                  <span className="font-mono text-ink">
                    {formatCurrency(totals.halfGst.toFixed(2), settings)}
                  </span>
                </div>
                <div className="flex items-center justify-between text-ink-muted">
                  <span>Est. SGST (9%)</span>
                  <span className="font-mono text-ink">
                    {formatCurrency(totals.halfGst.toFixed(2), settings)}
                  </span>
                </div>
              </>
            ) : null}
            <div className="flex items-center justify-between text-ink-muted">
              <span>Round Off</span>
              <span className="font-mono text-ink">
                {formatCurrency(totals.roundOff.toFixed(2), settings)}
              </span>
            </div>
          </div>

          <div className="pt-3 border-t border-line flex items-baseline justify-between">
            <span className="text-sm font-semibold text-ink">Grand Total</span>
            <span className="text-[22px] font-bold tracking-[-0.02em] text-ink tabular-nums">
              {formatCurrency(totals.grandTotal.toFixed(2), settings)}
            </span>
          </div>

          <div className="space-y-2 pt-1">
            <button
              type="button"
              onClick={() => void prepareAndOpenIssue()}
              disabled={createDraftMut.isPending || issueMut.isPending}
              className="w-full h-10 rounded-lg bg-primary hover:bg-primary-700 text-[13px] font-medium text-white disabled:opacity-50 transition-colors"
            >
              Save &amp; Issue Tax Invoice
            </button>
            <button
              type="button"
              onClick={() => void saveDraftOnly()}
              disabled={createDraftMut.isPending}
              className="w-full h-10 rounded-lg border border-line-strong bg-surface hover:bg-surface-muted/60 text-[13px] font-medium text-ink disabled:opacity-50 transition-colors"
            >
              Save Draft
            </button>
          </div>
          <p className="text-[11px] text-ink-subtle text-center">
            Exact GST split is finalized server-side upon save &amp; issuance.
          </p>
        </div>
      </form>

      <StepUpConfirmModal
        isOpen={confirmIssueOpen}
        onClose={() => setConfirmIssueOpen(false)}
        onConfirm={async () => {
          if (createdDraftId) {
            await issueMut.mutateAsync(createdDraftId);
          }
        }}
        title="Issue Official GST Tax Invoice"
        description="Issuing assigns a gapless financial-year invoice number, freezes tax/pricing snapshots, locks editing permanently, and posts to the customer ledger."
        confirmText="Authorize & Issue Invoice"
        requireReason={false}
      />
    </BillingShell>
  );
}
