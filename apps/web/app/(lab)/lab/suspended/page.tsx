"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { LogOut, Mail, Phone, ShieldAlert, ShieldCheck } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";

export default function LabSuspendedStandalonePage() {
  const router = useRouter();
  const { laboratory, logout } = useLabAuth();

  const labName = laboratory?.name || "Your Laboratory";

  const handleLogout = async () => {
    await logout();
    router.push("/lab/login");
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-canvas font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-status-error/80 bg-white/95 p-8 shadow-xl  text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-status-error-tint border border-status-error/25 flex items-center justify-center text-status-error">
          <ShieldAlert className="w-8 h-8" />
        </div>

        {/* Heading & Notice */}
        <div className="space-y-3">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-status-error-tint/80 text-status-error-ink border border-status-error/25 uppercase tracking-wider">
            Access Suspended
          </span>
          <h2 className="text-2xl font-bold text-ink tracking-tight">
            Laboratory Access Suspended
          </h2>
          <p className="text-sm text-ink-muted max-w-md mx-auto leading-relaxed">
            This laboratory facility has been temporarily suspended by Imperium Official
            administration. Operational test accessioning and reporting are temporarily paused.
          </p>
        </div>

        {/* Data Preserved Banner */}
        <div className="rounded-xl border border-primary/20 bg-status-info-tint/70 p-3.5 flex items-center justify-center gap-2 text-xs font-medium text-ink">
          <ShieldCheck className="w-4 h-4 text-primary-700 shrink-0" />
          <span>Your diagnostic records and audit history remain safely preserved.</span>
        </div>

        {/* Laboratory Status Card */}
        <div className="rounded-xl border border-line bg-canvas/80 p-5 text-left space-y-3 text-xs">
          <div className="flex justify-between items-center py-1.5 border-b border-line/60">
            <span className="text-ink-muted font-semibold uppercase tracking-wider text-2xs">
              Laboratory
            </span>
            <span className="font-bold text-ink">{labName}</span>
          </div>

          <div className="flex justify-between items-center py-1.5 border-b border-line/60">
            <span className="text-ink-muted font-semibold uppercase tracking-wider text-2xs">
              Status
            </span>
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-2xs font-bold bg-status-error-tint text-status-error-ink border border-status-error/25">
              Suspended
            </span>
          </div>
        </div>

        {/* Contact Imperium Official Notice */}
        <div className="space-y-3 pt-1">
          <div className="rounded-xl border border-line p-4 bg-white space-y-2 text-xs text-ink-muted">
            <div className="font-bold text-ink">Contact Support for Compliance Review</div>
            <div className="flex items-center justify-center gap-4 text-2xs text-ink-muted pt-1">
              <a
                href="mailto:support@imperiumofficial.in"
                className="inline-flex items-center gap-1.5 text-primary-700 hover:text-ink font-medium"
              >
                <Mail className="w-3.5 h-3.5" />
                <span>support@imperiumofficial.in</span>
              </a>
              <span className="text-line-strong">•</span>
              <span className="inline-flex items-center gap-1.5 text-ink-muted">
                <Phone className="w-3.5 h-3.5 text-ink-subtle" />
                <span>+91 1800-IMPERIUM</span>
              </span>
            </div>
          </div>

          <div className="flex items-center justify-between text-xs text-ink-muted pt-2 border-t border-line">
            <Link
              href="/lab/login"
              className="text-primary-700 hover:text-ink font-semibold transition"
            >
              Return to Login
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 text-ink-muted hover:text-ink transition"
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
