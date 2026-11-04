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
    bg: "bg-emerald-50/80",
    text: "text-emerald-700",
    border: "border-emerald-200/80",
    dot: "bg-emerald-500",
  },
  PAID: {
    label: "Paid",
    bg: "bg-emerald-50/80",
    text: "text-emerald-700",
    border: "border-emerald-200/80",
    dot: "bg-emerald-500",
  },
  VERIFIED: {
    label: "Verified",
    bg: "bg-emerald-50/80",
    text: "text-emerald-700",
    border: "border-emerald-200/80",
    dot: "bg-emerald-500",
  },
  REDEEMED: {
    label: "Redeemed",
    bg: "bg-blue-50/80",
    text: "text-blue-700",
    border: "border-blue-200/80",
    dot: "bg-blue-500",
  },
  PENDING: {
    label: "Pending",
    bg: "bg-amber-50/80",
    text: "text-amber-700",
    border: "border-amber-200/80",
    dot: "bg-amber-500",
  },
  PENDING_ACTIVATION: {
    label: "Pending Activation",
    bg: "bg-amber-50/80",
    text: "text-amber-700",
    border: "border-amber-200/80",
    dot: "bg-amber-500",
  },
  PARTIALLY_PAID: {
    label: "Partially Paid",
    bg: "bg-amber-50/80",
    text: "text-amber-700",
    border: "border-amber-200/80",
    dot: "bg-amber-500",
  },
  EXPIRED: {
    label: "Expired",
    bg: "bg-rose-50/80",
    text: "text-rose-700",
    border: "border-rose-200/80",
    dot: "bg-rose-500",
  },
  OVERDUE: {
    label: "Overdue",
    bg: "bg-rose-50/80",
    text: "text-rose-700",
    border: "border-rose-200/80",
    dot: "bg-rose-500",
  },
  SUSPENDED: {
    label: "Suspended",
    bg: "bg-rose-50/80",
    text: "text-rose-700",
    border: "border-rose-200/80",
    dot: "bg-rose-500",
  },
  FAILED: {
    label: "Failed",
    bg: "bg-rose-50/80",
    text: "text-rose-700",
    border: "border-rose-200/80",
    dot: "bg-rose-500",
  },
  REVOKED: {
    label: "Revoked",
    bg: "bg-slate-100/90",
    text: "text-slate-600",
    border: "border-slate-200",
    dot: "bg-slate-400",
  },
  CANCELLED: {
    label: "Cancelled",
    bg: "bg-slate-100/90",
    text: "text-slate-600",
    border: "border-slate-200",
    dot: "bg-slate-400",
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
