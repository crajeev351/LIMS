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
    bg: "bg-status-info-tint",
    text: "text-primary",
    border: "border-primary/20",
    dot: "bg-primary",
  },
  PAID: {
    label: "Paid",
    bg: "bg-status-success-tint",
    text: "text-status-success-ink",
    border: "border-status-success/25",
    dot: "bg-status-success",
  },
  VERIFIED: {
    label: "Verified",
    bg: "bg-status-success-tint",
    text: "text-status-success-ink",
    border: "border-status-success/25",
    dot: "bg-status-success",
  },
  REDEEMED: {
    label: "Redeemed",
    bg: "bg-status-success-tint",
    text: "text-status-success-ink",
    border: "border-status-success/25",
    dot: "bg-status-success",
  },
  PENDING: {
    label: "Pending",
    bg: "bg-status-warning-tint",
    text: "text-status-warning-ink",
    border: "border-signal-yellow/45",
    dot: "bg-signal-yellow",
  },
  PENDING_ACTIVATION: {
    label: "Pending Activation",
    bg: "bg-status-warning-tint",
    text: "text-status-warning-ink",
    border: "border-signal-yellow/45",
    dot: "bg-signal-yellow",
  },
  PARTIALLY_PAID: {
    label: "Partially Paid",
    bg: "bg-status-warning-tint",
    text: "text-status-warning-ink",
    border: "border-signal-yellow/45",
    dot: "bg-signal-yellow",
  },
  EXPIRED: {
    label: "Expired",
    bg: "bg-status-error-tint",
    text: "text-status-error-ink",
    border: "border-status-error/25",
    dot: "bg-status-error",
  },
  OVERDUE: {
    label: "Overdue",
    bg: "bg-status-error-tint",
    text: "text-status-error-ink",
    border: "border-status-error/25",
    dot: "bg-status-error",
  },
  SUSPENDED: {
    label: "Suspended",
    bg: "bg-status-error-tint",
    text: "text-status-error-ink",
    border: "border-status-error/25",
    dot: "bg-status-error",
  },
  FAILED: {
    label: "Failed",
    bg: "bg-status-error-tint",
    text: "text-status-error-ink",
    border: "border-status-error/25",
    dot: "bg-status-error",
  },
  REVOKED: {
    label: "Revoked",
    bg: "bg-surface-muted",
    text: "text-ink-muted",
    border: "border-line-strong",
    dot: "bg-ink-subtle",
  },
  CANCELLED: {
    label: "Cancelled",
    bg: "bg-surface-muted",
    text: "text-ink-muted",
    border: "border-line-strong",
    dot: "bg-ink-subtle",
  },
  NOT_INVITED: {
    label: "Not Invited",
    bg: "bg-surface-muted",
    text: "text-ink-muted",
    border: "border-line-strong",
    dot: "bg-ink-subtle",
  },
  INVITED: {
    label: "Invite Sent",
    bg: "bg-status-warning-tint",
    text: "text-status-warning-ink",
    border: "border-signal-yellow/45",
    dot: "bg-signal-yellow",
  },
  RECEIVED: {
    label: "Received",
    bg: "bg-status-info-tint",
    text: "text-primary",
    border: "border-primary/20",
    dot: "bg-primary",
  },
  SCHEDULED: {
    label: "Scheduled",
    bg: "bg-surface-muted",
    text: "text-ink",
    border: "border-line-strong",
    dot: "bg-primary",
  },
  IN_PROGRESS: {
    label: "In Progress",
    bg: "bg-status-info-tint",
    text: "text-primary",
    border: "border-primary/20",
    dot: "bg-primary",
  },
  COMPLETED: {
    label: "Completed",
    bg: "bg-status-success-tint",
    text: "text-status-success-ink",
    border: "border-status-success/25",
    dot: "bg-status-success",
  },
  APPROVED: {
    label: "Approved",
    bg: "bg-status-success-tint",
    text: "text-status-success-ink",
    border: "border-status-success/25",
    dot: "bg-status-success",
  },
  ACCEPTED: {
    label: "Accepted",
    bg: "bg-status-success-tint",
    text: "text-status-success-ink",
    border: "border-status-success/25",
    dot: "bg-status-success",
  },
  RELEASED: {
    label: "Released",
    bg: "bg-status-success-tint",
    text: "text-status-success-ink",
    border: "border-status-success/25",
    dot: "bg-status-success",
  },
  QUALITY_VERIFIED: {
    label: "Quality Verified",
    bg: "bg-status-success-tint",
    text: "text-status-success-ink",
    border: "border-status-success/25",
    dot: "bg-status-success",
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
    bg: "bg-surface-muted",
    text: "text-ink-muted",
    border: "border-line",
    dot: "bg-ink-subtle",
  };

  const displayLabel = label || config.label;

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 font-medium rounded-md border tracking-wide whitespace-nowrap transition-colors duration-100",
        config.bg,
        config.text,
        config.border,
        size === "sm" ? "px-2 py-0.5 text-[11px] leading-4" : "px-2.5 py-0.5 text-xs leading-5",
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
