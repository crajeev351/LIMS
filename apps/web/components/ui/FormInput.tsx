"use client";

import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";
import { AlertCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export interface FormInputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  error?: string;
  helperText?: string;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

export const FormInput = forwardRef<HTMLInputElement, FormInputProps>(
  ({ className, label, error, helperText, leftIcon, rightIcon, id, ...props }, ref) => {
    const inputId = id || (label ? label.toLowerCase().replace(/\s+/g, "-") : undefined);

    return (
      <div className="w-full space-y-1.5">
        {label && (
          <label
            htmlFor={inputId}
            className="block text-xs font-semibold text-ink uppercase tracking-wider"
          >
            {label} {props.required && <span className="text-status-error">*</span>}
          </label>
        )}
        <div className="relative rounded-lg ">
          {leftIcon && (
            <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-ink-subtle">
              {leftIcon}
            </div>
          )}
          <input
            id={inputId}
            ref={ref}
            className={cn(
              "w-full rounded-lg border bg-white px-3.5 py-2 text-sm text-ink placeholder:text-ink-subtle transition-colors",
              "focus:outline-none focus:ring-2",
              error
                ? "border-status-error focus:border-status-error focus:ring-status-error/20 text-status-error"
                : "border-line focus:border-primary focus:ring-primary/20",
              leftIcon && "pl-9",
              rightIcon && "pr-9",
              props.disabled && "bg-surface-muted text-ink-subtle cursor-not-allowed",
              className
            )}
            {...props}
          />
          {rightIcon && (
            <div className="absolute inset-y-0 right-0 pr-3 flex items-center text-ink-subtle">
              {rightIcon}
            </div>
          )}
        </div>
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

FormInput.displayName = "FormInput";
