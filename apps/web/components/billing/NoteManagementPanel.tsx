"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Send, Trash2 } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  formatCurrency,
  formatDate,
  useBillingMetadata,
  usePermissions,
} from "@/hooks/useBillingMetadata";
import { BillingShell } from "./BillingShell";
import { BillingStatusPill } from "./BillingStatusPill";
import { HtmlPdfPreviewFrame } from "./HtmlPdfPreviewFrame";
import { StepUpConfirmModal } from "./StepUpConfirmModal";

interface FinancialNoteRow {
  id: string;
  credit_note_number?: string | null;
  debit_note_number?: string | null;
  credit_note_date?: string;
  debit_note_date?: string;
  original_invoice_id: string;
  customer_id: string;
  reason_text: string;
  currency_code: string;
  taxable_amount: string;
  tax_amount: string;
  total_amount: string;
  status: string;
  is_locked: boolean;
}

interface InvoiceLookupRow {
  id: string;
  invoice_number?: string | null;
  draft_reference: string;
  currency_code: string;
  total_amount: string;
  is_locked: boolean;
}

interface NoteManagementPanelProps {
  mode?: "CREDIT_NOTE" | "DEBIT_NOTE";
  allowModeSwitch?: boolean;
}

export function NoteManagementPanel({
  mode: initialMode = "CREDIT_NOTE",
  allowModeSwitch = false,
}: NoteManagementPanelProps) {
  const [activeMode, setActiveMode] = useState<"CREDIT_NOTE" | "DEBIT_NOTE">(initialMode);
  const mode = allowModeSwitch ? activeMode : initialMode;
  const isCredit = mode === "CREDIT_NOTE";
  const endpointBase = isCredit
    ? "/api/v1/lab/billing/credit-notes"
    : "/api/v1/lab/billing/debit-notes";
  const title = allowModeSwitch
    ? "Credit & Debit Notes"
    : isCredit
      ? "Credit Note Management"
      : "Debit Note Management";
  const subtitle = isCredit
    ? "Controlled GST credit adjustments linked to issued tax invoices with remaining-balance caps."
    : "Upward GST debit adjustments linked to issued tax invoices.";

  const { metadata, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [selectedNote, setSelectedNote] = useState<FinancialNoteRow | null>(null);
  const [decisionNote, setDecisionNote] = useState<{
    note: FinancialNoteRow;
    decision: "APPROVE" | "REJECT";
  } | null>(null);

  const [invoiceId, setInvoiceId] = useState("");
  const [reasonId, setReasonId] = useState("");
  const [reasonText, setReasonText] = useState("");
  const [lineDesc, setLineDesc] = useState("");
  const [lineRate, setLineRate] = useState("");
  const [submitForApproval, setSubmitForApproval] = useState(true);

  const reasons = metadata?.reasons?.[mode] || [];

  const notesQ = useQuery<FinancialNoteRow[]>({
    queryKey: ["billing-notes", mode],
    queryFn: () => api.get<FinancialNoteRow[]>(endpointBase),
  });

  const invoicesQ = useQuery<InvoiceLookupRow[]>({
    queryKey: ["billing-issued-invoices-lookup"],
    queryFn: () => api.get<InvoiceLookupRow[]>("/api/v1/lab/billing/invoices"),
  });

  const issuedInvoices = (invoicesQ.data || []).filter((i) => i.is_locked);

  const createMut = useMutation({
    mutationFn: () =>
      api.post<FinancialNoteRow>(endpointBase, {
        original_invoice_id: invoiceId,
        reason_id: reasonId || undefined,
        reason_text: reasonText.trim(),
        submit_for_approval: submitForApproval,
        lines: [
          {
            description: lineDesc.trim(),
            quantity: "1.000",
            unit_rate: lineRate.trim(),
          },
        ],
      }),
    onSuccess: (created) => {
      toastSuccess(`${isCredit ? "Credit" : "Debit"} note saved (${created.status}).`);
      setReasonText("");
      setLineDesc("");
      setLineRate("");
      void qc.invalidateQueries({ queryKey: ["billing-notes", mode] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to create note"),
  });

  const submitMut = useMutation({
    mutationFn: (id: string) => api.post(`${endpointBase}/${id}/submit`, {}),
    onSuccess: () => {
      toastSuccess("Submitted for manager authorization.");
      void qc.invalidateQueries({ queryKey: ["billing-notes", mode] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Submit failed"),
  });

  const decideMut = useMutation({
    mutationFn: ({ id, decision, reason }: { id: string; decision: string; reason: string }) =>
      api.post(`${endpointBase}/${id}/decide`, { decision, reason }),
    onSuccess: () => {
      toastSuccess("Authorization decision applied.");
      void qc.invalidateQueries({ queryKey: ["billing-notes", mode] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Decision failed"),
  });

  const deleteDraftMut = useMutation({
    mutationFn: (id: string) => api.delete(`${endpointBase}/${id}`),
    onSuccess: () => {
      toastSuccess("Draft note deleted.");
      void qc.invalidateQueries({ queryKey: ["billing-notes", mode] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Delete failed"),
  });

  const columns: Column<FinancialNoteRow>[] = [
    {
      key: "number",
      header: "Note Number",
      render: (r) => (
        <span className="font-mono text-xs font-bold text-slate-900">
          {r.credit_note_number || r.debit_note_number || `DRAFT-${r.id.slice(0, 8)}`}
        </span>
      ),
    },
    {
      key: "date",
      header: "Date",
      render: (r) => formatDate(r.credit_note_date || r.debit_note_date, settings),
    },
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
      key: "status",
      header: "Status",
      render: (r) => <BillingStatusPill workflowCode={mode} stateCode={r.status} />,
    },
    {
      key: "actions",
      header: "Actions",
      render: (r) => (
        <div className="flex flex-wrap items-center gap-1.5">
          {!r.is_locked && r.status === "DRAFT" && hasPermission("Billing:create:all") && (
            <>
              <button
                type="button"
                onClick={() => submitMut.mutate(r.id)}
                className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700"
              >
                <Send className="h-3 w-3" />
                <span>Submit</span>
              </button>
              {hasPermission("Billing:edit:all") && (
                <button
                  type="button"
                  onClick={() => deleteDraftMut.mutate(r.id)}
                  disabled={deleteDraftMut.isPending}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-semibold text-rose-700"
                >
                  <Trash2 className="h-3 w-3" />
                  <span>Delete</span>
                </button>
              )}
            </>
          )}
          {r.status === "PENDING_APPROVAL" && hasPermission("Billing:approve:all") && (
            <>
              <button
                type="button"
                onClick={() => setDecisionNote({ note: r, decision: "APPROVE" })}
                className="rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Approve
              </button>
              <button
                type="button"
                onClick={() => setDecisionNote({ note: r, decision: "REJECT" })}
                className="rounded-lg bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Reject
              </button>
            </>
          )}
          {r.is_locked && (
            <button
              type="button"
              onClick={() => setSelectedNote(r)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700"
            >
              Preview PDF
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <BillingShell
      title={title}
      subtitle={subtitle}
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
      actions={
        allowModeSwitch ? (
          <div className="inline-flex overflow-hidden rounded-xl border border-slate-300 bg-white text-xs font-semibold shadow-xs">
            <button
              type="button"
              onClick={() => {
                setActiveMode("CREDIT_NOTE");
                setSelectedNote(null);
              }}
              className={`px-3.5 py-2 ${
                isCredit ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-50"
              }`}
            >
              Credit Notes
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveMode("DEBIT_NOTE");
                setSelectedNote(null);
              }}
              className={`px-3.5 py-2 ${
                !isCredit ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-50"
              }`}
            >
              Debit Notes
            </button>
          </div>
        ) : undefined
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
              Original Issued Invoice
            </label>
            <select
              value={invoiceId}
              onChange={(e) => setInvoiceId(e.target.value)}
              required
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              <option value="">Select issued invoice...</option>
              {issuedInvoices.map((inv) => (
                <option key={inv.id} value={inv.id}>
                  {inv.invoice_number || inv.draft_reference} (
                  {formatCurrency(inv.total_amount, settings, inv.currency_code)})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Reason Catalogue
            </label>
            <select
              value={reasonId}
              onChange={(e) => {
                setReasonId(e.target.value);
                const found = reasons.find((r) => r.id === e.target.value);
                if (found && !reasonText) setReasonText(found.title);
              }}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              <option value="">Custom reason</option>
              {reasons.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.code} — {r.title}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Line Description
            </label>
            <input
              type="text"
              value={lineDesc}
              onChange={(e) => setLineDesc(e.target.value)}
              required
              placeholder="Adjustment description"
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Adjustment Base Amount
            </label>
            <input
              type="number"
              step="0.01"
              min="0.01"
              value={lineRate}
              onChange={(e) => setLineRate(e.target.value)}
              required
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            />
          </div>
          <div className="flex flex-col justify-end gap-2">
            <label className="inline-flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={submitForApproval}
                onChange={(e) => setSubmitForApproval(e.target.checked)}
              />
              <span>Submit immediately</span>
            </label>
            <button
              type="submit"
              disabled={createMut.isPending}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Create Note</span>
            </button>
          </div>
          <div className="md:col-span-6">
            <input
              type="text"
              value={reasonText}
              onChange={(e) => setReasonText(e.target.value)}
              required
              placeholder="Detailed audit reason for adjustment..."
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            />
          </div>
        </form>
      )}

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={notesQ.data || []} isLoading={notesQ.isLoading} />
      </div>

      {selectedNote && (
        <HtmlPdfPreviewFrame
          title={`${isCredit ? "Credit" : "Debit"} Note Preview`}
          pdfPath={`${endpointBase}/${selectedNote.id}/pdf`}
        />
      )}

      <StepUpConfirmModal
        isOpen={Boolean(decisionNote)}
        onClose={() => setDecisionNote(null)}
        onConfirm={async ({ reason }) => {
          if (!decisionNote) return;
          await decideMut.mutateAsync({
            id: decisionNote.note.id,
            decision: decisionNote.decision,
            reason: reason || "Authorized",
          });
        }}
        title={`${decisionNote?.decision === "APPROVE" ? "Approve" : "Reject"} ${
          isCredit ? "Credit Note" : "Debit Note"
        }`}
        description="Approving issues a gapless GST adjustment note and posts an immutable ledger entry."
        variant={decisionNote?.decision === "REJECT" ? "danger" : "primary"}
      />
    </BillingShell>
  );
}
