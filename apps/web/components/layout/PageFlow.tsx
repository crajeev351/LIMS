"use client";

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";

/**
 * Lightweight GPU-composited route transition wrapper for portals that don't
 * mount DashboardShell (Customer Portal, Login, Invitations, Landing).
 */
export function PageFlow({ children, className }: { children: ReactNode; className?: string }) {
  const pathname = usePathname();
  return (
    <div key={pathname} className={`animate-page-flow ${className ?? ""}`}>
      {children}
    </div>
  );
}
