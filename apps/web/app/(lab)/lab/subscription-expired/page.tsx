"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { CalendarX2, LogOut, Mail, Phone, ShieldCheck } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";

export default function LabSubscriptionExpiredPage() {
  const router = useRouter();
  const { laboratory, subscription, logout } = useLabAuth();

  const labName = laboratory?.name || "Your Laboratory";
  const expiryDate = subscription?.end_date
    ? new Date(subscription.end_date).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "31 October 2026";

  const handleLogout = async () => {
    await logout();
    router.push("/lab/login");
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-slate-50 font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-amber-200/80 bg-white/95 p-8 shadow-xl backdrop-blur-xl text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-600 shadow-sm">
          <CalendarX2 className="w-8 h-8" />
        </div>

        {/* Heading & Notice Matching Spec Section 6.2 Verbatim */}
        <div className="space-y-3">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-amber-100/80 text-amber-800 border border-amber-200 uppercase tracking-wider">
            Subscription expired
          </span>
          <h2 className="text-2xl font-bold text-slate-900 tracking-tight">
            Your laboratory subscription has expired.
          </h2>
          <p className="text-sm text-slate-600 max-w-md mx-auto leading-relaxed">
            Your laboratory account is temporarily suspended. Please contact Imperium Official to
            complete your renewal and restore access.
          </p>
        </div>

        {/* Data Preserved Banner */}
        <div className="rounded-xl border border-teal-200 bg-teal-50/70 p-3.5 flex items-center justify-center gap-2 text-xs font-medium text-teal-900">
          <ShieldCheck className="w-4 h-4 text-teal-700 shrink-0" />
          <span>Your laboratory data remains securely preserved.</span>
        </div>

        {/* Laboratory Status Card per Spec Section 6.2 */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-5 text-left space-y-3 text-xs">
          <div className="flex justify-between items-center py-1.5 border-b border-slate-200/60">
            <span className="text-slate-500 font-semibold uppercase tracking-wider text-2xs">
              Laboratory
            </span>
            <span className="font-bold text-slate-900">{labName}</span>
          </div>

          <div className="flex justify-between items-center py-1.5 border-b border-slate-200/60">
            <span className="text-slate-500 font-semibold uppercase tracking-wider text-2xs">
              Expiry date
            </span>
            <span className="font-bold text-rose-600 font-mono">{expiryDate}</span>
          </div>

          <div className="flex justify-between items-center py-1.5 border-b border-slate-200/60">
            <span className="text-slate-500 font-semibold uppercase tracking-wider text-2xs">
              Status
            </span>
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-2xs font-bold bg-rose-50 text-rose-700 border border-rose-200">
              Expired
            </span>
          </div>

          <div className="pt-1 text-2xs text-slate-500 italic">
            Do not delete accounts or laboratory records because of non-payment.
          </div>
        </div>

        {/* Contact Imperium Official Notice */}
        <div className="space-y-3 pt-1">
          <div className="rounded-xl border border-slate-200 p-4 bg-white space-y-2 text-xs text-slate-600">
            <div className="font-bold text-slate-900">Contact Imperium Official for renewal.</div>
            <div className="flex items-center justify-center gap-4 text-2xs text-slate-500 pt-1">
              <a
                href="mailto:renewals@imperiumofficial.in"
                className="inline-flex items-center gap-1.5 text-teal-700 hover:text-teal-800 font-medium"
              >
                <Mail className="w-3.5 h-3.5" />
                <span>renewals@imperiumofficial.in</span>
              </a>
              <span className="text-slate-300">•</span>
              <span className="inline-flex items-center gap-1.5 text-slate-600">
                <Phone className="w-3.5 h-3.5 text-slate-400" />
                <span>+91 1800-IMPERIUM</span>
              </span>
            </div>
          </div>

          <div className="flex items-center justify-between text-xs text-slate-500 pt-2 border-t border-slate-100">
            <Link
              href="/lab/login"
              className="text-teal-700 hover:text-teal-800 font-semibold transition"
            >
              Return to Login
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 text-slate-500 hover:text-slate-800 transition"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Log Out</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
