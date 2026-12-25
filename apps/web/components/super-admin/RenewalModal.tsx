"use client";

import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertCircle, RefreshCw, ShieldAlert, X } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import type { SubscriptionListItem } from "@lims/shared-types";

export interface RenewalModalProps {
  isOpen: boolean;
  onClose: () => void;
  subscription: SubscriptionListItem | null;
  onSuccess?: () => void;
}

export function RenewalModal({ isOpen, onClose, subscription, onSuccess }: RenewalModalProps) {
  const { success: toastSuccess, error: toastError } = useToast();

  const [selectedDurationId, setSelectedDurationId] = useState<string>("");
  const [baseAmount, setBaseAmount] = useState<string>("50000.00");
  const [discountPercent, setDiscountPercent] = useState<string>("0");
  const [paymentMethod, setPaymentMethod] = useState<string>("BANK_TRANSFER");
  const [paymentReference, setPaymentReference] = useState<string>("");
  const [creditTermsOverride, setCreditTermsOverride] = useState<boolean>(false);
  const [overrideReason, setOverrideReason] = useState<string>("");
  const [overrideValidUntil, setOverrideValidUntil] = useState<string>("");
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Fetch available duration tiers
  const { data: durations = [] } = useQuery({
    queryKey: ["super-admin", "lookups", "durations"],
    queryFn: () => api.getSubscriptionDurations(),
    enabled: isOpen,
  });

  useEffect(() => {
    if (durations.length > 0 && !selectedDurationId) {
      const defaultDuration =
        durations.find((d) => (d.months ?? d.duration_months) === 12) || durations[0];
      if (defaultDuration) {
        setSelectedDurationId(defaultDuration.id);
        setDiscountPercent(
          String(defaultDuration.discount_percent ?? defaultDuration.discount_percentage ?? "0")
        );
      }
    }
  }, [durations, selectedDurationId]);

  if (!isOpen || !subscription) return null;

  // Selected duration object
  const selectedDuration = durations.find((d) => d.id === selectedDurationId);

  // Compute calculated amounts
  const baseNum = parseFloat(baseAmount) || 0;
  const discountPctNum = parseFloat(discountPercent) || 0;
  const discountAmtNum = (baseNum * discountPctNum) / 100;
  const taxableNum = Math.max(0, baseNum - discountAmtNum);
  const gstNum = taxableNum * 0.18; // Standard 18% GST
  const totalNum = taxableNum + gstNum;

  // Compute projected new end date preview
  const currentExpiry = subscription.end_date ? new Date(subscription.end_date) : new Date();
  const now = new Date();
  const effectiveBaseDate = currentExpiry > now ? currentExpiry : now;
  const projectedEndDate = new Date(effectiveBaseDate);
  const addMonths = selectedDuration
    ? Number(selectedDuration.months ?? selectedDuration.duration_months ?? 12)
    : 12;
  projectedEndDate.setMonth(projectedEndDate.getMonth() + addMonths);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (!selectedDurationId) {
      setFormError("Please select a renewal duration tier.");
      return;
    }

    if (!creditTermsOverride && !paymentReference.trim()) {
      setFormError(
        "A payment UTR or transaction reference is required unless credit terms override is approved."
      );
      return;
    }

    if (creditTermsOverride && !overrideReason.trim()) {
      setFormError("A formal override reason is required for granting credit terms.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.renewSubscription(subscription.id, {
        duration_id: selectedDurationId,
        amount: baseNum.toFixed(2),
        discount_amount: discountAmtNum.toFixed(2),
        tax_amount: gstNum.toFixed(2),
        total_amount: totalNum.toFixed(2),
        payment_method: paymentMethod,
        payment_reference: paymentReference.trim() || undefined,
        credit_terms_override: creditTermsOverride,
        override_reason: creditTermsOverride ? overrideReason.trim() : undefined,
        override_valid_until:
          creditTermsOverride && overrideValidUntil ? overrideValidUntil : undefined,
      });

      toastSuccess(
        "Subscription Renewed",
        `Subscription for ${
          subscription.laboratory_name || "laboratory"
        } extended through ${projectedEndDate.toLocaleDateString("en-IN")}.`
      );
      onSuccess?.();
      onClose();
    } catch (err: any) {
      setFormError(err?.message || "Failed to renew subscription");
      toastError("Renewal Failed", err?.message || "Operation failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-ink/40  animate-in fade-in">
      <div className="glass-modal max-w-xl w-full p-6 sm:p-7 space-y-5 rounded-2xl shadow-2xl border border-line bg-white max-h-[90vh] overflow-y-auto">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-line pb-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0">
              <RefreshCw className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-ink">Renew Laboratory Subscription</h3>
              <p className="text-xs text-ink-subtle mt-0.5">
                {subscription.laboratory_name || "Laboratory"} • Plan:{" "}
                {subscription.plan_name || "Standard Enterprise"}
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

        {formError && (
          <div className="p-3.5 rounded-xl bg-status-error/10 border border-status-error/30 text-xs text-status-error flex items-start gap-2.5">
            <AlertCircle className="w-4 h-4 text-status-error shrink-0 mt-0.5" />
            <span>{formError}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          {/* Expiration Calculation Preview Card */}
          <div className="p-3.5 rounded-xl bg-surface-muted/40 border border-line space-y-2">
            <div className="flex justify-between items-center text-ink-subtle">
              <span>Current Status:</span>
              <span className="font-semibold text-ink">{subscription.status}</span>
            </div>
            <div className="flex justify-between items-center text-ink-subtle">
              <span>Current Expiry Date:</span>
              <span className="font-semibold text-ink">
                {subscription.end_date
                  ? new Date(subscription.end_date).toLocaleDateString("en-IN", {
                      day: "2-digit",
                      month: "short",
                      year: "numeric",
                    })
                  : "N/A"}
              </span>
            </div>
            <div className="pt-2 border-t border-line flex justify-between items-center text-status-success-ink bg-status-success/10 p-2 rounded-lg">
              <span className="font-medium">Projected New Expiry:</span>
              <span className="font-bold text-status-success-ink text-sm">
                {projectedEndDate.toLocaleDateString("en-IN", {
                  day: "2-digit",
                  month: "short",
                  year: "numeric",
                })}
              </span>
            </div>
          </div>

          {/* Duration Selector */}
          <div>
            <label className="block font-semibold text-ink mb-1.5">Renewal Duration Tier *</label>
            <div className="grid grid-cols-3 gap-2">
              {durations.map((d) => (
                <button
                  type="button"
                  key={d.id}
                  onClick={() => {
                    setSelectedDurationId(d.id);
                    setDiscountPercent(d.discount_percent || "0");
                  }}
                  className={`p-2.5 rounded-xl border text-left transition flex flex-col justify-between ${
                    selectedDurationId === d.id
                      ? "border-primary bg-primary/5 text-ink ring-2 ring-primary/20"
                      : "border-line bg-white hover:bg-surface-muted text-ink"
                  }`}
                >
                  <span className="font-bold">{d.name}</span>
                  <span className="text-[11px] text-ink-subtle">
                    {d.months ?? d.duration_months ?? 1} Months
                    {parseFloat(String(d.discount_percent ?? d.discount_percentage ?? "0")) > 0 &&
                      ` (${d.discount_percent ?? d.discount_percentage}% off)`}
                  </span>
                </button>
              ))}
            </div>
          </div>

          {/* Pricing & GST Calculation Breakdown */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-ink mb-1">Base Fee (₹)</label>
              <input
                type="number"
                step="0.01"
                value={baseAmount}
                onChange={(e) => setBaseAmount(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-line bg-white text-ink focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
              />
            </div>
            <div>
              <label className="block font-semibold text-ink mb-1">Discount (%)</label>
              <input
                type="number"
                step="0.1"
                value={discountPercent}
                onChange={(e) => setDiscountPercent(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-line bg-white text-ink focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
              />
            </div>
          </div>

          <div className="p-3 rounded-xl bg-surface-muted/40 border border-line text-ink-subtle space-y-1">
            <div className="flex justify-between">
              <span>Taxable Amount:</span>
              <span className="font-medium text-ink">₹{taxableNum.toFixed(2)}</span>
            </div>
            <div className="flex justify-between">
              <span>18% GST:</span>
              <span className="font-medium text-ink">₹{gstNum.toFixed(2)}</span>
            </div>
            <div className="flex justify-between font-bold text-ink pt-1 border-t border-line">
              <span>Total Payable Amount:</span>
              <span className="text-primary text-sm font-bold">₹{totalNum.toFixed(2)}</span>
            </div>
          </div>

          {/* Payment Method & UTR Reference */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold text-ink mb-1">Payment Channel *</label>
              <select
                value={paymentMethod}
                onChange={(e) => setPaymentMethod(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-line bg-white text-ink focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
              >
                <option value="BANK_TRANSFER">NEFT / RTGS / IMPS</option>
                <option value="UPI">UPI Transaction</option>
                <option value="CHEQUE">Cheque / Demand Draft</option>
                <option value="DIRECT_DEBIT">Direct Debit / ACH</option>
              </select>
            </div>
            <div>
              <label className="block font-semibold text-ink mb-1">
                Payment Ref / UTR {creditTermsOverride ? "(Optional)" : "*"}
              </label>
              <input
                type="text"
                placeholder="e.g. UTR12345678"
                value={paymentReference}
                onChange={(e) => setPaymentReference(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-line bg-white text-ink placeholder:text-ink-subtle focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
              />
            </div>
          </div>

          {/* Credit Terms Override Section */}
          <div className="pt-2 border-t border-line">
            <label className="flex items-center gap-2 cursor-pointer font-semibold text-ink">
              <input
                type="checkbox"
                checked={creditTermsOverride}
                onChange={(e) => setCreditTermsOverride(e.target.checked)}
                className="rounded border-line text-primary focus:ring-primary accent-[#003EED]"
              />
              <span>Grant Credit Terms Override (Allow renewal before payment receipt)</span>
            </label>

            {creditTermsOverride && (
              <div className="mt-3 p-3 rounded-xl bg-signal-yellow/10 border border-signal-yellow/40 space-y-2">
                <div className="flex items-center gap-2 text-status-warning-ink font-semibold text-xs">
                  <ShieldAlert className="w-4 h-4 text-status-warning-ink" />
                  <span>Audited Privilege Override</span>
                </div>
                <div>
                  <label className="block font-medium text-ink mb-1">
                    Formal Override Reason *
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. 30-day corporate credit agreement approved by finance"
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-signal-yellow/60 bg-white text-ink placeholder:text-ink-subtle focus:outline-none focus:ring-2 focus:ring-primary/20"
                  />
                </div>
                <div>
                  <label className="block font-medium text-ink mb-1">
                    Credit Validity Deadline
                  </label>
                  <input
                    type="date"
                    value={overrideValidUntil}
                    onChange={(e) => setOverrideValidUntil(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-signal-yellow/60 bg-white text-ink focus:outline-none focus:ring-2 focus:ring-primary/20"
                  />
                </div>
              </div>
            )}
          </div>

          {/* Action Buttons */}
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
              {isSubmitting && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
              <span>Authorize & Process Renewal</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
