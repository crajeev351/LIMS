import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

interface LoadingSpinnerProps {
  size?: "sm" | "md" | "lg";
  className?: string;
  label?: string;
}

export function LoadingSpinner({ size = "md", className, label }: LoadingSpinnerProps) {
  const sizeClass = {
    sm: "w-4 h-4",
    md: "w-6 h-6",
    lg: "w-8 h-8",
  }[size];

  return (
    <div className={cn("flex items-center justify-center gap-2 text-ink-subtle", className)}>
      <Loader2 className={cn("animate-spin text-primary", sizeClass)} />
      {label && <span className="text-sm font-medium text-ink">{label}</span>}
    </div>
  );
}

export function SkeletonCard({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "rounded-xl border border-line bg-white p-6 animate-pulse space-y-4",
        className
      )}
    >
      <div className="flex items-center justify-between">
        <div className="h-4 w-28 bg-surface-muted rounded" />
        <div className="h-8 w-8 bg-surface-muted rounded-lg" />
      </div>
      <div className="h-8 w-36 bg-surface-muted rounded" />
      <div className="h-3 w-48 bg-surface-muted rounded" />
    </div>
  );
}

export function SkeletonTableRow({ columns = 5 }: { columns?: number }) {
  return (
    <tr className="border-b border-line animate-pulse">
      {Array.from({ length: columns }).map((_, idx) => (
        <td key={idx} className="py-4 px-4">
          <div className="h-4 bg-surface-muted rounded w-full max-w-[120px]" />
        </td>
      ))}
    </tr>
  );
}
