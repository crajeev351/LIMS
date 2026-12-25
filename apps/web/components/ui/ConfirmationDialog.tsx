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
      {/* Scrim Backdrop Overlay */}
      <div
        className="fixed inset-0 bg-ink/45 animate-fade-in-soft"
        onClick={() => !isLoading && onClose()}
      />

      {/* Modal Card */}
      <div className="relative w-full max-w-lg rounded-2xl border border-line bg-white p-6 shadow-2xl z-10 animate-modal-pop">
        {/* Header */}
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div
              className={cn(
                "w-10 h-10 rounded-xl flex items-center justify-center shrink-0 border ",
                variant === "danger"
                  ? "bg-status-error/10 border-status-error/30 text-status-error"
                  : "bg-primary/10 border-primary/30 text-primary"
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
              <h3 className="text-lg font-bold text-ink tracking-tight">{title}</h3>
              <p className="text-xs text-ink-subtle mt-0.5">Authorization Required</p>
            </div>
          </div>
          <button
            type="button"
            disabled={isLoading}
            onClick={onClose}
            className="text-ink-subtle hover:text-ink p-1 rounded-lg hover:bg-surface-muted transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Description Body */}
        <p className="mt-4 text-sm text-ink leading-relaxed">{description}</p>

        {/* Inputs (Reason / Password) */}
        <div className="mt-4 space-y-3">
          {requireReason && (
            <div>
              <label className="block text-xs font-semibold text-ink uppercase tracking-wider mb-1">
                Reason / Justification <span className="text-status-error">*</span>
              </label>
              <textarea
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={3}
                placeholder={reasonPlaceholder}
                disabled={isLoading}
                className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink placeholder:text-ink-subtle focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
              />
            </div>
          )}

          {requirePassword && (
            <div>
              <label className="block text-xs font-semibold text-ink uppercase tracking-wider mb-1 flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5 text-ink-subtle" />
                <span>Confirm Your Password</span> <span className="text-status-error">*</span>
              </label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={passwordPlaceholder}
                disabled={isLoading}
                className="w-full rounded-lg border border-line bg-white px-3 py-2 text-sm text-ink placeholder:text-ink-subtle focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
              />
            </div>
          )}

          {error && (
            <div className="p-2.5 rounded-lg bg-status-error/10 border border-status-error/30 text-xs text-status-error font-medium">
              {error}
            </div>
          )}
        </div>

        {/* Actions Footer */}
        <div className="mt-6 flex items-center justify-end gap-3 pt-4 border-t border-line">
          <button
            type="button"
            disabled={isLoading}
            onClick={onClose}
            className="px-4 py-2 rounded-xl text-sm font-semibold text-ink bg-white border border-line hover:bg-surface-muted transition "
          >
            {cancelText}
          </button>
          <button
            type="button"
            disabled={isLoading}
            onClick={handleConfirm}
            className={cn(
              "px-4 py-2 rounded-xl text-sm font-semibold text-white  transition flex items-center gap-2",
              variant === "danger"
                ? "bg-status-error hover:bg-status-error focus:ring-status-error/20"
                : "bg-primary hover:bg-primary-700 focus:ring-primary/20"
            )}
          >
            {isLoading ? "Authorizing..." : confirmText}
          </button>
        </div>
      </div>
    </div>
  );
}
