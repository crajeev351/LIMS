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
    <div className={cn("flex items-center justify-center gap-2 text-slate-500", className)}>
      <Loader2 className={cn("animate-spin text-primary-600", sizeClass)} />
      {label && <span className="text-sm font-medium text-slate-600">{label}</span>}
    </div>
  );
}

export function SkeletonCard({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "rounded-xl border border-slate-200/70 bg-white/60 p-6 backdrop-blur-sm animate-pulse space-y-4",
        className
      )}
    >
      <div className="flex items-center justify-between">
        <div className="h-4 w-28 bg-slate-200/80 rounded" />
        <div className="h-8 w-8 bg-slate-200/80 rounded-lg" />
      </div>
      <div className="h-8 w-36 bg-slate-200/80 rounded" />
      <div className="h-3 w-48 bg-slate-200/60 rounded" />
    </div>
  );
}

export function SkeletonTableRow({ columns = 5 }: { columns?: number }) {
  return (
    <tr className="border-b border-slate-100 animate-pulse">
      {Array.from({ length: columns }).map((_, idx) => (
        <td key={idx} className="py-4 px-4">
          <div className="h-4 bg-slate-200/70 rounded w-full max-w-[120px]" />
        </td>
      ))}
    </tr>
  );
}
