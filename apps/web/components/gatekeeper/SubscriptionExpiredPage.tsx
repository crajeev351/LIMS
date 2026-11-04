"use client";

import { CalendarX2, CreditCard, LogOut, PhoneCall } from "lucide-react";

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
  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-slate-50 font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-amber-200/80 bg-white/95 p-8 shadow-xl backdrop-blur-xl text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-600 shadow-sm">
          <CalendarX2 className="w-8 h-8" />
        </div>

        {/* Heading & Notice */}
        <div className="space-y-2">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-amber-100/80 text-amber-800 border border-amber-200 uppercase tracking-wider">
            Subscription Expired
          </span>
          <h2 className="text-2xl font-bold text-slate-900 tracking-tight">
            Operational Access Paused
          </h2>
          <p className="text-sm text-slate-600 max-w-md mx-auto leading-relaxed">
            The subscription for <strong className="text-slate-900">{laboratoryName}</strong> has
            elapsed. Operational clinical testing and laboratory workflows are gated until the
            renewal is processed.
          </p>
        </div>

        {/* Subscription Meta Card */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 text-left space-y-2 text-xs">
          <div className="flex justify-between items-center py-1 border-b border-slate-200/60">
            <span className="text-slate-500 font-medium">Subscribed Plan</span>
            <span className="font-semibold text-slate-800">{planName}</span>
          </div>
          <div className="flex justify-between items-center py-1">
            <span className="text-slate-500 font-medium">Expiry Cutoff</span>
            <span className="font-semibold text-rose-600">{endDate || "Past validity period"}</span>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="space-y-3 pt-2">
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

          <div className="flex items-center justify-center gap-4 text-xs text-slate-500 pt-1">
            <div className="flex items-center gap-1.5">
              <PhoneCall className="w-3.5 h-3.5 text-slate-400" />
              <span>Contact Platform Admin</span>
            </div>
            {onLogout && (
              <button
                type="button"
                onClick={onLogout}
                className="flex items-center gap-1.5 text-slate-600 hover:text-slate-900 font-medium underline underline-offset-4"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>Log Out</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
