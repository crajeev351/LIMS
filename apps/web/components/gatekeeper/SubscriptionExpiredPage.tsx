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
    <div className="min-h-screen flex items-center justify-center p-4 bg-[#EDF0F3]/40 font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-[#EDF0F3] bg-white p-8 shadow-xl text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-[#FDC603]/15 border border-[#FDC603]/40 flex items-center justify-center text-[#92400E] shadow-sm">
          <CalendarX2 className="w-8 h-8 text-[#D97706]" />
        </div>

        {/* Heading & Notice */}
        <div className="space-y-2">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-[#FDC603]/15 text-[#92400E] border border-[#FDC603]/40 uppercase tracking-wider">
            Subscription Expired
          </span>
          <h2 className="text-2xl font-bold text-[#0E0E0F] tracking-tight">
            Operational Access Paused
          </h2>
          <p className="text-xs font-bold text-[#EF4444]">
            Your laboratory subscription has expired.
          </p>
          <p className="text-xs text-[#8794A2] max-w-md mx-auto leading-relaxed">
            Your laboratory account is temporarily suspended. Please contact Imperium Official to
            complete your renewal and restore access.
          </p>
        </div>

        {/* Data Preserved Banner per Spec Section 6.2 */}
        <div className="rounded-xl border border-[#10B981]/30 bg-[#10B981]/10 p-3 flex items-center justify-center gap-2 text-xs font-medium text-[#047857]">
          <ShieldCheck className="w-4 h-4 text-[#10B981] shrink-0" />
          <span>Your laboratory data remains securely preserved.</span>
        </div>

        {/* Status Card per Spec Section 6.2 */}
        <div className="rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 p-4 text-left space-y-2.5 text-xs">
          <div className="flex justify-between items-center py-1 border-b border-[#EDF0F3]">
            <span className="text-[#8794A2] font-semibold uppercase tracking-wider text-2xs">
              Laboratory
            </span>
            <span className="font-bold text-[#0E0E0F]">{laboratoryName}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-[#EDF0F3]">
            <span className="text-[#8794A2] font-semibold uppercase tracking-wider text-2xs">
              Plan
            </span>
            <span className="font-semibold text-[#0E0E0F]">{planName}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-[#EDF0F3]">
            <span className="text-[#8794A2] font-semibold uppercase tracking-wider text-2xs">
              Expiry date
            </span>
            <span className="font-semibold text-[#EF4444] font-mono">{formattedExpiry}</span>
          </div>
          <div className="flex justify-between items-center py-1 border-b border-[#EDF0F3]">
            <span className="text-[#8794A2] font-semibold uppercase tracking-wider text-2xs">
              Status
            </span>
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-2xs font-bold bg-[#EF4444]/10 text-[#EF4444] border border-[#EF4444]/30">
              Expired
            </span>
          </div>
          <div className="pt-1 text-2xs text-[#8794A2] italic">
            Do not delete accounts or laboratory records because of non-payment.
          </div>
        </div>

        {/* Contact Imperium Official Notice */}
        <div className="space-y-3 pt-1">
          <div className="rounded-xl border border-[#EDF0F3] p-3 bg-white text-xs text-[#0E0E0F] space-y-1">
            <div className="font-bold text-[#0E0E0F]">Contact Imperium Official for renewal.</div>
            <div className="flex items-center justify-center gap-3 text-2xs text-[#8794A2]">
              <span className="inline-flex items-center gap-1 text-[#003EED]">
                <Mail className="w-3 h-3" />
                <span>renewals@imperiumofficial.in</span>
              </span>
              <span>•</span>
              <span className="inline-flex items-center gap-1 text-[#0E0E0F]">
                <Phone className="w-3 h-3 text-[#8794A2]" />
                <span>+91 1800-IMPERIUM</span>
              </span>
            </div>
          </div>

          {onRenew && (
            <button
              type="button"
              onClick={onRenew}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition"
            >
              <CreditCard className="w-4 h-4" />
              <span>Renew Subscription Now</span>
            </button>
          )}

          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:bg-[#EDF0F3] transition"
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
