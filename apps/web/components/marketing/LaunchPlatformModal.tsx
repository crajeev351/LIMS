"use client";

import { useEffect } from "react";
import Link from "next/link";
import { ArrowRight, Building2, FlaskConical, Shield, X } from "lucide-react";

interface LaunchPlatformModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function LaunchPlatformModal({ isOpen, onClose }: LaunchPlatformModalProps) {
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#0E0E0F]/50 backdrop-blur-sm animate-in fade-in"
    >
      <div className="glass-modal max-w-xl w-full p-7 space-y-6 rounded-2xl shadow-2xl border border-[#EDF0F3] bg-white relative">
        {/* Prominent Close Button (Cross) */}
        <button
          type="button"
          onClick={onClose}
          aria-label="Close modal"
          className="absolute top-4 right-4 z-20 w-8 h-8 rounded-full bg-[#EDF0F3] hover:bg-[#0E0E0F] text-[#0E0E0F] hover:text-white flex items-center justify-center transition shadow-xs cursor-pointer group"
          title="Close (Esc)"
        >
          <X className="w-4 h-4 stroke-[2.5]" />
        </button>

        {/* Header */}
        <div className="space-y-1.5 pr-8">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-2xs font-bold uppercase tracking-wider bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3]">
            <Shield className="w-3.5 h-3.5 text-[#003EED]" />
            <span>Authorized Workspace Access</span>
          </div>
          <h2 className="text-2xl font-extrabold text-[#0E0E0F] tracking-tight">
            Launch Imperium LIMS
          </h2>
          <p className="text-xs sm:text-sm text-[#8794A2]">
            Select your destination portal to sign in with authorized organization credentials.
          </p>
        </div>

        {/* Portal Options */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
          {/* Option 1: Laboratory Portal */}
          <Link
            href="/lab/login"
            onClick={onClose}
            className="group p-5 rounded-2xl border border-[#EDF0F3] bg-white hover:border-[#003EED] hover:shadow-md transition-all duration-200 flex flex-col justify-between"
          >
            <div className="space-y-3">
              <div className="w-11 h-11 rounded-xl bg-[#EDF0F3] text-[#003EED] flex items-center justify-center shadow-xs group-hover:bg-[#003EED] group-hover:text-white transition-colors">
                <FlaskConical className="w-5 h-5" />
              </div>
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-[#003EED] block">
                  Clinical Diagnostics
                </span>
                <h3 className="text-base font-bold text-[#0E0E0F] tracking-tight mt-0.5">
                  Laboratory Portal
                </h3>
                <p className="text-xs text-[#8794A2] mt-1.5 leading-relaxed">
                  Tenant workspace for registered pathologists, technicians, and laboratory
                  administrators.
                </p>
              </div>
            </div>

            <div className="mt-5 flex items-center gap-1.5 text-xs font-semibold text-[#003EED] group-hover:text-[#0033C7]">
              <span>Sign In to Lab</span>
              <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
            </div>
          </Link>

          {/* Option 2: Super Admin Portal */}
          <Link
            href="/super-admin/login"
            onClick={onClose}
            className="group p-5 rounded-2xl border border-[#EDF0F3] bg-white hover:border-[#003EED] hover:shadow-md transition-all duration-200 flex flex-col justify-between"
          >
            <div className="space-y-3">
              <div className="w-11 h-11 rounded-xl bg-[#EDF0F3] text-[#003EED] flex items-center justify-center shadow-xs group-hover:bg-[#003EED] group-hover:text-white transition-colors">
                <Building2 className="w-5 h-5" />
              </div>
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-[#003EED] block">
                  Platform Governance
                </span>
                <h3 className="text-base font-bold text-[#0E0E0F] tracking-tight mt-0.5">
                  Super Admin Portal
                </h3>
                <p className="text-xs text-[#8794A2] mt-1.5 leading-relaxed">
                  Laboratory onboarding, 16-digit license issuance, subscriptions, and audit
                  oversight.
                </p>
              </div>
            </div>

            <div className="mt-5 flex items-center gap-1.5 text-xs font-semibold text-[#003EED] group-hover:text-[#0033C7]">
              <span>Sign In to Admin</span>
              <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
            </div>
          </Link>
        </div>
      </div>
    </div>
  );
}
