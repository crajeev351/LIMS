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
            className="block text-xs font-semibold text-[#0E0E0F] uppercase tracking-wider"
          >
            {label} {props.required && <span className="text-[#EF4444]">*</span>}
          </label>
        )}
        <textarea
          id={textareaId}
          ref={ref}
          rows={rows}
          className={cn(
            "w-full rounded-lg border bg-white px-3.5 py-2 text-sm text-[#0E0E0F] placeholder:text-[#8794A2] transition-colors shadow-2xs",
            "focus:outline-none focus:ring-2",
            error
              ? "border-[#EF4444] focus:border-[#EF4444] focus:ring-[#EF4444]/20 text-[#EF4444]"
              : "border-[#EDF0F3] focus:border-[#003EED] focus:ring-[#003EED]/20",
            props.disabled && "bg-[#EDF0F3] text-[#8794A2] cursor-not-allowed",
            className
          )}
          {...props}
        />
        {error ? (
          <div className="flex items-center gap-1 text-xs text-[#EF4444] font-medium">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span>{error}</span>
          </div>
        ) : helperText ? (
          <p className="text-xs text-[#8794A2]">{helperText}</p>
        ) : null}
      </div>
    );
  }
);

FormTextarea.displayName = "FormTextarea";
