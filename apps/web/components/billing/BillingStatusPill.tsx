"use client";

import { useBillingMetadata } from "@/hooks/useBillingMetadata";
import { cn } from "@/lib/utils";

interface BillingStatusPillProps {
  workflowCode: string;
  stateCode?: string | null;
  className?: string;
}

export function BillingStatusPill({ workflowCode, stateCode, className }: BillingStatusPillProps) {
  const { getStateMeta } = useBillingMetadata();
  const { displayName, colors } = getStateMeta(workflowCode, stateCode);

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-tight",
        colors.bg,
        colors.text,
        colors.border,
        className
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full", colors.dot)} />
      <span>{displayName}</span>
    </span>
  );
}
