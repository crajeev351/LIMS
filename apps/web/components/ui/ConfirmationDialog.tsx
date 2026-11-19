"use client";

import { useState, type ReactNode } from "react";
import { AlertTriangle, Lock, ShieldAlert, X } from "lucide-react";
import { cn } from "@/lib/utils";

interface ConfirmationDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: (data: { reason?: string; confirmationPassword?: string }) => void | Promise<void>;
  title: string;
  description: string;
  confirmText?: string;
  cancelText?: string;
  variant?: "primary" | "danger";
  requireReason?: boolean;
  reasonPlaceholder?: string;
  requirePassword?: boolean;
  passwordPlaceholder?: string;
  isLoading?: boolean;
  icon?: ReactNode;
}

export function ConfirmationDialog({
  isOpen,
  onClose,
  onConfirm,
  title,
  description,
  confirmText = "Confirm Action",
  cancelText = "Cancel",
  variant = "primary",
  requireReason = false,
  reasonPlaceholder = "Provide a detailed justification for this action...",
  requirePassword = false,
  passwordPlaceholder = "Re-enter your password to authorize...",
  isLoading = false,
  icon,
}: ConfirmationDialogProps) {
  const [reason, setReason] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleConfirm = async () => {
    setError(null);
    if (requireReason && !reason.trim()) {
      setError("A justification reason is mandatory for this operation.");
      return;
    }
    if (requirePassword && !password) {
      setError("Password confirmation is required to proceed.");
      return;
    }

    try {
      await onConfirm({
        reason: reason.trim() || undefined,
        confirmationPassword: password || undefined,
      });
      setReason("");
      setPassword("");
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to execute confirmed action");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      {/* Frosted Backdrop Overlay */}
      <div
        className="fixed inset-0 bg-[#0E0E0F]/40 backdrop-blur-sm transition-opacity"
        onClick={() => !isLoading && onClose()}
      />

      {/* Modern Glass Modal Card */}
      <div className="relative w-full max-w-lg rounded-2xl border border-[#EDF0F3] bg-white p-6 shadow-2xl backdrop-blur-2xl z-10 animate-in fade-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div
              className={cn(
                "w-10 h-10 rounded-xl flex items-center justify-center shrink-0 border shadow-xs",
                variant === "danger"
                  ? "bg-[#EF4444]/10 border-[#EF4444]/30 text-[#EF4444]"
                  : "bg-[#003EED]/10 border-[#003EED]/30 text-[#003EED]"
              )}
            >
              {icon ||
                (variant === "danger" ? (
                  <ShieldAlert className="w-5 h-5" />
                ) : (
                  <AlertTriangle className="w-5 h-5" />
                ))}
            </div>
            <div>
              <h3 className="text-lg font-bold text-[#0E0E0F] tracking-tight">{title}</h3>
              <p className="text-xs text-[#8794A2] mt-0.5">Authorization Required</p>
            </div>
          </div>
          <button
            type="button"
            disabled={isLoading}
            onClick={onClose}
            className="text-[#8794A2] hover:text-[#0E0E0F] p-1 rounded-lg hover:bg-[#EDF0F3] transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Description Body */}
        <p className="mt-4 text-sm text-[#0E0E0F] leading-relaxed">{description}</p>

        {/* Inputs (Reason / Password) */}
        <div className="mt-4 space-y-3">
          {requireReason && (
            <div>
              <label className="block text-xs font-semibold text-[#0E0E0F] uppercase tracking-wider mb-1">
                Reason / Justification <span className="text-[#EF4444]">*</span>
              </label>
              <textarea
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={3}
                placeholder={reasonPlaceholder}
                disabled={isLoading}
                className="w-full rounded-lg border border-[#EDF0F3] bg-white px-3 py-2 text-sm text-[#0E0E0F] placeholder:text-[#8794A2] focus:border-[#003EED] focus:outline-none focus:ring-2 focus:ring-[#003EED]/20"
              />
            </div>
          )}

          {requirePassword && (
            <div>
              <label className="block text-xs font-semibold text-[#0E0E0F] uppercase tracking-wider mb-1 flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5 text-[#8794A2]" />
                <span>Confirm Your Password</span> <span className="text-[#EF4444]">*</span>
              </label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={passwordPlaceholder}
                disabled={isLoading}
                className="w-full rounded-lg border border-[#EDF0F3] bg-white px-3 py-2 text-sm text-[#0E0E0F] placeholder:text-[#8794A2] focus:border-[#003EED] focus:outline-none focus:ring-2 focus:ring-[#003EED]/20"
              />
            </div>
          )}

          {error && (
            <div className="p-2.5 rounded-lg bg-[#EF4444]/10 border border-[#EF4444]/30 text-xs text-[#EF4444] font-medium">
              {error}
            </div>
          )}
        </div>

        {/* Actions Footer */}
        <div className="mt-6 flex items-center justify-end gap-3 pt-4 border-t border-[#EDF0F3]">
          <button
            type="button"
            disabled={isLoading}
            onClick={onClose}
            className="px-4 py-2 rounded-xl text-sm font-semibold text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:bg-[#EDF0F3] transition shadow-2xs"
          >
            {cancelText}
          </button>
          <button
            type="button"
            disabled={isLoading}
            onClick={handleConfirm}
            className={cn(
              "px-4 py-2 rounded-xl text-sm font-semibold text-white shadow-xs transition flex items-center gap-2",
              variant === "danger"
                ? "bg-[#EF4444] hover:bg-[#B91C1C] focus:ring-[#EF4444]/20"
                : "bg-[#003EED] hover:bg-[#0033C7] focus:ring-[#003EED]/20"
            )}
          >
            {isLoading ? "Authorizing..." : confirmText}
          </button>
        </div>
      </div>
    </div>
  );
}
