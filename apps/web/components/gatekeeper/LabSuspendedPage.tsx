"use client";

import { LogOut, Mail, ShieldAlert } from "lucide-react";

interface LabSuspendedPageProps {
  laboratoryName?: string;
  onLogout?: () => void;
}

export function LabSuspendedPage({
  laboratoryName = "Your Laboratory",
  onLogout,
}: LabSuspendedPageProps) {
  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-slate-50 font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-rose-200/80 bg-white/95 p-8 shadow-xl backdrop-blur-xl text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-rose-50 border border-rose-200 flex items-center justify-center text-rose-600 shadow-sm">
          <ShieldAlert className="w-8 h-8" />
        </div>

        {/* Heading & Notice */}
        <div className="space-y-2">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-rose-100/80 text-rose-800 border border-rose-200 uppercase tracking-wider">
            Access Suspended
          </span>
          <h2 className="text-2xl font-bold text-slate-900 tracking-tight">
            Laboratory Temporarily Gated
          </h2>
          <p className="text-sm text-slate-600 max-w-md mx-auto leading-relaxed">
            The account for <strong className="text-slate-900">{laboratoryName}</strong> has been
            administratively suspended by the platform administrator. All clinical test processing
            and patient records are securely safeguarded and isolated.
          </p>
        </div>

        {/* Informational Guidance Box */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 text-left space-y-2 text-xs">
          <p className="text-slate-600 leading-normal">
            To restore access or inquire regarding the compliance suspension, please coordinate with
            your authorized Platform Super Administrator.
          </p>
          <div className="flex items-center gap-2 text-slate-500 pt-2 border-t border-slate-200/60">
            <Mail className="w-4 h-4 text-slate-400" />
            <span>Support: support@imperium-lims.com</span>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="space-y-3 pt-2">
          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-slate-700 bg-slate-100 hover:bg-slate-200 shadow-2xs transition"
            >
              <LogOut className="w-4 h-4" />
              <span>Log Out of Session</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
