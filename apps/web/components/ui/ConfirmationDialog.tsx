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
        className="fixed inset-0 bg-slate-900/30 backdrop-blur-sm transition-opacity"
        onClick={() => !isLoading && onClose()}
      />

      {/* Modern Glass Modal Card */}
      <div className="relative w-full max-w-lg rounded-2xl border border-slate-200 bg-white/95 p-6 shadow-2xl backdrop-blur-2xl z-10 animate-in fade-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div
              className={cn(
                "w-10 h-10 rounded-xl flex items-center justify-center shrink-0 border shadow-xs",
                variant === "danger"
                  ? "bg-rose-50 border-rose-200 text-rose-600"
                  : "bg-blue-50 border-blue-200 text-primary-600"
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
              <h3 className="text-lg font-bold text-slate-900 tracking-tight">{title}</h3>
              <p className="text-xs text-slate-500 mt-0.5">Authorization Required</p>
            </div>
          </div>
          <button
            type="button"
            disabled={isLoading}
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 p-1 rounded-lg hover:bg-slate-100 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Description Body */}
        <p className="mt-4 text-sm text-slate-600 leading-relaxed">{description}</p>

        {/* Inputs (Reason / Password) */}
        <div className="mt-4 space-y-3">
          {requireReason && (
            <div>
              <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1">
                Reason / Justification <span className="text-rose-500">*</span>
              </label>
              <textarea
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={3}
                placeholder={reasonPlaceholder}
                disabled={isLoading}
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
              />
            </div>
          )}

          {requirePassword && (
            <div>
              <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1 flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5 text-slate-500" />
                <span>Confirm Your Password</span> <span className="text-rose-500">*</span>
              </label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={passwordPlaceholder}
                disabled={isLoading}
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
              />
            </div>
          )}

          {error && (
            <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700 font-medium">
              {error}
            </div>
          )}
        </div>

        {/* Actions Footer */}
        <div className="mt-6 flex items-center justify-end gap-3 pt-4 border-t border-slate-100">
          <button
            type="button"
            disabled={isLoading}
            onClick={onClose}
            className="px-4 py-2 rounded-lg text-sm font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 transition"
          >
            {cancelText}
          </button>
          <button
            type="button"
            disabled={isLoading}
            onClick={handleConfirm}
            className={cn(
              "px-4 py-2 rounded-lg text-sm font-semibold text-white shadow-xs transition flex items-center gap-2",
              variant === "danger"
                ? "bg-rose-600 hover:bg-rose-700 focus:ring-rose-500/20"
                : "bg-primary-600 hover:bg-primary-700 focus:ring-primary-500/20"
            )}
          >
            {isLoading ? "Authorizing..." : confirmText}
          </button>
        </div>
      </div>
    </div>
  );
}
