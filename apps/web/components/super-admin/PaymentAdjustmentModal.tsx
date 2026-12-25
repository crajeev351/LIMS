"use client";

import { useState } from "react";
import { AlertCircle, Lock, ShieldAlert, X } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import type { PaymentListItem } from "@lims/shared-types";

export interface PaymentAdjustmentModalProps {
  isOpen: boolean;
  onClose: () => void;
  payment: PaymentListItem | null;
  onSuccess?: () => void;
}

export function PaymentAdjustmentModal({
  isOpen,
  onClose,
  payment,
  onSuccess,
}: PaymentAdjustmentModalProps) {
  const { success: toastSuccess, error: toastError } = useToast();

  const [adjustmentAmount, setAdjustmentAmount] = useState<string>("");
  const [reason, setReason] = useState<string>("");
  const [password, setPassword] = useState<string>("");
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!isOpen || !payment) return null;

  const currentTotal = parseFloat(payment.total_amount) || 0;
  const adjNum = parseFloat(adjustmentAmount) || 0;
  const projectedTotal = currentTotal + adjNum;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    if (!adjustmentAmount || isNaN(adjNum) || adjNum === 0) {
      setErrorMsg(
        "Please enter a valid non-zero adjustment amount (positive to debit, negative to credit/refund)."
      );
      return;
    }

    if (!reason.trim()) {
      setErrorMsg("A detailed audit reason is mandatory for financial adjustments.");
      return;
    }

    if (!password) {
      setErrorMsg("Step-up authorization password is required to execute adjustments.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.adjustPayment(payment.id, {
        adjustment_amount: adjNum.toFixed(2),
        reason: reason.trim(),
        confirmation_password: password,
      });

      toastSuccess(
        "Payment Adjusted",
        `Adjustment of ₹${adjNum.toFixed(2)} recorded. New total: ₹${projectedTotal.toFixed(2)}.`
      );
      onSuccess?.();
      onClose();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to process adjustment");
      toastError("Adjustment Failed", err?.message || "Operation failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-ink/40  animate-in fade-in">
      <div className="glass-modal max-w-lg w-full p-6 sm:p-7 space-y-5 rounded-2xl shadow-2xl border border-line bg-white">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-line pb-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-signal-yellow/15 text-status-warning-ink border border-signal-yellow/40 flex items-center justify-center shrink-0">
              <ShieldAlert className="w-5 h-5 text-status-warning-ink" />
            </div>
            <div>
              <h3 className="text-base font-bold text-ink">Adjust Financial Transaction</h3>
              <p className="text-xs text-ink-subtle mt-0.5">
                Txn #{payment.id.slice(0, 8)} • Current Total: ₹{currentTotal.toFixed(2)}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-ink-subtle hover:text-ink hover:bg-surface-muted transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {errorMsg && (
          <div className="p-3 rounded-xl bg-status-error/10 border border-status-error/30 text-xs text-status-error flex items-start gap-2.5">
            <AlertCircle className="w-4 h-4 text-status-error shrink-0 mt-0.5" />
            <span>{errorMsg}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          <div className="p-3 rounded-xl bg-signal-yellow/10 border border-signal-yellow/40 text-status-warning-ink space-y-1">
            <p className="font-semibold text-xs">High-Privilege Financial Action</p>
            <p className="text-[11px] leading-relaxed text-status-warning-ink">
              This action creates an immutable ledger correction entry and requires secondary
              credential authorization.
            </p>
          </div>

          <div>
            <label className="block font-semibold text-ink mb-1">Adjustment Amount (₹) *</label>
            <input
              type="number"
              step="0.01"
              placeholder="e.g. -500.00 for credit, 1000.00 for debit"
              value={adjustmentAmount}
              onChange={(e) => setAdjustmentAmount(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-line bg-white text-ink placeholder:text-ink-subtle focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
            />
            {adjustmentAmount && (
              <p className="text-[11px] text-ink-subtle mt-1">
                Projected New Total:{" "}
                <span className="font-bold text-ink">₹{projectedTotal.toFixed(2)}</span>
              </p>
            )}
          </div>

          <div>
            <label className="block font-semibold text-ink mb-1">
              Audit Justification Reason *
            </label>
            <textarea
              rows={2}
              placeholder="Provide an explanation for the transaction revision..."
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-line bg-white text-ink placeholder:text-ink-subtle focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
            />
          </div>

          <div>
            <label className="block font-semibold text-ink mb-1 flex items-center gap-1.5">
              <Lock className="w-3.5 h-3.5 text-ink-subtle" />
              <span>Step-Up Password Confirmation *</span>
            </label>
            <input
              type="password"
              placeholder="Enter your Super Admin password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-line bg-white text-ink placeholder:text-ink-subtle focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
            />
          </div>

          <div className="flex items-center justify-end gap-3 pt-3 border-t border-line">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="px-4 py-2 rounded-xl text-xs font-semibold text-ink bg-white border border-line hover:bg-surface-muted transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="px-5 py-2 rounded-xl text-xs font-semibold text-white bg-primary hover:bg-primary-700  transition disabled:opacity-50 flex items-center gap-2"
            >
              {isSubmitting ? "Processing..." : "Authorize Adjustment"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
