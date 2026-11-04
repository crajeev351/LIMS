import type { ReactNode } from "react";
import { ToastProvider } from "@/components/ui/Toast";
import { SuperAdminAuthProvider } from "@/modules/auth/SuperAdminAuthProvider";

export default function SuperAdminRootLayout({ children }: { children: ReactNode }) {
  return (
    <ToastProvider>
      <SuperAdminAuthProvider>{children}</SuperAdminAuthProvider>
    </ToastProvider>
  );
}
