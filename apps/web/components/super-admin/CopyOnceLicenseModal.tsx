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
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-sm animate-in fade-in">
      <div className="glass-modal max-w-lg w-full p-6 sm:p-7 space-y-5 rounded-2xl shadow-2xl border border-slate-200/80 bg-white">
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-amber-50 text-amber-600 border border-amber-200 flex items-center justify-center shrink-0">
              <KeyRound className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-slate-900">
                Single-Use Activation License Key
              </h3>
              <p className="text-xs text-slate-500">
                Generated for <strong className="text-slate-800">{laboratoryName}</strong>
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Warning Banner */}
        <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3.5 flex items-start gap-3 text-xs text-amber-900">
          <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold block text-amber-950">
              One-Time Display Security Rule
            </span>
            Per HIPAA & cryptographic zero-knowledge policy, this key is never stored in plaintext
            and will <strong>never be shown again</strong>. Please record or communicate it
            securely.
          </div>
        </div>

        {/* Key Display Card */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 text-center space-y-2">
          <span className="text-2xs font-bold uppercase tracking-wider text-slate-400">
            16-Digit Laboratory License Key
          </span>
          <div className="font-mono text-xl sm:text-2xl font-extrabold tracking-widest text-slate-900 selection:bg-primary-100">
            {displayKey}
          </div>
          <p className="text-2xs text-slate-500">
            An activation instruction email has also been dispatched to{" "}
            <span className="font-semibold text-slate-700">{adminEmail}</span>.
          </p>
        </div>

        {/* Action Controls */}
        <div className="flex items-center gap-3 pt-2">
          <button
            type="button"
            onClick={handleCopy}
            className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-xs text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 shadow-2xs transition"
          >
            {copied ? (
              <>
                <Check className="w-4 h-4 text-emerald-600" />
                <span className="text-emerald-700">Copied to Clipboard!</span>
              </>
            ) : (
              <>
                <Copy className="w-4 h-4 text-slate-600" />
                <span>Copy 16-Digit Key</span>
              </>
            )}
          </button>

          <button
            type="button"
            onClick={onClose}
            className="flex-1 inline-flex items-center justify-center px-4 py-2.5 rounded-xl font-semibold text-xs text-white bg-primary-600 hover:bg-primary-700 shadow-sm transition"
          >
            I Have Saved This Key
          </button>
        </div>
      </div>
    </div>
  );
}
