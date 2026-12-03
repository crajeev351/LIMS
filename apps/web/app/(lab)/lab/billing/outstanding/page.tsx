"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, CheckCircle2, Plus } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import {
  formatCurrency,
  formatDate,
  resolveColorClasses,
  useBillingMetadata,
  usePermissions,
} from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { CustomerSelector } from "@/components/billing/CustomerSelector";

interface CustomerAgeingData {
  customer_id: string;
  customer_name: string;
  currency_code: string;
  as_of_date: string;
  total_outstanding_invoices: string;
  total_overdue: string;
  total_not_due: string;
  buckets: Array<{
    bucket_code: string;
    label: string;
    color_code: string;
    invoice_count: number;
    amount: string;
  }>;
  overdue_invoices: Array<{
    invoice_id: string;
    invoice_number: string;
    due_date: string;
    days_overdue: number;
    bucket_label?: string | null;
    outstanding_amount: string;
  }>;
  latest_collection_status_code?: string | null;
}

interface CollectionNoteRow {
  id: string;
  collection_status_code: string;
  collection_status_label?: string | null;
  commitment_date?: string | null;
  note_text: string;
  created_at: string;
}

export default function OutstandingManagementPage() {
  const { metadata, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [customerId, setCustomerId] = useState("");
  const [statusCode, setStatusCode] = useState("");
  const [commitmentDate, setCommitmentDate] = useState("");
  const [noteText, setNoteText] = useState("");
  const [reminderEmail, setReminderEmail] = useState("");

  const ageingQ = useQuery<CustomerAgeingData>({
    queryKey: ["billing-customer-ageing", customerId],
    queryFn: () =>
      api.get<CustomerAgeingData>(`/api/v1/lab/billing/ledger/customers/${customerId}/ageing`),
    enabled: Boolean(customerId),
  });

  const notesQ = useQuery<CollectionNoteRow[]>({
    queryKey: ["billing-collection-notes", customerId],
    queryFn: () =>
      api.get<CollectionNoteRow[]>(
        `/api/v1/lab/billing/ledger/customers/${customerId}/collection-notes`
      ),
    enabled: Boolean(customerId),
  });

  const reconQ = useQuery<{ all_reconciled: boolean; total_customers_checked: number }>({
    queryKey: ["billing-ledger-reconciliation"],
    queryFn: () => api.get("/api/v1/lab/billing/ledger/reconciliation"),
  });

  const addNoteMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/ledger/collection-notes", {
        customer_id: customerId,
        collection_status_code: statusCode || metadata?.collection_statuses?.[0]?.code || "",
        commitment_date: commitmentDate || undefined,
        note_text: noteText.trim(),
      }),
    onSuccess: () => {
      toastSuccess("Collection follow-up note saved.");
      setNoteText("");
      void qc.invalidateQueries({ queryKey: ["billing-collection-notes", customerId] });
      void qc.invalidateQueries({ queryKey: ["billing-customer-ageing", customerId] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to save note"),
  });

  const sendReminderMut = useMutation({
    mutationFn: () =>
      api.post(`/api/v1/lab/billing/ledger/customers/${customerId}/send-reminder`, {
        recipient_email: reminderEmail.trim(),
      }),
    onSuccess: () => toastSuccess("Overdue payment reminder dispatched (balances unchanged)."),
    onError: (err) => toastError(err instanceof Error ? err.message : "Reminder dispatch failed"),
  });

  const ageing = ageingQ.data;
  const statuses = metadata?.collection_statuses || [];

  return (
    <BillingShell
      title="Outstanding & Collections"
      subtitle="Configurable ageing buckets, internal follow-up log, and read-only overdue reminders."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
      actions={
        reconQ.data && (
          <div className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800">
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span>
              Ledger Reconciled: {reconQ.data.all_reconciled ? "100% Match" : "Mismatch Detected"} (
              {reconQ.data.total_customers_checked})
            </span>
          </div>
        )
      }
    >
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <CustomerSelector value={customerId} onChange={setCustomerId} />
      </div>

      {ageing && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-[11px] font-bold uppercase text-slate-500">
                Total Open Invoices
              </div>
              <div className="mt-1 font-mono text-xl font-bold">
                {formatCurrency(ageing.total_outstanding_invoices, settings, ageing.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-[11px] font-bold uppercase text-slate-500">Total Overdue</div>
              <div className="mt-1 font-mono text-xl font-bold text-rose-700">
                {formatCurrency(ageing.total_overdue, settings, ageing.currency_code)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-[11px] font-bold uppercase text-slate-500">Not Yet Due</div>
              <div className="mt-1 font-mono text-xl font-bold text-emerald-700">
                {formatCurrency(ageing.total_not_due, settings, ageing.currency_code)}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {ageing.buckets.map((b) => {
              const colors = resolveColorClasses(b.color_code);
              return (
                <div
                  key={b.bucket_code}
                  className={`rounded-xl border p-3 text-xs ${colors.bg} ${colors.border}`}
                >
                  <div className={`font-bold ${colors.text}`}>{b.label}</div>
                  <div className={`mt-1 font-mono text-base font-bold ${colors.text}`}>
                    {formatCurrency(b.amount, settings, ageing.currency_code)}
                  </div>
                  <div className="text-[10px] text-slate-500">{b.invoice_count} invoice(s)</div>
                </div>
              );
            })}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* Internal Follow-Up Notes */}
            <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="text-sm font-bold text-slate-900">
                Collection Follow-Up Notes (Internal Only)
              </h2>
              {hasPermission("Billing:edit:all") && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    addNoteMut.mutate();
                  }}
                  className="space-y-2"
                >
                  <div className="grid grid-cols-2 gap-2">
                    <select
                      value={statusCode || statuses[0]?.code || ""}
                      onChange={(e) => setStatusCode(e.target.value)}
                      className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
                    >
                      {statuses.map((s) => (
                        <option key={s.code} value={s.code}>
                          {s.display_name}
                        </option>
                      ))}
                    </select>
                    <input
                      type="date"
                      value={commitmentDate}
                      onChange={(e) => setCommitmentDate(e.target.value)}
                      className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                  <textarea
                    rows={2}
                    value={noteText}
                    onChange={(e) => setNoteText(e.target.value)}
                    required
                    placeholder="Record call / commitment notes..."
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Log Follow-Up</span>
                  </button>
                </form>
              )}

              <div className="space-y-2 pt-2">
                {(notesQ.data || []).map((n) => (
                  <div
                    key={n.id}
                    className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between font-semibold text-slate-800">
                      <span>{n.collection_status_label || n.collection_status_code}</span>
                      <span className="text-[10px] text-slate-500">
                        {formatDate(n.created_at, settings, true)}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-600">{n.note_text}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* Send Overdue Reminder */}
            <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="text-sm font-bold text-slate-900">
                Overdue Invoices &amp; Reminder Dispatch
              </h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  sendReminderMut.mutate();
                }}
                className="flex flex-wrap gap-2"
              >
                <input
                  type="email"
                  value={reminderEmail}
                  onChange={(e) => setReminderEmail(e.target.value)}
                  required
                  placeholder="Customer email for reminder"
                  className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs"
                />
                <button
                  type="submit"
                  disabled={sendReminderMut.isPending}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white"
                >
                  <BellRing className="h-3.5 w-3.5" />
                  <span>Send Overdue Reminder</span>
                </button>
              </form>
              <div className="space-y-2">
                {ageing.overdue_invoices.map((inv) => (
                  <div
                    key={inv.invoice_id}
                    className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-mono font-bold">{inv.invoice_number}</span>
                      <span className="ml-2 text-rose-600">{inv.days_overdue}d overdue</span>
                    </div>
                    <span className="font-mono font-bold">
                      {formatCurrency(inv.outstanding_amount, settings, ageing.currency_code)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </BillingShell>
  );
}
