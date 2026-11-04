import type { ReactNode } from "react";
import { ToastProvider } from "@/components/ui/Toast";
import { LabAuthProvider } from "@/modules/auth/LabAuthProvider";

export default function LabRootLayout({ children }: { children: ReactNode }) {
  return (
    <ToastProvider>
      <LabAuthProvider>{children}</LabAuthProvider>
    </ToastProvider>
  );
}
