"use client";

import { useState } from "react";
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
  description: z.string().min(1, "Description required"),
  hsn_sac_code: z.string().optional(),
  quantity: z.string().min(1),
  unit_rate: z.string().min(1),
  discount_percent: z.string().optional(),
});

const invoiceFormSchema = z.object({
  customer_id: z.string().uuid("Select a valid customer"),
  purchase_order_number: z.string().optional(),
  customer_reference: z.string().optional(),
  place_of_supply_state_code: z.string().optional(),
  is_reverse_charge: z.boolean().optional(),
  lines: z.array(invoiceLineSchema).min(1),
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

export default function TaxInvoiceCreationPage() {
  const router = useRouter();
  const { settings } = useBillingMetadata();
  const { success: toastSuccess, error: toastError } = useToast();

  const [selectedSources, setSelectedSources] = useState<string[]>([]);
  const [confirmIssueOpen, setConfirmIssueOpen] = useState(false);
  const [createdDraftId, setCreatedDraftId] = useState<string | null>(null);

  const form = useForm<InvoiceFormValues>({
    resolver: zodResolver(invoiceFormSchema),
    defaultValues: {
      customer_id: "",
      purchase_order_number: "",
      customer_reference: "",
      place_of_supply_state_code: "",
      is_reverse_charge: false,
      lines: [
        { description: "", hsn_sac_code: "", quantity: "1", unit_rate: "", discount_percent: "0" },
      ],
    },
  });

  const { fields, append, remove } = useFieldArray({ control: form.control, name: "lines" });
  const watchedCustomerId = form.watch("customer_id");

  const billableQ = useQuery<{ items: BillableItem[]; trigger_mode: string }>({
    queryKey: ["billing-billable-items", watchedCustomerId],
    queryFn: () =>
      api.get("/api/v1/lab/billing/pricing/billable-items", {
        params: { customer_id: watchedCustomerId },
      }),
    enabled: Boolean(watchedCustomerId),
  });

  const createDraftMut = useMutation({
    mutationFn: (values: InvoiceFormValues) =>
      api.post<{ id: string; draft_reference: string }>("/api/v1/lab/billing/invoices/draft", {
        customer_id: values.customer_id,
        purchase_order_number: values.purchase_order_number || undefined,
        customer_reference: values.customer_reference || undefined,
        place_of_supply_state_code: values.place_of_supply_state_code || undefined,
        is_reverse_charge: Boolean(values.is_reverse_charge),
        source_ids: selectedSources,
        lines: values.lines.map((l) => ({
          description: l.description,
          hsn_sac_code: l.hsn_sac_code || undefined,
          quantity: l.quantity,
          unit_rate: l.unit_rate,
          discount_percent: l.discount_percent || "0",
        })),
      }),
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

  return (
    <BillingShell
      title="Create Tax Invoice"
      subtitle="Assemble draft GST invoice from billable inward tests or manual testing lines."
      backHref="/lab/billing/invoices"
      backLabel="Invoice Register"
    >
      <form className="space-y-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
          <div className="md:col-span-2">
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Customer *
            </label>
            <CustomerSelector
              value={watchedCustomerId}
              onChange={(cid) => form.setValue("customer_id", cid, { shouldValidate: true })}
              required
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              PO Number
            </label>
            <input
              {...form.register("purchase_order_number")}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Place of Supply State
            </label>
            <input
              {...form.register("place_of_supply_state_code")}
              placeholder="State code override"
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
        </div>

        {/* Optional Billable Inward Items */}
        {watchedCustomerId && (billableQ.data?.items || []).length > 0 && (
          <div className="space-y-2 rounded-xl border border-blue-200 bg-blue-50/40 p-4">
            <div className="text-xs font-bold text-slate-900">
              Unbilled Billable Tests ({billableQ.data?.trigger_mode})
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {billableQ.data?.items.map((item) => {
                const checked = selectedSources.includes(item.source_id);
                return (
                  <label
                    key={item.source_id}
                    className="flex cursor-pointer items-center justify-between rounded-lg border border-blue-200 bg-white px-3 py-2 text-xs"
                  >
                    <span className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) => {
                          setSelectedSources((prev) =>
                            e.target.checked
                              ? [...prev, item.source_id]
                              : prev.filter((id) => id !== item.source_id)
                          );
                        }}
                      />
                      <span>
                        {item.inward_number || item.test_code} — {item.test_name}
                      </span>
                    </span>
                    <span className="font-mono font-semibold">
                      {formatCurrency(item.estimated_taxable_amount, settings)}
                    </span>
                  </label>
                );
              })}
            </div>
          </div>
        )}

        {/* Invoice Lines */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-bold uppercase text-slate-600">Invoice Lines</h2>
            <button
              type="button"
              onClick={() =>
                append({
                  description: "",
                  hsn_sac_code: "",
                  quantity: "1",
                  unit_rate: "",
                  discount_percent: "0",
                })
              }
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add Line</span>
            </button>
          </div>
          {fields.map((field, idx) => (
            <div
              key={field.id}
              className="grid grid-cols-1 gap-2 rounded-xl border border-slate-200 bg-slate-50 p-3 md:grid-cols-12"
            >
              <input
                {...form.register(`lines.${idx}.description`)}
                placeholder="Testing service description"
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs md:col-span-5"
              />
              <input
                {...form.register(`lines.${idx}.hsn_sac_code`)}
                placeholder="SAC/HSN"
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs md:col-span-2"
              />
              <input
                {...form.register(`lines.${idx}.quantity`)}
                type="number"
                step="0.001"
                placeholder="Qty"
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs md:col-span-1"
              />
              <input
                {...form.register(`lines.${idx}.unit_rate`)}
                type="number"
                step="0.01"
                placeholder="Unit Rate"
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs md:col-span-2"
              />
              <input
                {...form.register(`lines.${idx}.discount_percent`)}
                type="number"
                step="0.01"
                placeholder="Disc %"
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs md:col-span-1"
              />
              <button
                type="button"
                disabled={fields.length <= 1}
                onClick={() => remove(idx)}
                className="inline-flex items-center justify-center rounded-lg border border-slate-200 bg-white p-1.5 text-rose-600 disabled:opacity-40"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-3 border-t border-slate-200 pt-4">
          <button
            type="button"
            onClick={() => void saveDraftOnly()}
            disabled={createDraftMut.isPending}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50"
          >
            Save Draft Only
          </button>
          <button
            type="button"
            onClick={() => void prepareAndOpenIssue()}
            disabled={createDraftMut.isPending || issueMut.isPending}
            className="rounded-xl bg-blue-600 px-5 py-2 text-xs font-bold text-white hover:bg-blue-700"
          >
            Save &amp; Issue Tax Invoice
          </button>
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
