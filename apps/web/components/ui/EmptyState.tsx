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
        "flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-xl border border-dashed border-line bg-white",
        className
      )}
    >
      <div className="w-12 h-12 rounded-xl bg-surface-muted border border-line text-ink-subtle flex items-center justify-center mb-3 ">
        {icon || <Inbox className="w-6 h-6 text-ink-subtle" />}
      </div>
      <h3 className="text-base font-semibold text-ink tracking-tight">{title}</h3>
      {description && <p className="mt-1 text-sm text-ink-subtle max-w-sm">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
