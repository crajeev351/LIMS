"use client";

import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useLabAuth } from "./LabAuthProvider";
import { LoadingSpinner } from "@/components/ui/LoadingState";
import { LabSuspendedPage } from "@/components/gatekeeper/LabSuspendedPage";
import { SubscriptionExpiredPage } from "@/components/gatekeeper/SubscriptionExpiredPage";
import { canAccessLabPath, getLabPortalHome } from "@/modules/lab/navigation";

export function LabGuard({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname() || "/";
  const {
    user,
    isAuthenticated,
    isLoading,
    isSuspended,
    isExpired,
    laboratory,
    subscription,
    logout,
  } = useLabAuth();

  const isRoleAuthorized = !user || canAccessLabPath(user.role, pathname, user.roleName);

  useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      router.replace("/login");
      return;
    }
    if (
      !isLoading &&
      isAuthenticated &&
      user &&
      !canAccessLabPath(user.role, pathname, user.roleName)
    ) {
      router.replace(getLabPortalHome(user.role, user.roleName));
    }
  }, [isLoading, isAuthenticated, user, pathname, router]);

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-surface-muted/40">
        <LoadingSpinner size="lg" label="Validating laboratory credentials..." />
      </div>
    );
  }

  if (!isAuthenticated || !isRoleAuthorized) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-surface-muted/40">
        <LoadingSpinner size="lg" label="Redirecting to your workspace..." />
      </div>
    );
  }

  // Gatekeeper Fallback: Lab Suspended
  if (isSuspended) {
    return (
      <LabSuspendedPage laboratoryName={laboratory?.name || "Your Laboratory"} onLogout={logout} />
    );
  }

  // Gatekeeper Fallback: Subscription Expired
  if (isExpired) {
    return (
      <SubscriptionExpiredPage
        laboratoryName={laboratory?.name || "Your Laboratory"}
        planName={subscription?.plan_name || "Diagnostic Tier"}
        endDate={subscription?.end_date}
        onLogout={logout}
      />
    );
  }

  return <>{children}</>;
}
