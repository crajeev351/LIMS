"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function SuperAdminLoginRedirect() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/login");
  }, [router]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#EDF0F3]/40">
      <div className="text-xs font-semibold text-[#8794A2]">Redirecting to Unified Login...</div>
    </div>
  );
}
