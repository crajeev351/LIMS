"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function LabLoginRedirect() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/login");
  }, [router]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-surface-muted/40">
      <div className="text-xs font-semibold text-ink-subtle">Redirecting to Unified Login...</div>
    </div>
  );
}
