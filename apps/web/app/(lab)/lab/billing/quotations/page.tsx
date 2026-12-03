"use client";

import { useState } from "react";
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
  total_payable_amount: string;
  status: string;
  requires_discount_approval: boolean;
}

export default function QuotationManagementPage() {
  const { getWorkflowStates, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [description, setDescription] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [unitRate, setUnitRate] = useState("");
  const [discountPct, setDiscountPct] = useState("0");

  const quotesQ = useQuery<QuotationRow[]>({
    queryKey: ["billing-quotations", statusFilter],
    queryFn: () =>
      api.get<QuotationRow[]>("/api/v1/lab/billing/quotations", {
        params: statusFilter ? { status: statusFilter } : undefined,
      }),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.post<QuotationRow>("/api/v1/lab/billing/quotations", {
        customer_id: customerId,
        lines: [
          {
            description: description.trim(),
            quantity,
            unit_rate: unitRate,
            discount_percent: discountPct || "0",
          },
        ],
      }),
    onSuccess: (q) => {
      toastSuccess(`Quotation ${q.quotation_number} created.`);
      setDescription("");
      setUnitRate("");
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
          className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-6"
        >
          <div className="md:col-span-2">
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Customer
            </label>
            <CustomerSelector value={customerId} onChange={setCustomerId} required />
          </div>
          <div className="md:col-span-2">
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Service / Test Line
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
          <div className="flex items-end gap-2">
            <input
              type="number"
              step="0.01"
              value={discountPct}
              onChange={(e) => setDiscountPct(e.target.value)}
              placeholder="Disc %"
              className="w-20 rounded-xl border border-slate-300 px-2 py-2 text-xs"
            />
            <button
              type="submit"
              disabled={createMut.isPending}
              className="inline-flex flex-1 items-center justify-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Create Quote</span>
            </button>
          </div>
        </form>
      )}

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={quotesQ.data || []} isLoading={quotesQ.isLoading} />
      </div>
    </BillingShell>
  );
}
