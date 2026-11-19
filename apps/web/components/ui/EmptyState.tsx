import type { ReactNode } from "react";
import { Inbox } from "lucide-react";
import { cn } from "@/lib/utils";

interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}

export function EmptyState({ icon, title, description, action, className }: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-xl border border-dashed border-[#EDF0F3] bg-white",
        className
      )}
    >
      <div className="w-12 h-12 rounded-xl bg-[#EDF0F3] border border-[#EDF0F3] text-[#8794A2] flex items-center justify-center mb-3 shadow-xs">
        {icon || <Inbox className="w-6 h-6 text-[#8794A2]" />}
      </div>
      <h3 className="text-base font-semibold text-[#0E0E0F] tracking-tight">{title}</h3>
      {description && <p className="mt-1 text-sm text-[#8794A2] max-w-sm">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
