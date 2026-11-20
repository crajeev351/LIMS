"use client";

import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { CounterIntakeConsole } from "@/components/lab/inward/CounterIntakeConsole";

export default function NewInwardPage() {
  const { user, logout } = useLabAuth();

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Lab Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <CounterIntakeConsole />
      </DashboardShell>
    </LabGuard>
  );
}
