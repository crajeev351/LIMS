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
    <div className="min-h-screen flex items-center justify-center p-4 bg-[#EDF0F3]/40 font-sans">
      <div className="max-w-lg w-full rounded-2xl border border-[#EDF0F3] bg-white p-8 shadow-xl text-center space-y-6">
        {/* Warning Icon Badge */}
        <div className="mx-auto w-16 h-16 rounded-2xl bg-[#EF4444]/10 border border-[#EF4444]/30 flex items-center justify-center text-[#EF4444] shadow-sm">
          <ShieldAlert className="w-8 h-8" />
        </div>

        {/* Heading & Notice */}
        <div className="space-y-2">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-[#EF4444]/10 text-[#EF4444] border border-[#EF4444]/30 uppercase tracking-wider">
            Access Suspended
          </span>
          <h2 className="text-2xl font-bold text-[#0E0E0F] tracking-tight">
            Laboratory Temporarily Gated
          </h2>
          <p className="text-sm text-[#8794A2] max-w-md mx-auto leading-relaxed">
            The account for <strong className="text-[#0E0E0F]">{laboratoryName}</strong> has been
            administratively suspended by the platform administrator. All clinical test processing
            and patient records are securely safeguarded and isolated.
          </p>
        </div>

        {/* Informational Guidance Box */}
        <div className="rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 p-4 text-left space-y-2 text-xs">
          <p className="text-[#8794A2] leading-normal">
            To restore access or inquire regarding the compliance suspension, please coordinate with
            your authorized Platform Super Administrator.
          </p>
          <div className="flex items-center gap-2 text-[#8794A2] pt-2 border-t border-[#EDF0F3]">
            <Mail className="w-4 h-4 text-[#8794A2]" />
            <span>Support: support@imperium-lims.com</span>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="space-y-3 pt-2">
          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:bg-[#EDF0F3] shadow-2xs transition"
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
