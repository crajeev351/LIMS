import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export type BadgeVariant =
  | "ACTIVE"
  | "PAID"
  | "VERIFIED"
  | "REDEEMED"
  | "PENDING"
  | "PENDING_ACTIVATION"
  | "PARTIALLY_PAID"
  | "EXPIRED"
  | "OVERDUE"
  | "SUSPENDED"
  | "FAILED"
  | "REVOKED"
  | "CANCELLED";

interface StatusBadgeProps {
  status: string;
  variant?: BadgeVariant;
  label?: string;
  className?: string;
  icon?: ReactNode;
  size?: "sm" | "md";
}

const statusConfig: Record<
  string,
  { label: string; bg: string; text: string; border: string; dot: string }
> = {
  ACTIVE: {
    label: "Active",
    bg: "bg-[#003EED]/10",
    text: "text-[#003EED]",
    border: "border-[#003EED]/30",
    dot: "bg-[#003EED]",
  },
  PAID: {
    label: "Paid",
    bg: "bg-[#10B981]/10",
    text: "text-[#047857]",
    border: "border-[#10B981]/30",
    dot: "bg-[#10B981]",
  },
  VERIFIED: {
    label: "Verified",
    bg: "bg-[#10B981]/10",
    text: "text-[#047857]",
    border: "border-[#10B981]/30",
    dot: "bg-[#10B981]",
  },
  REDEEMED: {
    label: "Redeemed",
    bg: "bg-[#10B981]/10",
    text: "text-[#047857]",
    border: "border-[#10B981]/30",
    dot: "bg-[#10B981]",
  },
  PENDING: {
    label: "Pending",
    bg: "bg-[#FDC603]/15",
    text: "text-[#92400E]",
    border: "border-[#FDC603]/40",
    dot: "bg-[#FDC603]",
  },
  PENDING_ACTIVATION: {
    label: "Pending Activation",
    bg: "bg-[#FDC603]/15",
    text: "text-[#92400E]",
    border: "border-[#FDC603]/40",
    dot: "bg-[#FDC603]",
  },
  PARTIALLY_PAID: {
    label: "Partially Paid",
    bg: "bg-[#FDC603]/15",
    text: "text-[#92400E]",
    border: "border-[#FDC603]/40",
    dot: "bg-[#FDC603]",
  },
  EXPIRED: {
    label: "Expired",
    bg: "bg-[#EF4444]/10",
    text: "text-[#B91C1C]",
    border: "border-[#EF4444]/30",
    dot: "bg-[#EF4444]",
  },
  OVERDUE: {
    label: "Overdue",
    bg: "bg-[#EF4444]/10",
    text: "text-[#B91C1C]",
    border: "border-[#EF4444]/30",
    dot: "bg-[#EF4444]",
  },
  SUSPENDED: {
    label: "Suspended",
    bg: "bg-[#EF4444]/10",
    text: "text-[#B91C1C]",
    border: "border-[#EF4444]/30",
    dot: "bg-[#EF4444]",
  },
  FAILED: {
    label: "Failed",
    bg: "bg-[#EF4444]/10",
    text: "text-[#B91C1C]",
    border: "border-[#EF4444]/30",
    dot: "bg-[#EF4444]",
  },
  REVOKED: {
    label: "Revoked",
    bg: "bg-[#EDF0F3]",
    text: "text-[#475569]",
    border: "border-[#8794A2]/30",
    dot: "bg-[#8794A2]",
  },
  CANCELLED: {
    label: "Cancelled",
    bg: "bg-[#EDF0F3]",
    text: "text-[#475569]",
    border: "border-[#8794A2]/30",
    dot: "bg-[#8794A2]",
  },
  NOT_INVITED: {
    label: "Not Invited",
    bg: "bg-slate-100",
    text: "text-slate-600",
    border: "border-slate-200",
    dot: "bg-slate-400",
  },
  INVITED: {
    label: "Invite Sent",
    bg: "bg-[#FDC603]/15",
    text: "text-[#92400E]",
    border: "border-[#FDC603]/40",
    dot: "bg-[#FDC603]",
  },
  RECEIVED: {
    label: "Received",
    bg: "bg-indigo-50",
    text: "text-indigo-700",
    border: "border-indigo-200",
    dot: "bg-indigo-500",
  },
  SCHEDULED: {
    label: "Scheduled",
    bg: "bg-sky-50",
    text: "text-sky-700",
    border: "border-sky-200",
    dot: "bg-sky-500",
  },
  IN_PROGRESS: {
    label: "In Progress",
    bg: "bg-[#003EED]/10",
    text: "text-[#003EED]",
    border: "border-[#003EED]/30",
    dot: "bg-[#003EED]",
  },
  COMPLETED: {
    label: "Completed",
    bg: "bg-[#10B981]/10",
    text: "text-[#047857]",
    border: "border-[#10B981]/30",
    dot: "bg-[#10B981]",
  },
  APPROVED: {
    label: "Approved",
    bg: "bg-[#10B981]/10",
    text: "text-[#047857]",
    border: "border-[#10B981]/30",
    dot: "bg-[#10B981]",
  },
  ACCEPTED: {
    label: "Accepted",
    bg: "bg-[#10B981]/10",
    text: "text-[#047857]",
    border: "border-[#10B981]/30",
    dot: "bg-[#10B981]",
  },
};

export function StatusBadge({
  status,
  variant,
  label,
  className,
  icon,
  size = "md",
}: StatusBadgeProps) {
  const key = (variant || status || "").toUpperCase();
  const config = statusConfig[key] || {
    label: status,
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-200",
    dot: "bg-slate-400",
  };

  const displayLabel = label || config.label;

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 font-medium rounded-full border backdrop-blur-sm tracking-wide shadow-2xs transition-colors",
        config.bg,
        config.text,
        config.border,
        size === "sm" ? "px-2 py-0.5 text-2xs" : "px-2.5 py-1 text-xs",
        className
      )}
    >
      {icon ? (
        <span className="w-3 h-3 flex items-center justify-center">{icon}</span>
      ) : (
        <span className={cn("w-1.5 h-1.5 rounded-full shrink-0", config.dot)} />
      )}
      <span>{displayLabel}</span>
    </span>
  );
}
