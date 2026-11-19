"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function SuperAdminSettingsRedirect() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/super-admin/master-settings");
  }, [router]);

  return null;
}
