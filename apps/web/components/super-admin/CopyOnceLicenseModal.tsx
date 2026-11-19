"use client";

import { useState } from "react";
import { Check, Copy, KeyRound, ShieldAlert, X } from "lucide-react";

export interface CopyOnceLicenseModalProps {
  isOpen: boolean;
  onClose: () => void;
  rawKey?: string | null;
  formattedKey?: string | null;
  laboratoryName: string;
  adminEmail: string;
}

export function CopyOnceLicenseModal({
  isOpen,
  onClose,
  rawKey,
  formattedKey,
  laboratoryName,
  adminEmail,
}: CopyOnceLicenseModalProps) {
  const [copied, setCopied] = useState(false);

  if (!isOpen || (!rawKey && !formattedKey)) return null;

  const displayKey = formattedKey || (rawKey ? rawKey.replace(/(\d{4})(?=\d)/g, "$1 ") : "");
  const copyValue = rawKey || formattedKey?.replace(/\s+/g, "") || "";

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(copyValue);
      setCopied(true);
      setTimeout(() => setCopied(false), 3000);
    } catch {
      // Fallback
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#0E0E0F]/40 backdrop-blur-sm animate-in fade-in">
      <div className="glass-modal max-w-lg w-full p-6 sm:p-7 space-y-5 rounded-2xl shadow-2xl border border-[#EDF0F3] bg-white">
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#FDC603]/15 text-[#92400E] border border-[#FDC603]/40 flex items-center justify-center shrink-0">
              <KeyRound className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-[#0E0E0F]">
                Single-Use Activation License Key
              </h3>
              <p className="text-xs text-[#8794A2]">
                Generated for <strong className="text-[#0E0E0F]">{laboratoryName}</strong>
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#0E0E0F] hover:bg-[#EDF0F3] transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Warning Banner */}
        <div className="rounded-xl border border-[#FDC603]/40 bg-[#FDC603]/10 p-3.5 flex items-start gap-3 text-xs text-[#92400E]">
          <ShieldAlert className="w-4 h-4 text-[#D97706] shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold block text-[#92400E]">
              One-Time Display Security Rule
            </span>
            Per HIPAA & cryptographic zero-knowledge policy, this key is never stored in plaintext
            and will <strong>never be shown again</strong>. Please record or communicate it
            securely.
          </div>
        </div>

        {/* Key Display Card */}
        <div className="rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 p-4 text-center space-y-2">
          <span className="text-2xs font-bold uppercase tracking-wider text-[#8794A2]">
            16-Digit Laboratory License Key
          </span>
          <div className="font-mono text-xl sm:text-2xl font-extrabold tracking-widest text-[#0E0E0F]">
            {displayKey}
          </div>
          <p className="text-2xs text-[#8794A2]">
            An activation instruction email has also been dispatched to{" "}
            <span className="font-semibold text-[#0E0E0F]">{adminEmail}</span>.
          </p>
          <div className="pt-1 text-2xs text-[#8794A2]">
            Local dev emails are captured in{" "}
            <a
              href="http://localhost:8025"
              target="_blank"
              rel="noreferrer"
              className="font-medium text-[#003EED] underline hover:text-[#0033C7]"
            >
              Mailpit Sandbox (localhost:8025)
            </a>
          </div>
        </div>

        {/* Action Controls */}
        <div className="flex items-center gap-3 pt-2">
          <button
            type="button"
            onClick={handleCopy}
            className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-xs text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:bg-[#EDF0F3] shadow-2xs transition"
          >
            {copied ? (
              <>
                <Check className="w-4 h-4 text-[#10B981]" />
                <span className="text-[#047857]">Copied to Clipboard!</span>
              </>
            ) : (
              <>
                <Copy className="w-4 h-4 text-[#8794A2]" />
                <span>Copy 16-Digit Key</span>
              </>
            )}
          </button>

          <button
            type="button"
            onClick={onClose}
            className="flex-1 inline-flex items-center justify-center px-4 py-2.5 rounded-xl font-semibold text-xs text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition"
          >
            I Have Saved This Key
          </button>
        </div>
      </div>
    </div>
  );
}
