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
    <div className="min-h-screen flex items-center justify-center p-4 bg-slate-50 font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-amber-200/80 bg-white/95 p-8 shadow-xl backdrop-blur-xl text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-600 shadow-sm">
          <CalendarX2 className="w-8 h-8" />
        </div>

        {/* Heading & Notice Matching Spec Section 6.2 Verbatim */}
        <div className="space-y-2">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-amber-100/80 text-amber-800 border border-amber-200 uppercase tracking-wider">
            Subscription Expired
          </span>
          <h2 className="text-2xl font-bold text-slate-900 tracking-tight">
            Operational Access Paused
          </h2>
          <p className="text-xs font-bold text-rose-600">
            Your laboratory subscription has expired.
          </p>
          <p className="text-xs text-slate-600 max-w-md mx-auto leading-relaxed">
            Your laboratory account is temporarily suspended. Please contact Imperium Official to
            complete your renewal and restore access.
          </p>
        </div>

        {/* Data Preserved Banner per Spec Section 6.2 */}
        <div className="rounded-xl border border-teal-200 bg-teal-50/70 p-3 flex items-center justify-center gap-2 text-xs font-medium text-teal-900">
          <ShieldCheck className="w-4 h-4 text-teal-700 shrink-0" />
          <span>Your laboratory data remains securely preserved.</span>
        </div>

        {/* Status Card per Spec Section 6.2 */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 text-left space-y-2.5 text-xs">
          <div className="flex justify-between items-center py-1 border-b border-slate-200/60">
            <span className="text-slate-500 font-semibold uppercase tracking-wider text-2xs">
              Laboratory
            </span>
            <span className="font-bold text-slate-800">{laboratoryName}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-slate-200/60">
            <span className="text-slate-500 font-semibold uppercase tracking-wider text-2xs">
              Plan
            </span>
            <span className="font-semibold text-slate-800">{planName}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-slate-200/60">
            <span className="text-slate-500 font-semibold uppercase tracking-wider text-2xs">
              Expiry date
            </span>
            <span className="font-semibold text-rose-600 font-mono">{formattedExpiry}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-slate-200/60">
            <span className="text-slate-500 font-semibold uppercase tracking-wider text-2xs">
              Status
            </span>
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-2xs font-bold bg-rose-50 text-rose-700 border border-rose-200">
              Expired
            </span>
          </div>
          <div className="pt-1 text-2xs text-slate-400 italic">
            Do not delete accounts or laboratory records because of non-payment.
          </div>
        </div>

        {/* Contact Imperium Official Notice */}
        <div className="space-y-3 pt-1">
          <div className="rounded-xl border border-slate-200 p-3 bg-white text-xs text-slate-600 space-y-1">
            <div className="font-bold text-slate-900">Contact Imperium Official for renewal.</div>
            <div className="flex items-center justify-center gap-3 text-2xs text-slate-500">
              <span className="inline-flex items-center gap-1 text-teal-700">
                <Mail className="w-3 h-3" />
                <span>renewals@imperiumofficial.in</span>
              </span>
              <span>•</span>
              <span className="inline-flex items-center gap-1 text-slate-600">
                <Phone className="w-3 h-3" />
                <span>+91 1800-IMPERIUM</span>
              </span>
            </div>
          </div>

          {onRenew && (
            <button
              type="button"
              onClick={onRenew}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-primary-600 hover:bg-primary-700 shadow-sm transition"
            >
              <CreditCard className="w-4 h-4" />
              <span>Renew Subscription Now</span>
            </button>
          )}

          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold text-slate-600 hover:text-slate-900 bg-slate-100 hover:bg-slate-200 transition"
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
