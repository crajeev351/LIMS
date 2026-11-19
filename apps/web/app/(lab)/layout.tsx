import type { ReactNode } from "react";
import { LabAuthProvider } from "@/modules/auth/LabAuthProvider";

export default function LabRootLayout({ children }: { children: ReactNode }) {
  return <LabAuthProvider>{children}</LabAuthProvider>;
}
