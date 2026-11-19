"use client";

import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";
import { AlertCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export interface FormCheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: ReactNode;
  error?: string;
  helperText?: string;
}

export const FormCheckbox = forwardRef<HTMLInputElement, FormCheckboxProps>(
  ({ className, label, error, helperText, id, ...props }, ref) => {
    const checkboxId = id || `cb_${Math.random().toString(36).substring(2, 8)}`;

    return (
      <div className="space-y-1">
        <label htmlFor={checkboxId} className="flex items-start gap-2.5 cursor-pointer select-none">
          <input
            id={checkboxId}
            ref={ref}
            type="checkbox"
            className={cn(
              "mt-0.5 h-4 w-4 rounded border-[#EDF0F3] text-[#003EED] focus:ring-[#003EED]/20 transition cursor-pointer accent-[#003EED]",
              error && "border-[#EF4444]",
              className
            )}
            {...props}
          />
          <span className="text-xs text-[#0E0E0F] leading-normal">{label}</span>
        </label>
        {error ? (
          <div className="flex items-center gap-1 text-xs text-[#EF4444] font-medium pl-6">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span>{error}</span>
          </div>
        ) : helperText ? (
          <p className="text-xs text-[#8794A2] pl-6">{helperText}</p>
        ) : null}
      </div>
    );
  }
);

FormCheckbox.displayName = "FormCheckbox";
