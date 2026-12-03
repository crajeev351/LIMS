"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowLeft } from "lucide-react";
import { LabGuard } from "@/modules/auth/LabGuard";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabNavItemsForRole, getLabRoleDisplayName } from "@/modules/lab/navigation";
import { useBillingMetadata } from "@/hooks/useBillingMetadata";

interface BillingShellProps {
  title: string;
  subtitle?: string;
  backHref?: string;
  backLabel?: string;
  actions?: ReactNode;
  children: ReactNode;
}

export function BillingShell({
  title,
  subtitle,
  backHref,
  backLabel,
  actions,
  children,
}: BillingShellProps) {
  const { user, laboratory, logout } = useLabAuth();
  const { settings } = useBillingMetadata();

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Finance"}
        navItems={getLabNavItemsForRole(user?.role, user?.roleName)}
        userFullName={user?.fullName || "Lab User"}
        userEmail={user?.email || ""}
        userRole={getLabRoleDisplayName(user?.role, user?.roleName)}
        onLogout={logout}
      >
        <div className="space-y-6">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="space-y-1">
              {backHref && (
                <Link
                  href={backHref}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-blue-700 hover:underline"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  <span>{backLabel || "Back"}</span>
                </Link>
              )}
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
                {settings?.currency_code && (
                  <span className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
                    {settings.currency_code} • {settings.timezone || "UTC"}
                  </span>
                )}
              </div>
              {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
            </div>
            {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
          </div>
          {children}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
