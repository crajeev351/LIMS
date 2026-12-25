"use client";

import { CalendarX2, CreditCard, LogOut, Mail, Phone, ShieldCheck } from "lucide-react";

interface SubscriptionExpiredPageProps {
  laboratoryName?: string;
  planName?: string;
  endDate?: string | null;
  onLogout?: () => void;
  onRenew?: () => void;
}

export function SubscriptionExpiredPage({
  laboratoryName = "Your Laboratory",
  planName = "Enterprise Tier",
  endDate,
  onLogout,
  onRenew,
}: SubscriptionExpiredPageProps) {
  const formattedExpiry = endDate
    ? new Date(endDate).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "31 October 2026";

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-surface-muted/40 font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-line bg-white p-8 shadow-xl text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-signal-yellow/15 border border-signal-yellow/40 flex items-center justify-center text-status-warning-ink">
          <CalendarX2 className="w-8 h-8 text-status-warning-ink" />
        </div>

        {/* Heading & Notice */}
        <div className="space-y-2">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-signal-yellow/15 text-status-warning-ink border border-signal-yellow/40 uppercase tracking-wider">
            Subscription Expired
          </span>
          <h2 className="text-2xl font-bold text-ink tracking-tight">Operational Access Paused</h2>
          <p className="text-xs font-bold text-status-error">
            Your laboratory subscription has expired.
          </p>
          <p className="text-xs text-ink-subtle max-w-md mx-auto leading-relaxed">
            Your laboratory account is temporarily suspended. Please contact Imperium Official to
            complete your renewal and restore access.
          </p>
        </div>

        {/* Data Preserved Banner per Spec Section 6.2 */}
        <div className="rounded-xl border border-status-success/30 bg-status-success/10 p-3 flex items-center justify-center gap-2 text-xs font-medium text-status-success-ink">
          <ShieldCheck className="w-4 h-4 text-status-success shrink-0" />
          <span>Your laboratory data remains securely preserved.</span>
        </div>

        {/* Status Card per Spec Section 6.2 */}
        <div className="rounded-xl border border-line bg-surface-muted/40 p-4 text-left space-y-2.5 text-xs">
          <div className="flex justify-between items-center py-1 border-b border-line">
            <span className="text-ink-subtle font-semibold uppercase tracking-wider text-2xs">
              Laboratory
            </span>
            <span className="font-bold text-ink">{laboratoryName}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-line">
            <span className="text-ink-subtle font-semibold uppercase tracking-wider text-2xs">
              Plan
            </span>
            <span className="font-semibold text-ink">{planName}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-line">
            <span className="text-ink-subtle font-semibold uppercase tracking-wider text-2xs">
              Expiry date
            </span>
            <span className="font-semibold text-status-error font-mono">{formattedExpiry}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-line">
            <span className="text-ink-subtle font-semibold uppercase tracking-wider text-2xs">
              Status
            </span>
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-2xs font-bold bg-status-error/10 text-status-error border border-status-error/30">
              Expired
            </span>
          </div>
          <div className="pt-1 text-2xs text-ink-subtle italic">
            Do not delete accounts or laboratory records because of non-payment.
          </div>
        </div>

        {/* Contact Imperium Official Notice */}
        <div className="space-y-3 pt-1">
          <div className="rounded-xl border border-line p-3 bg-white text-xs text-ink space-y-1">
            <div className="font-bold text-ink">Contact Imperium Official for renewal.</div>
            <div className="flex items-center justify-center gap-3 text-2xs text-ink-subtle">
              <span className="inline-flex items-center gap-1 text-primary">
                <Mail className="w-3 h-3" />
                <span>renewals@imperiumofficial.in</span>
              </span>
              <span>•</span>
              <span className="inline-flex items-center gap-1 text-ink">
                <Phone className="w-3 h-3 text-ink-subtle" />
                <span>+91 1800-IMPERIUM</span>
              </span>
            </div>
          </div>

          {onRenew && (
            <button
              type="button"
              onClick={onRenew}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-primary hover:bg-primary-700  transition"
            >
              <CreditCard className="w-4 h-4" />
              <span>Renew Subscription Now</span>
            </button>
          )}

          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold text-ink bg-white border border-line hover:bg-surface-muted transition"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Log Out</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
