"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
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
import { StepUpConfirmModal } from "@/components/billing/StepUpConfirmModal";

interface ExpenseRow {
  id: string;
  expense_number: string;
  expense_date: string;
  vendor_name?: string | null;
  category_name?: string | null;
  description: string;
  amount: string;
  tax_amount: string;
  total_amount: string;
  status: string;
}

interface VendorOption {
  id: string;
  name: string;
}

interface ExpenseSummary {
  currency_code: string;
  approved_count: number;
  pending_count: number;
  total_approved_amount: string;
  scope_boundary_note: string;
}

export default function ExpenseManagementPage() {
  const { metadata, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [categoryId, setCategoryId] = useState("");
  const [vendorId, setVendorId] = useState("");
  const [description, setDescription] = useState("");
  const [amount, setAmount] = useState("");
  const [taxAmount, setTaxAmount] = useState("0.00");
  const [attachmentKey, setAttachmentKey] = useState("");
  const [submitNow, setSubmitNow] = useState(true);
  const [decisionExp, setDecisionExp] = useState<{
    exp: ExpenseRow;
    decision: "APPROVE" | "REJECT";
  } | null>(null);

  const expensesQ = useQuery<ExpenseRow[]>({
    queryKey: ["billing-expenses"],
    queryFn: () => api.get<ExpenseRow[]>("/api/v1/lab/billing/expenses"),
  });

  const summaryQ = useQuery<ExpenseSummary>({
    queryKey: ["billing-expenses-summary"],
    queryFn: () => api.get<ExpenseSummary>("/api/v1/lab/billing/expenses/summary"),
  });

  const vendorsQ = useQuery<VendorOption[]>({
    queryKey: ["billing-vendors-lookup"],
    queryFn: () => api.get<VendorOption[]>("/api/v1/lab/billing/expenses/vendors"),
  });

  const categories = metadata?.expense_categories || [];
  const effCatId = categoryId || categories[0]?.id || "";
  const selectedCat = categories.find((c) => c.id === effCatId);

  const createMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/expenses", {
        expense_category_id: effCatId,
        vendor_id: vendorId || undefined,
        description: description.trim(),
        amount,
        tax_amount: taxAmount || "0.00",
        payment_method_code: metadata?.payment_methods?.[0]?.code || "CASH",
        bill_attachment_key: attachmentKey.trim() || undefined,
        submit: submitNow,
      }),
    onSuccess: () => {
      toastSuccess(submitNow ? "Expense submitted." : "Expense saved as draft.");
      setDescription("");
      setAmount("");
      setAttachmentKey("");
      void qc.invalidateQueries({ queryKey: ["billing-expenses"] });
      void qc.invalidateQueries({ queryKey: ["billing-expenses-summary"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to save expense"),
  });

  const deleteDraftMut = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/lab/billing/expenses/${id}`),
    onSuccess: () => {
      toastSuccess("Draft expense deleted.");
      void qc.invalidateQueries({ queryKey: ["billing-expenses"] });
      void qc.invalidateQueries({ queryKey: ["billing-expenses-summary"] });
    },
    onError: (err) =>
      toastError(err instanceof Error ? err.message : "Failed to delete draft expense"),
  });

  const decideMut = useMutation({
    mutationFn: ({ id, decision, reason }: { id: string; decision: string; reason: string }) =>
      api.post(`/api/v1/lab/billing/expenses/${id}/decide`, { decision, reason }),
    onSuccess: () => {
      toastSuccess("Expense decision recorded.");
      void qc.invalidateQueries({ queryKey: ["billing-expenses"] });
      void qc.invalidateQueries({ queryKey: ["billing-expenses-summary"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Decision failed"),
  });

  const columns: Column<ExpenseRow>[] = [
    {
      key: "expense_number",
      header: "Expense #",
      render: (r) => <span className="font-mono font-bold">{r.expense_number}</span>,
    },
    { key: "expense_date", header: "Date", render: (r) => formatDate(r.expense_date, settings) },
    { key: "category_name", header: "Category" },
    { key: "vendor_name", header: "Vendor", render: (r) => r.vendor_name || "—" },
    {
      key: "total_amount",
      header: "Total",
      align: "right",
      render: (r) => (
        <span className="font-mono font-bold">{formatCurrency(r.total_amount, settings)}</span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <BillingStatusPill workflowCode="EXPENSE" stateCode={r.status} />,
    },
    {
      key: "actions",
      header: "Actions",
      render: (r) => (
        <div className="flex flex-wrap items-center gap-1.5">
          {r.status === "PENDING_APPROVAL" && hasPermission("Billing:approve:all") && (
            <>
              <button
                type="button"
                onClick={() => setDecisionExp({ exp: r, decision: "APPROVE" })}
                className="rounded-lg bg-status-success px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Approve
              </button>
              <button
                type="button"
                onClick={() => setDecisionExp({ exp: r, decision: "REJECT" })}
                className="rounded-lg bg-status-error px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Reject
              </button>
            </>
          )}
          {r.status === "DRAFT" && hasPermission("Billing:edit:all") && (
            <button
              type="button"
              onClick={() => deleteDraftMut.mutate(r.id)}
              disabled={deleteDraftMut.isPending}
              className="inline-flex items-center gap-1 rounded-lg border border-status-error/25 bg-status-error-tint px-2 py-1 text-[11px] font-semibold text-status-error-ink"
            >
              <Trash2 className="h-3 w-3" />
              <span>Delete</span>
            </button>
          )}
          {!(r.status === "PENDING_APPROVAL" && hasPermission("Billing:approve:all")) &&
            !(r.status === "DRAFT" && hasPermission("Billing:edit:all")) &&
            "—"}
        </div>
      ),
    },
  ];

  return (
    <BillingShell
      title="Operational Expenses"
      subtitle={
        summaryQ.data?.scope_boundary_note ||
        "Basic laboratory spend visibility and approval threshold routing."
      }
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
    >
      {summaryQ.data && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-line bg-white p-3">
            <div className="text-[11px] font-bold uppercase text-ink-muted">Approved Spend</div>
            <div className="mt-1 font-mono text-xl font-bold">
              {formatCurrency(
                summaryQ.data.total_approved_amount,
                settings,
                summaryQ.data.currency_code
              )}
            </div>
          </div>
          <div className="rounded-xl border border-line bg-white p-3">
            <div className="text-[11px] font-bold uppercase text-ink-muted">Approved Count</div>
            <div className="mt-1 text-xl font-bold text-status-success-ink">
              {summaryQ.data.approved_count}
            </div>
          </div>
          <div className="rounded-xl border border-line bg-white p-3">
            <div className="text-[11px] font-bold uppercase text-ink-muted">Pending Approval</div>
            <div className="mt-1 text-xl font-bold text-status-warning-ink">
              {summaryQ.data.pending_count}
            </div>
          </div>
        </div>
      )}

      {hasPermission("Billing:create:all") && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="grid grid-cols-1 gap-3 rounded-2xl border border-line bg-white p-4 md:grid-cols-6"
        >
          <select
            value={effCatId}
            onChange={(e) => setCategoryId(e.target.value)}
            required
            className="rounded-xl border border-line-strong bg-white px-3 py-2 text-xs"
          >
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <select
            value={vendorId}
            onChange={(e) => setVendorId(e.target.value)}
            className="rounded-xl border border-line-strong bg-white px-3 py-2 text-xs"
          >
            <option value="">Optional Vendor</option>
            {(vendorsQ.data || []).map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            required
            placeholder="Expense description"
            className="rounded-xl border border-line-strong px-3 py-2 text-xs"
          />
          <div className="flex gap-1.5">
            <input
              type="number"
              step="0.01"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required
              placeholder="Base"
              className="w-1/2 rounded-xl border border-line-strong px-2 py-2 text-xs"
            />
            <input
              type="number"
              step="0.01"
              value={taxAmount}
              onChange={(e) => setTaxAmount(e.target.value)}
              placeholder="Tax"
              className="w-1/2 rounded-xl border border-line-strong px-2 py-2 text-xs"
            />
          </div>
          <input
            type="text"
            value={attachmentKey}
            onChange={(e) => setAttachmentKey(e.target.value)}
            required={Boolean(selectedCat?.requires_attachment)}
            placeholder={selectedCat?.requires_attachment ? "Attachment Key *" : "Attachment Key"}
            className="rounded-xl border border-line-strong px-3 py-2 text-xs"
          />
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-[11px] text-ink-muted">
              <input
                type="checkbox"
                checked={submitNow}
                onChange={(e) => setSubmitNow(e.target.checked)}
              />
              <span>Submit</span>
            </label>
            <button
              type="submit"
              disabled={createMut.isPending}
              className="inline-flex flex-1 items-center justify-center gap-1 rounded-xl bg-ink px-3 py-2 text-xs font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>{submitNow ? "Submit" : "Save Draft"}</span>
            </button>
          </div>
        </form>
      )}

      <div className="rounded-2xl border border-line bg-white p-4">
        <DataTable columns={columns} data={expensesQ.data || []} isLoading={expensesQ.isLoading} />
      </div>

      <StepUpConfirmModal
        isOpen={Boolean(decisionExp)}
        onClose={() => setDecisionExp(null)}
        onConfirm={async ({ reason }) => {
          if (!decisionExp) return;
          await decideMut.mutateAsync({
            id: decisionExp.exp.id,
            decision: decisionExp.decision,
            reason: reason || "Authorized",
          });
        }}
        title={`${decisionExp?.decision === "APPROVE" ? "Approve" : "Reject"} Operational Expense`}
        description="Authorize laboratory spend approval decision."
        variant={decisionExp?.decision === "REJECT" ? "danger" : "primary"}
      />
    </BillingShell>
  );
}
