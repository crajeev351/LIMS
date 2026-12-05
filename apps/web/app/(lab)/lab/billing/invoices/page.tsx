"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Plus, Zap } from "lucide-react";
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

interface InvoiceListRow {
  id: string;
  invoice_number?: string | null;
  draft_reference: string;
  invoice_date: string;
  due_date: string;
  customer_id: string;
  currency_code: string;
  total_amount: string;
  paid_amount: string;
  outstanding_amount: string;
  status: string;
  derived_payment_status: string;
}

export default function InvoiceRegisterPage() {
  const { getWorkflowStates, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [customerId, setCustomerId] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");

  const autoAssembleMut = useMutation({
    mutationFn: () =>
      api.post<InvoiceListRow[]>(
        `/api/v1/lab/billing/invoices/auto-assemble?auto_issue=true&gst_applicable=true${
          customerId ? `&customer_id=${encodeURIComponent(customerId)}` : ""
        }`,
        {}
      ),
    onSuccess: (created) => {
      toastSuccess(
        created.length > 0
          ? `Auto-generated ${created.length} invoice(s) for unbilled eligible tests.`
          : "No pending unbilled items matched the active billing trigger policy."
      );
      void qc.invalidateQueries({ queryKey: ["billing-invoices-register"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Auto-billing failed"),
  });

  const invoicesQ = useQuery<InvoiceListRow[]>({
    queryKey: ["billing-invoices-register", customerId, statusFilter, search],
    queryFn: () =>
      api.get<InvoiceListRow[]>("/api/v1/lab/billing/invoices", {
        params: {
          customer_id: customerId || undefined,
          status: statusFilter || undefined,
          search: search.trim() || undefined,
        },
      }),
  });

  const states = getWorkflowStates("TAX_INVOICE");

  const columns: Column<InvoiceListRow>[] = [
    {
      key: "invoice_number",
      header: "Invoice / Draft #",
      render: (r) => (
        <Link
          href={`/lab/billing/invoices/${r.id}`}
          className="font-mono font-bold text-blue-700 hover:underline"
        >
          {r.invoice_number || r.draft_reference}
        </Link>
      ),
    },
    { key: "invoice_date", header: "Date", render: (r) => formatDate(r.invoice_date, settings) },
    { key: "due_date", header: "Due", render: (r) => formatDate(r.due_date, settings) },
    {
      key: "total_amount",
      header: "Total",
      align: "right",
      render: (r) => (
        <span className="font-mono font-semibold">
          {formatCurrency(r.total_amount, settings, r.currency_code)}
        </span>
      ),
    },
    {
      key: "outstanding_amount",
      header: "Outstanding",
      align: "right",
      render: (r) => (
        <span className="font-mono font-bold text-slate-900">
          {formatCurrency(r.outstanding_amount, settings, r.currency_code)}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <BillingStatusPill workflowCode="TAX_INVOICE" stateCode={r.status} />,
    },
    {
      key: "actions",
      header: "Preview",
      render: (r) => (
        <Link
          href={`/lab/billing/invoices/${r.id}`}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-700"
        >
          <span>Open</span>
          <ExternalLink className="h-3 w-3" />
        </Link>
      ),
    },
  ];

  return (
    <BillingShell
      title="Tax Invoice Register"
      subtitle="Search, filter, and track GST tax invoices and derived payment balances."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
      actions={
        hasPermission("Billing:create:all") ? (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => autoAssembleMut.mutate()}
              disabled={autoAssembleMut.isPending}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-bold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              <Zap className="h-4 w-4 text-amber-500" />
              <span>{autoAssembleMut.isPending ? "Generating..." : "Auto-Bill Pending Tests"}</span>
            </button>
            <Link
              href="/lab/billing/invoices/new"
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-bold text-white"
            >
              <Plus className="h-4 w-4" />
              <span>New Tax Invoice</span>
            </Link>
          </div>
        ) : undefined
      }
    >
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-3">
        <CustomerSelector value={customerId} onChange={setCustomerId} includeAllOption />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium"
        >
          <option value="">All Workflow States</option>
          {states.map((s) => (
            <option key={s.state_code} value={s.state_code}>
              {s.display_name}
            </option>
          ))}
        </select>
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search invoice # or PO..."
          className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
        />
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={invoicesQ.data || []} isLoading={invoicesQ.isLoading} />
      </div>
    </BillingShell>
  );
}
