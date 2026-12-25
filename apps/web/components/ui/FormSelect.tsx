"use client";

import { forwardRef, type SelectHTMLAttributes } from "react";
import { AlertCircle, ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

export interface FormSelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface FormSelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  error?: string;
  helperText?: string;
  options: FormSelectOption[];
  placeholder?: string;
}

export const FormSelect = forwardRef<HTMLSelectElement, FormSelectProps>(
  ({ className, label, error, helperText, options, placeholder, id, ...props }, ref) => {
    const selectId = id || (label ? label.toLowerCase().replace(/\s+/g, "-") : undefined);

    return (
      <div className="w-full space-y-1.5">
        {label && (
          <label
            htmlFor={selectId}
            className="block text-xs font-semibold text-ink uppercase tracking-wider"
          >
            {label} {props.required && <span className="text-status-error">*</span>}
          </label>
        )}
        <div className="relative rounded-lg ">
          <select
            id={selectId}
            ref={ref}
            className={cn(
              "w-full appearance-none rounded-lg border bg-white px-3.5 py-2 pr-10 text-sm text-ink transition-colors",
              "focus:outline-none focus:ring-2",
              error
                ? "border-status-error focus:border-status-error focus:ring-status-error/20 text-status-error"
                : "border-line focus:border-primary focus:ring-primary/20",
              props.disabled && "bg-surface-muted text-ink-subtle cursor-not-allowed",
              className
            )}
            {...props}
          >
            {placeholder && (
              <option value="" disabled>
                {placeholder}
              </option>
            )}
            {options.map((opt) => (
              <option key={opt.value} value={opt.value} disabled={opt.disabled}>
                {opt.label}
              </option>
            ))}
          </select>
          <div className="absolute inset-y-0 right-0 pr-3 flex items-center pointer-events-none text-ink-subtle">
            <ChevronDown className="w-4 h-4" />
          </div>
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

FormSelect.displayName = "FormSelect";
