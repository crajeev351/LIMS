"use client";

import { useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useLabAuth } from "./LabAuthProvider";
import { LoadingSpinner } from "@/components/ui/LoadingState";
import { LabSuspendedPage } from "@/components/gatekeeper/LabSuspendedPage";
import { SubscriptionExpiredPage } from "@/components/gatekeeper/SubscriptionExpiredPage";

export function LabGuard({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { isAuthenticated, isLoading, isSuspended, isExpired, laboratory, subscription, logout } =
    useLabAuth();

  useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      router.replace("/login");
    }
  }, [isLoading, isAuthenticated, router]);

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#EDF0F3]/40">
        <LoadingSpinner size="lg" label="Validating laboratory credentials..." />
      </div>
    );
  }

  if (!isAuthenticated) {
    return null;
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
