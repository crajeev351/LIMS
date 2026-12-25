"use client";

import { forwardRef, type TextareaHTMLAttributes } from "react";
import { AlertCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export interface FormTextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  error?: string;
  helperText?: string;
}

export const FormTextarea = forwardRef<HTMLTextAreaElement, FormTextareaProps>(
  ({ className, label, error, helperText, id, rows = 3, ...props }, ref) => {
    const textareaId = id || (label ? label.toLowerCase().replace(/\s+/g, "-") : undefined);

    return (
      <div className="w-full space-y-1.5">
        {label && (
          <label
            htmlFor={textareaId}
            className="block text-xs font-semibold text-ink uppercase tracking-wider"
          >
            {label} {props.required && <span className="text-status-error">*</span>}
          </label>
        )}
        <textarea
          id={textareaId}
          ref={ref}
          rows={rows}
          className={cn(
            "w-full rounded-lg border bg-white px-3.5 py-2 text-sm text-ink placeholder:text-ink-subtle transition-colors ",
            "focus:outline-none focus:ring-2",
            error
              ? "border-status-error focus:border-status-error focus:ring-status-error/20 text-status-error"
              : "border-line focus:border-primary focus:ring-primary/20",
            props.disabled && "bg-surface-muted text-ink-subtle cursor-not-allowed",
            className
          )}
          {...props}
        />
        {error ? (
          <div className="flex items-center gap-1 text-xs text-status-error font-medium">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span>{error}</span>
          </div>
        ) : helperText ? (
          <p className="text-xs text-ink-subtle">{helperText}</p>
        ) : null}
      </div>
    );
  }
);

FormTextarea.displayName = "FormTextarea";
