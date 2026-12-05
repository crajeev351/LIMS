"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CreditCard } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { formatCurrency, useBillingMetadata } from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { CustomerSelector } from "@/components/billing/CustomerSelector";

interface OpenInvoiceOption {
  id: string;
  invoice_number?: string | null;
  draft_reference: string;
  currency_code: string;
  outstanding_amount: string;
  is_locked: boolean;
}

export default function PaymentEntryPage() {
  return (
    <Suspense
      fallback={
        <div className="p-8 text-center text-xs text-slate-500">Loading payment form...</div>
      }
    >
      <PaymentEntryContent />
    </Suspense>
  );
}

function PaymentEntryContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { metadata, settings } = useBillingMetadata();
  const { success: toastSuccess, error: toastError } = useToast();

  const [customerId, setCustomerId] = useState(searchParams.get("customerId") || "");
  const [primaryInvoiceId, setPrimaryInvoiceId] = useState(searchParams.get("invoiceId") || "");
  const [amount, setAmount] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("");
  const [paymentRef, setPaymentRef] = useState("");
  const [bankName, setBankName] = useState("");
  const [chequeNumber, setChequeNumber] = useState("");
  const [chequeDate, setChequeDate] = useState("");
  const [isAdvance, setIsAdvance] = useState(false);
  const [autoFifo, setAutoFifo] = useState(true);
  const [remarks, setRemarks] = useState("");

  const methods = metadata?.payment_methods || [];
  const selectedMethodObj = methods.find((m) => m.code === (paymentMethod || methods[0]?.code));
  const effMethodCode = selectedMethodObj?.code || "";

  const openInvsQ = useQuery<OpenInvoiceOption[]>({
    queryKey: ["payment-open-invoices", customerId],
    queryFn: () =>
      api.get<OpenInvoiceOption[]>("/api/v1/lab/billing/invoices", {
        params: { customer_id: customerId },
      }),
    enabled: Boolean(customerId),
  });

  const openInvoices = (openInvsQ.data || []).filter(
    (inv) => inv.is_locked && Number(inv.outstanding_amount) > 0
  );

  // Auto-fill amount when arriving via ?invoiceId=... or selecting an invoice
  useEffect(() => {
    if (!primaryInvoiceId || isAdvance || amount) return;
    const match = openInvoices.find((inv) => inv.id === primaryInvoiceId);
    if (match) {
      setAmount(String(Number(match.outstanding_amount)));
    }
  }, [primaryInvoiceId, isAdvance, amount, openInvoices]);

  const submitMut = useMutation({
    mutationFn: () =>
      api.post<{ id: string; status: string }>("/api/v1/lab/billing/payments", {
        customer_id: customerId,
        primary_invoice_id: !isAdvance && primaryInvoiceId ? primaryInvoiceId : undefined,
        amount,
        payment_method_code: effMethodCode,
        payment_reference: paymentRef.trim() || undefined,
        bank_details_json: selectedMethodObj?.requires_bank_details
          ? { bank_name: bankName.trim() }
          : undefined,
        cheque_number: selectedMethodObj?.requires_cheque_details ? chequeNumber.trim() : undefined,
        cheque_date:
          selectedMethodObj?.requires_cheque_details && chequeDate ? chequeDate : undefined,
        is_advance: isAdvance,
        auto_allocate_fifo: !isAdvance && (autoFifo || Boolean(primaryInvoiceId)),
        allocations: [],
        remarks: remarks.trim() || undefined,
        idempotency_key: crypto.randomUUID(),
      }),
    onSuccess: (res) => {
      toastSuccess(`Payment recorded (status: ${res.status}).`);
      router.push(
        res.status === "VERIFIED"
          ? "/lab/billing/payments/receipts"
          : "/lab/billing/payments/verification"
      );
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Payment recording failed"),
  });

  return (
    <BillingShell
      title="Record Customer Payment"
      subtitle="Multi-method payment capture, duplicate reference detection, and FIFO/manual invoice allocation."
      backHref="/lab/billing/payments/verification"
      backLabel="Payment Verification"
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submitMut.mutate();
        }}
        className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
      >
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <div>
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Customer *
            </label>
            <CustomerSelector
              value={customerId}
              onChange={(cid) => {
                setCustomerId(cid);
                setPrimaryInvoiceId("");
                setAmount("");
              }}
              required
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Payment Method *
            </label>
            <select
              value={effMethodCode}
              onChange={(e) => setPaymentMethod(e.target.value)}
              required
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium"
            >
              {methods.map((m) => (
                <option key={m.code} value={m.code}>
                  {m.display_name} ({m.code})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
              Amount *
            </label>
            <input
              type="number"
              step="0.01"
              min="0.01"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs font-mono"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {(selectedMethodObj?.requires_reference ?? true) && (
            <div>
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                Payment Reference {selectedMethodObj?.requires_reference ? "*" : ""}
              </label>
              <input
                type="text"
                value={paymentRef}
                onChange={(e) => setPaymentRef(e.target.value)}
                required={Boolean(selectedMethodObj?.requires_reference)}
                placeholder="UTR / Transaction Ref"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
          )}
          {selectedMethodObj?.requires_bank_details && (
            <div>
              <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                Bank Name *
              </label>
              <input
                type="text"
                value={bankName}
                onChange={(e) => setBankName(e.target.value)}
                required
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
          )}
          {selectedMethodObj?.requires_cheque_details && (
            <>
              <div>
                <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                  Cheque Number *
                </label>
                <input
                  type="text"
                  value={chequeNumber}
                  onChange={(e) => setChequeNumber(e.target.value)}
                  required
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] font-bold uppercase text-slate-600">
                  Cheque Date *
                </label>
                <input
                  type="date"
                  value={chequeDate}
                  onChange={(e) => setChequeDate(e.target.value)}
                  required
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
            </>
          )}
        </div>

        <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-4">
          <div className="flex flex-wrap items-center gap-4 text-xs">
            <label className="inline-flex items-center gap-2 font-semibold text-slate-800">
              <input
                type="checkbox"
                checked={isAdvance}
                onChange={(e) => setIsAdvance(e.target.checked)}
              />
              <span>Record as Unallocated Advance Receipt</span>
            </label>
            {!isAdvance && !primaryInvoiceId && (
              <label className="inline-flex items-center gap-2 font-semibold text-slate-800">
                <input
                  type="checkbox"
                  checked={autoFifo}
                  onChange={(e) => setAutoFifo(e.target.checked)}
                />
                <span>Auto-allocate oldest open invoices (FIFO) if verified immediately</span>
              </label>
            )}
          </div>

          {!isAdvance && customerId && (
            <select
              value={primaryInvoiceId}
              onChange={(e) => {
                const chosenId = e.target.value;
                setPrimaryInvoiceId(chosenId);
                const chosenInv = openInvoices.find((inv) => inv.id === chosenId);
                if (chosenInv) {
                  setAmount(String(Number(chosenInv.outstanding_amount)));
                }
              }}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
            >
              <option value="">Allocate via FIFO / Later after verification</option>
              {openInvoices.map((inv) => (
                <option key={inv.id} value={inv.id}>
                  {inv.invoice_number || inv.draft_reference} — Balance:{" "}
                  {formatCurrency(inv.outstanding_amount, settings, inv.currency_code)}
                </option>
              ))}
            </select>
          )}
        </div>

        <input
          type="text"
          value={remarks}
          onChange={(e) => setRemarks(e.target.value)}
          placeholder="Optional payment narration / remarks"
          className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
        />

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={submitMut.isPending}
            className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-xs font-bold text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <CreditCard className="h-4 w-4" />
            <span>Submit Payment Entry</span>
          </button>
        </div>
      </form>
    </BillingShell>
  );
}
