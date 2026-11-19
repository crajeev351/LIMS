import type { ReactNode } from "react";
import { SuperAdminAuthProvider } from "@/modules/auth/SuperAdminAuthProvider";

export default function SuperAdminRootLayout({ children }: { children: ReactNode }) {
  return <SuperAdminAuthProvider>{children}</SuperAdminAuthProvider>;
}
