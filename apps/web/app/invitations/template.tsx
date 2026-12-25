import type { ReactNode } from "react";
import { PageFlow } from "@/components/layout/PageFlow";

export default function InvitationsTemplate({ children }: { children: ReactNode }) {
  return <PageFlow>{children}</PageFlow>;
}
