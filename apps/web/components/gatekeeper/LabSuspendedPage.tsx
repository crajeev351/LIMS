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
    <div className="min-h-screen flex items-center justify-center p-4 bg-surface-muted/40 font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-line bg-white p-8 shadow-xl text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-status-error/10 border border-status-error/30 flex items-center justify-center text-status-error">
          <ShieldAlert className="w-8 h-8" />
        </div>

        {/* Heading & Notice */}
        <div className="space-y-2">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-status-error/10 text-status-error border border-status-error/30 uppercase tracking-wider">
            Access Suspended
          </span>
          <h2 className="text-2xl font-bold text-ink tracking-tight">
            Laboratory Temporarily Gated
          </h2>
          <p className="text-sm text-ink-subtle max-w-md mx-auto leading-relaxed">
            The account for <strong className="text-ink">{laboratoryName}</strong> has been
            administratively suspended by the platform administrator. All clinical test processing
            and patient records are securely safeguarded and isolated.
          </p>
        </div>

        {/* Informational Guidance Box */}
        <div className="rounded-xl border border-line bg-surface-muted/40 p-4 text-left space-y-2 text-xs">
          <p className="text-ink-subtle leading-normal">
            To restore access or inquire regarding the compliance suspension, please coordinate with
            your authorized Platform Super Administrator.
          </p>
          <div className="flex items-center gap-2 text-ink-subtle pt-2 border-t border-line">
            <Mail className="w-4 h-4 text-ink-subtle" />
            <span>Support: support@imperium-lims.com</span>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="space-y-3 pt-2">
          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-ink bg-white border border-line hover:bg-surface-muted  transition"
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
