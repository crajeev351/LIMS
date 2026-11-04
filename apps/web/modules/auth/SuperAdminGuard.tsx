"use client";

import { useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useSuperAdminAuth } from "./SuperAdminAuthProvider";
import { LoadingSpinner } from "@/components/ui/LoadingState";

export function SuperAdminGuard({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { isAuthenticated, isLoading, admin } = useSuperAdminAuth();

  useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      router.push("/super-admin/login");
    }
  }, [isLoading, isAuthenticated, router]);

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <LoadingSpinner size="lg" label="Authenticating Super Admin session..." />
      </div>
    );
  }

  if (!isAuthenticated || !admin) {
    return null;
  }

  return <>{children}</>;
}
